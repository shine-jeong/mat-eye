"""
MAT-EYE 원소재 상시 탐색 에이전트 — 웹 서버 (Phase 1 MVP)

- 설치할 것 없음: Python 3 표준 라이브러리만 사용
- 하는 일
  1) 공개 시세(Yahoo Finance 차트, 15분 지연)를 주기적으로 받는다
  2) 무료로 못 받는 값은 data/manual.csv (엑셀로 편집) 에서 읽는다
  3) 월 변동률로 지표 경보 → 부품 9개 분류의 영향 판정을 계산한다
  4) 공개 뉴스(Google 뉴스 RSS) 제목 · 링크만 모아 경보 색을 붙인다
  5) 화면(static/)과 JSON API(/api/snapshot)를 제공한다

외부로 나가는 것: 시세 종목 코드(HG=F 등)와 뉴스 검색어(config/news.json)뿐.
회사 자료(BOM · 단가 · 협력사)는 밖으로 나가지 않는다.

실행:  python server.py            → http://localhost:8765
       python server.py --share    → 같은 사내망 PC 에서도 접속(팀 공유)
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, date, timedelta
from email.utils import parsedate_to_datetime
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

import resin   # 플라스틱 수지 × 국가별 단가

BASE = Path(__file__).resolve().parent
CONFIG = BASE / "config"
DATA = BASE / "data"
STATIC = BASE / "static"
LOGS = BASE / "logs"
for d in (DATA, LOGS, DATA / "history"):
    d.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOGS / "mat-eye.log", encoding="utf-8"), logging.StreamHandler()],
)
log = logging.getLogger("mat-eye")

UA = {"User-Agent": "Mozilla/5.0 (MAT-EYE internal monitor)"}
MARKET_EVERY_SEC = 15 * 60     # 시세 받기 주기
NEWS_EVERY_SEC = 60 * 60       # 뉴스 받기 주기
ALERT_PCT, WATCH_PCT, DOWN_PCT = 3.0, 1.0, -3.0   # 경계 / 주의 / 인하 근거 기준(월 변동 %)
SANITY_PCT = 40.0              # 한 달 변동이 이보다 크면 '확인 필요'(선물 월물 교체 등)

_lock = threading.Lock()
STATE: dict = {"snapshot": None, "news": [], "news_at": None, "stats": {"ok": 0, "fail": 0, "today": 0, "day": None}}


# ---------------------------------------------------------------- 설정 읽기
def load_json(name: str):
    return json.loads((CONFIG / name).read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    # 엑셀에서 저장하면 utf-8-sig(BOM) 또는 cp949 일 수 있다
    for enc in ("utf-8-sig", "cp949"):
        try:
            with path.open(encoding=enc, newline="") as f:
                return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]
        except UnicodeDecodeError:
            continue
    log.error("CSV 인코딩을 읽지 못함: %s", path)
    return []


def to_float(v) -> float | None:
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- 시세 받기
def fetch_yahoo(ticker: str) -> dict:
    """최근 1개월 일봉 종가. 반환: last, first(약 1개월 전), series"""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?range=1mo&interval=1d"
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
        res = json.load(r)["chart"]["result"][0]
    closes = [c for c in res["indicators"]["quote"][0]["close"] if c is not None]
    if not closes:
        raise ValueError("종가 없음")
    last = res["meta"].get("regularMarketPrice") or closes[-1]
    return {"last": float(last), "first": float(closes[0]), "series": [round(c, 4) for c in closes[-20:]]}


HIST_DIR = DATA / "history"
HIST_TTL_SEC = 12 * 3600       # 월별 장기 기록은 12시간에 한 번만 새로 받는다


def fetch_yahoo_history(ticker: str) -> list[list]:
    """최대 10년 월별 종가. 반환: [["2016-01", 값], ...] (빈 달은 뺀다)"""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?range=10y&interval=1mo"
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        res = json.load(r)["chart"]["result"][0]
    out = {}
    for ts, c in zip(res.get("timestamp") or [], res["indicators"]["quote"][0]["close"]):
        if c is not None:
            out[datetime.utcfromtimestamp(ts).strftime("%Y-%m")] = float(c)   # 같은 달이 두 번이면 뒤(최신) 값
    return [[k, v] for k, v in sorted(out.items())]


def motie_quarterly(item: str) -> dict:
    """산업통상부 「석유화학 원자재가격동향」(data/motie_petchem.csv, tools/fetch_motie.py 로 받음)의 분기 평균.
    분기 값은 그 분기 마지막 달(3·6·9·12월)에 놓는다. 예) 2026_1분기 → 2026-03"""
    path = DATA / "motie_petchem.csv"
    if not item or not path.exists():
        return {}
    for r in read_csv(path):
        if (r.get("품목") or "").strip() != item:
            continue
        out = {}
        for k, v in r.items():
            if k and "_" in k and k[:4].isdigit() and to_float(v) is not None:
                y, q = k.split("_")
                out[f"{y}-{int(q[0]) * 3:02d}"] = to_float(v)
        return out
    return {}


def manual_history(iid: str) -> list[list]:
    """수기 지표: data/manual_weekly_log.csv 의 기록을 달마다 마지막 값으로 묶는다.
    지표 설정에 "quarterly": "<산업부 품목 이름>" 이 있으면 그 분기 평균을 앞에 깔고, 주간 기록이 있는 달은 주간 기록을 쓴다."""
    rows = read_csv(DATA / "manual_weekly_log.csv") if (DATA / "manual_weekly_log.csv").exists() else []
    ind = next((i for i in load_json("indicators.json") if i["id"] == iid), {})
    out = motie_quarterly(ind.get("src", {}).get("quarterly", ""))
    for r in sorted(rows, key=lambda r: r.get("price_date", "")):
        if r.get("id", "").strip() == iid and to_float(r.get("value")) is not None and r.get("price_date"):
            out[r["price_date"][:7]] = to_float(r["value"])
    return [[k, v] for k, v in sorted(out.items())]


def history(iid: str) -> dict:
    """지표 하나의 월별 기록(그래프용). 실패하면 마지막으로 받아 둔 파일을 쓴다."""
    inds = {i["id"]: i for i in load_json("indicators.json")}
    if iid not in inds:
        raise KeyError(iid)
    ind, src = inds[iid], inds[iid]["src"]
    HIST_DIR.mkdir(parents=True, exist_ok=True)
    cache = HIST_DIR / f"{iid}.json"
    if cache.exists() and time.time() - cache.stat().st_mtime < HIST_TTL_SEC:
        return json.loads(cache.read_text(encoding="utf-8"))
    try:
        if src["type"] == "yahoo":
            f = src.get("factor", 1)
            pts, source = [[m, round(v * f, 4)] for m, v in fetch_yahoo_history(src["ticker"])], f"Yahoo {src['ticker']} 월말 종가"
        elif src["type"] == "ratio":
            a, b = dict(history(src["num"])["points"]), dict(history(src["den"])["points"])
            pts, source = [[m, round(a[m] / b[m], 4)] for m in sorted(a) if m in b and b[m]], "계산 USD/KRW ÷ USD/CNY"
        else:
            pts = manual_history(iid)
            source = ("산업통상부 석유화학 원자재가격동향(분기 평균) + 수기 주간 기록" if src.get("quarterly")
                      else "수기 주간 기록(data/manual_weekly_log.csv)")
        out = {"id": iid, "name": ind.get("name"), "unit": ind.get("unit"), "source": source,
               "auto": src["type"] != "manual", "points": pts, "at": datetime.now().isoformat(timespec="seconds")}
        cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        return out
    except Exception as e:
        log.warning("장기 기록 실패 %s: %s", iid, e)
        if cache.exists():
            out = json.loads(cache.read_text(encoding="utf-8"))
            out["stale"] = True
            return out
        return {"id": iid, "name": ind.get("name"), "unit": ind.get("unit"), "source": "", "points": [], "error": str(e)}


def collect_market() -> dict:
    inds = load_json("indicators.json")
    manual = {r["id"].strip(): r for r in read_csv(DATA / "manual.csv") if r.get("id")}
    last_good_path = DATA / "last_good.json"
    last_good = json.loads(last_good_path.read_text(encoding="utf-8")) if last_good_path.exists() else {}
    raw: dict[str, dict] = {}
    ok = fail = 0

    for ind in inds:
        src = ind["src"]
        if src["type"] != "yahoo":
            continue
        try:
            y = fetch_yahoo(src["ticker"])
            f = src.get("factor", 1)
            raw[ind["id"]] = {"last": y["last"] * f, "first": y["first"] * f,
                              "series": [s * f for s in y["series"]], "live": True, "stale": False}
            last_good[ind["id"]] = {**raw[ind["id"]], "at": datetime.now().isoformat(timespec="seconds")}
            ok += 1
        except Exception as e:  # 네트워크 · 형식 오류 → 마지막 성공 값으로
            fail += 1
            log.warning("시세 실패 %s(%s): %s", ind["id"], src["ticker"], e)
            if ind["id"] in last_good:
                raw[ind["id"]] = {**last_good[ind["id"]], "live": True, "stale": True}

    last_good_path.write_text(json.dumps(last_good, ensure_ascii=False), encoding="utf-8")

    out = []
    for ind in inds:
        src, iid = ind["src"], ind["id"]
        item = {k: ind.get(k) for k in ("id", "name", "short", "group", "unit", "freq", "where", "hidden")}
        item.update(value=None, change=None, status="none", sample=False, stale=False, note="", series=[],
                    auto=src["type"] != "manual")
        if src["type"] == "yahoo" and iid in raw:
            r = raw[iid]
            item.update(value=r["last"], prev=r["first"], series=r["series"], stale=r["stale"], source=f"Yahoo {src['ticker']}")
        elif src["type"] == "ratio" and src["num"] in raw and src["den"] in raw:
            a, b = raw[src["num"]], raw[src["den"]]
            item.update(value=a["last"] / b["last"], prev=a["first"] / b["first"], stale=a["stale"] or b["stale"],
                        source="계산 USD/KRW ÷ USD/CNY")
        elif src["type"] == "manual" and iid in manual:
            m = manual[iid]
            item.update(value=to_float(m.get("value")), prev=to_float(m.get("month_ago")),
                        sample=(m.get("sample", "").strip().upper() in ("Y", "1", "예시", "TRUE")),
                        source=m.get("source", "").strip(), note=m.get("date", "").strip())
        else:
            item["note"] = "값 없음"
        if item["value"] is not None and item.get("prev"):
            chg = (item["value"] / item["prev"] - 1) * 100       # 월 변동(%) = (현재 ÷ 1개월 전 − 1) × 100
            item["change"] = round(chg, 2)
            if abs(chg) > SANITY_PCT:
                item["status"] = "verify"                       # 월물 교체 등 이상치 → 판정에서 뺀다
            elif chg >= ALERT_PCT:
                item["status"] = "alert"
            elif chg >= WATCH_PCT:
                item["status"] = "watch"
            elif chg <= DOWN_PCT:
                item["status"] = "down"
            else:
                item["status"] = "normal"
        out.append(item)

    with _lock:
        st = STATE["stats"]
        today = date.today().isoformat()
        if st["day"] != today:
            st.update(day=today, today=0)
        st["ok"], st["fail"] = ok, fail
        st["today"] += ok
    return {"indicators": out, "ok": ok, "fail": fail}


# ---------------------------------------------------------------- 부품 영향 판정
def judge_parts(indicators: list[dict]) -> list[dict]:
    """부품 상태 = 연결 지표 중 가장 나쁜 상태. 점수 = 오른 지표 변동률 합(막대 높이용)."""
    by_id = {i["id"]: i for i in indicators}
    parts = []
    for p in load_json("parts.json"):
        linked = [by_id[x] for x in p["indicators"] if x in by_id]
        valid = [i for i in linked if i["change"] is not None and i["status"] != "verify"]
        ups = sorted([i for i in valid if i["change"] > 0], key=lambda i: -i["change"])
        downs = [i for i in valid if i["status"] == "down"]
        if any(i["status"] == "alert" for i in valid):
            status = "alert"
        elif any(i["status"] == "watch" for i in valid):
            status = "watch"
        else:
            status = "normal"
        reason = " · ".join(f"{i['short']} {i['change']:+.1f}%" for i in ups[:2]) or "큰 상승 없음"
        if downs:
            reason += " / 인하 근거: " + ", ".join(f"{i['short']} {i['change']:+.1f}%" for i in downs)
        parts.append({**p, "status": status, "score": round(sum(i["change"] for i in ups), 2),
                      "reason": reason, "nego": bool(downs),
                      "sample": any(i["sample"] for i in linked),
                      "verify": [i["short"] for i in linked if i["status"] == "verify" or i["value"] is None]})
    return parts


# ---------------------------------------------------------------- 뉴스 · 전시회
RED = re.compile(r"규제|통제|금지|파업|급등|폭등|중단|제재|차질|부족|비상")
YEL = re.compile(r"상승|인상|오름|강세|반등|우려")
GRN = re.compile(r"하락|약세|안정|완화|유지|인하|내림")


def collect_news() -> list[dict]:
    items, seen = [], set()
    cutoff = datetime.now().astimezone() - timedelta(days=7)
    for q in load_json("news.json"):
        url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q["q"] + " when:7d") + "&hl=ko&gl=KR&ceid=KR:ko"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
                root = ET.fromstring(r.read())
        except Exception as e:
            log.warning("뉴스 실패 %s: %s", q["q"], e)
            continue
        # "must": 제목에 꼭 있어야 하는 낱말(정규식). 사이트 검색(site:)에서 목록 · 안내 화면을 거르려고 쓴다.
        must = re.compile(q["must"]) if q.get("must") else None
        its = [it for it in root.findall(".//item") if not must or must.search(it.findtext("title") or "")]
        for it in its[: q.get("take", 3)]:
            title = (it.findtext("title") or "").strip()
            pub = it.findtext("pubDate")
            try:
                when = parsedate_to_datetime(pub)
            except Exception:
                when = None
            if not title or (when and when < cutoff):
                continue
            head, _, press = title.rpartition(" - ")
            head = head or title
            key = re.sub(r"\W", "", head)[:30]
            if key in seen:
                continue
            seen.add(key)
            level = "red" if RED.search(head) else "yellow" if YEL.search(head) else "green" if GRN.search(head) else "info"
            items.append({"title": head, "press": press, "link": it.findtext("link"), "cat": q["cat"],
                          "parts": q.get("parts", []), "level": level,
                          "at": when.astimezone().strftime("%m-%d %H:%M") if when else "",
                          "ts": when.timestamp() if when else 0})
    items.sort(key=lambda x: -x["ts"])
    return items[:30]


# ---------------------------------------------------------------- 소식 영향도 (휴롬 기준)
# 휴롬 착즙기에 쓰는 재질 · 부품 낱말. 제목에 있으면 우리와 관련이 크다.
HUROM_WORDS = re.compile(r"PC|폴리카보네이트|ABS|PP|폴리프로필렌|POM|PEI|울템|트라이탄|PPSU|에코젠|코폴리에스터|수지|플라스틱|석유화학|나프타|"
                         r"스테인리스|STS|니켈|구리|동값|희토류|네오디뮴|자석|모터|실리콘|PVC|펄프|골판지|환율|달러|운임|SCFI|착즙기|주방가전|소형가전")
LEVEL_PT = {"red": 3, "yellow": 2, "green": 1.5, "info": 0.5}
STATUS_PT = {"alert": 2, "watch": 1}


def score_news(news: list[dict], parts: list[dict]) -> list[dict]:
    """소식마다 휴롬 영향 점수 · 까닭을 붙이고 점수 순으로 돌려준다.
    점수 = 위험 낱말(빨강 3 · 노랑 2 · 하락 1.5 · 일반 0.5) + 휴롬 재질 낱말 수(최대 3)
          + 연결 부품의 지금 판정(경계 2 · 주의 1) + 최근 2일 1"""
    now = time.time()
    out = []
    for n in news:
        why, sc = [], LEVEL_PT.get(n["level"], 0.5)
        lv = {"red": "위험 신호", "yellow": "오름 신호", "green": "내림 신호(인하 근거)"}.get(n["level"])
        if lv:
            why.append(lv)
        hits = sorted(set(HUROM_WORDS.findall(n["title"])))
        if hits:
            sc += min(3, len(hits))
            why.append("관련 " + "·".join(hits[:3]))
        st = [p for p in parts if any(k in p["name"] for k in n.get("parts", [])) and p["status"] in STATUS_PT]
        if st:
            sc += max(STATUS_PT[p["status"]] for p in st)
            why.append(" · ".join(f"{p['name']} {'경계' if p['status'] == 'alert' else '주의'}" for p in st[:2]))
        if n.get("ts") and now - n["ts"] < 2 * 86400:
            sc += 1
            why.append("최근 2일")
        out.append({**n, "score": round(sc, 1), "why": why,
                    "impact": "high" if sc >= 5 else "mid" if sc >= 3 else "low",
                    **news_apply(n, hits, sc)})
    out.sort(key=lambda x: (-x["score"], -x.get("ts", 0)))
    return out


# ---------------------------------------------------------------- 우리 회사 적용 후보 (팝업)
# 적용 후보 = 제목에 휴롬 재질 낱말이 있고 점수 4 이상인 소식 · 점수 5 이상이고 100일 안 전시회.
# 「할 일」은 규칙으로 붙인 [추정] 제안이다. 판단은 담당자가 한다.
APPLY_NEWS_MIN = 4
APPLY_EXPO_MIN = 5


def news_apply(n: dict, hits: list[str], sc: float) -> dict:
    if not hits or sc < APPLY_NEWS_MIN:
        return {"apply": False}
    parts = "·".join(n.get("parts") or ["공통"])
    if parts == "공통":  # 환율 · 운임은 특정 부품이 아니라 수입 원가 전체에 걸린다
        return {"apply": True, "action": f"수입 원가 — {n.get('cat', '')} 변동, 포워더 운임·외화 결제 시점 검토"}
    act = {"green": f"인하 근거 — {parts} 협력사 단가 재협상 자료로 쓰기",
           "red": f"공급 위험 — {parts} 재고·발주 일정 확인, 대체 공급처 점검",
           "yellow": f"인상 대비 — {parts} 협력사 인상 요청 대비, 발주 시점 앞당길지 검토"}.get(n["level"], f"참고 — {parts} 담당에게 공유")
    return {"apply": True, "action": act}


def expo_apply(e: dict, sc: int) -> dict:
    if sc < APPLY_EXPO_MIN or not 0 <= e["dday"] <= 100:
        return {"apply": False}
    parts = "·".join(EXPO_CAT_PARTS.get(e["cat"], ["공통"]))
    act = f"참관 검토 — {e['cat']} 신소재·대체 공급처 찾기({parts})"
    if e["check"]:
        act += " · 일정 먼저 확인"
    return {"apply": True, "action": act}


def load_expo() -> list[dict]:
    rows = []
    today = date.today()
    for r in read_csv(DATA / "expo.csv"):
        try:
            start = date.fromisoformat(r["start"].strip())
        except Exception:
            continue
        dd = (start - today).days
        if dd < -7:
            continue
        rows.append({"name": r.get("name", ""), "start": r["start"], "city": r.get("city", ""), "cat": r.get("category", ""),
                     "url": r.get("url", ""), "dday": dd, "check": (r.get("confirmed", "").strip().upper() != "Y"),
                     "star": r.get("star", "").strip().upper() == "Y"})
    return sorted(rows, key=lambda x: x["dday"])


EXPO_CAT_PT = {"수지": 2, "비철": 1, "금속": 1}
EXPO_CAT_PARTS = {"수지": ["스크류", "하우징", "기어", "패킹", "포장"], "비철": ["모터", "PCB", "스트레이너"], "금속": ["모터", "스트레이너"]}


def score_expo(expo: list[dict], parts: list[dict]) -> list[dict]:
    """전시회 휴롬 영향 점수 = 관심(★) 3 + 분야(수지 2 · 비철/금속 1) + 가까움(30일 안 2 · 100일 안 1)
    + 그 분야 부품 중 지금 경계 · 주의가 있으면 1. 점수 순으로 돌려준다."""
    out = []
    for e in expo:
        why, sc = [], 0
        if e["star"]:
            sc += 3; why.append("관심 전시회")
        c = EXPO_CAT_PT.get(e["cat"], 0)
        if c:
            sc += c; why.append(f"{e['cat']} 분야(휴롬 주재료)" if e["cat"] == "수지" else f"{e['cat']} 분야")
        if 0 <= e["dday"] <= 30:
            sc += 2; why.append("한 달 안")
        elif 0 <= e["dday"] <= 100:
            sc += 1; why.append("100일 안 — 출장 준비")
        hot = sorted((p for p in parts if p["status"] in ("alert", "watch") and any(k in p["name"] for k in EXPO_CAT_PARTS.get(e["cat"], []))),
                     key=lambda p: p["status"] != "alert")
        if hot:
            sc += 1; why.append(hot[0]["name"] + (" 경계" if hot[0]["status"] == "alert" else " 주의"))
        if e["check"]:
            why.append("일정 확인 필요")
        out.append({**e, "score": sc, "why": why, "impact": "high" if sc >= 5 else "mid" if sc >= 3 else "low", **expo_apply(e, sc)})
    out.sort(key=lambda x: (-x["score"], x["dday"]))
    return out


# ---------------------------------------------------------------- 묶어서 스냅샷
def refresh(news: bool = False) -> dict:
    t0 = time.time()
    m = collect_market()
    if news or STATE["news_at"] is None or time.time() - STATE["news_at"] > NEWS_EVERY_SEC:
        n = collect_news()
        with _lock:
            STATE["news"], STATE["news_at"] = n, time.time()
    snap = {
        "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "next_sec": MARKET_EVERY_SEC,
        "indicators": m["indicators"],
        "parts": (parts := judge_parts(m["indicators"])),
        "news": score_news(STATE["news"], parts),
        "expo": score_expo(load_expo(), parts),
        "map": load_json("map.json"),
        "stats": {**STATE["stats"], "sources_ok": m["ok"], "sources_total": m["ok"] + m["fail"]},
        "rules": {"alert": ALERT_PCT, "watch": WATCH_PCT, "down": DOWN_PCT},
    }
    with _lock:
        STATE["snapshot"] = snap
    (DATA / "snapshot.json").write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
    # 이력: 하루 한 파일, 받을 때마다 한 줄씩 (Phase 3 추이 분석용)
    hist = DATA / "history" / f"{date.today():%Y-%m}.csv"
    new = not hist.exists()
    with hist.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "id", "name", "value", "unit", "month_change_pct", "status", "sample"])
        for i in m["indicators"]:
            if i["value"] is not None:
                w.writerow([snap["updated"], i["id"], i["name"], round(i["value"], 4), i["unit"], i["change"], i["status"], i["sample"]])
    log.info("갱신 완료 %.1fs · 시세 성공 %s 실패 %s · 뉴스 %s건", time.time() - t0, m["ok"], m["fail"], len(STATE["news"]))
    return snap


def wait_snapshot(timeout: float = 60) -> dict:
    """서버를 막 켰을 때: 수집 스레드의 첫 갱신을 기다린다(두 번 받지 않게)."""
    t0 = time.time()
    while STATE["snapshot"] is None and time.time() - t0 < timeout:
        time.sleep(0.3)
    if STATE["snapshot"] is None:   # 첫 갱신이 실패 · 지연되면 저장된 마지막 화면 데이터
        p = DATA / "snapshot.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return refresh()
    return STATE["snapshot"]


def loop():
    while True:
        try:
            refresh()
        except Exception:
            log.exception("갱신 중 오류")
        try:
            resin.update_imports()      # 관세청 수입 단가: 키가 있을 때만, 7일에 한 번
        except Exception:
            log.exception("수지 수입통계 오류")
        time.sleep(MARKET_EVERY_SEC)


def resin_table() -> dict:
    snap = wait_snapshot()
    by = {i["id"]: i.get("value") for i in snap["indicators"]}
    return resin.build(by.get("usdcny"), by.get("usdkrw"))


# ---------------------------------------------------------------- 웹
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(STATIC), **kw)

    def log_message(self, fmt, *args):  # 접속 로그는 조용히
        pass

    def end_headers(self):
        # 화면 파일을 고쳐도 브라우저가 옛 파일을 쓰지 않게: 늘 서버에 새로 확인
        if "Cache-Control" not in "".join(h.decode("latin-1") for h in getattr(self, "_headers_buffer", [])):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/snapshot":
            return self._json(wait_snapshot())
        if path == "/api/parts.csv":
            return self._parts_csv()
        if path == "/api/resin":
            return self._json(resin_table())
        if path == "/api/resin.csv":
            return self._csv(resin.to_csv_rows(resin_table()), f"MAT-EYE_resin_{date.today():%Y%m%d}.csv")
        if path == "/api/history":
            iid = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("id", [""])[0]
            try:
                return self._json(history(iid))
            except KeyError:
                return self._json({"error": "모르는 지표"}, 404)
        if path == "/market":
            self.path = "/market.html"
        if path == "/detail":
            self.path = "/detail.html"
        if path == "/resin":
            self.path = "/resin.html"
        return super().do_GET()

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path == "/api/resin/fetch":
            try:
                return self._json(resin.update_imports(force=True))
            except Exception as e:
                log.exception("수지 수입통계 수동 받기 오류")
                return self._json({"ok": False, "msg": str(e)}, 500)
        if urllib.parse.urlparse(self.path).path == "/api/refresh":
            try:
                return self._json(refresh(news=True))
            except Exception as e:
                log.exception("수동 갱신 오류")
                return self._json({"error": str(e)}, 500)
        self.send_error(404)

    def _parts_csv(self):
        snap = wait_snapshot()
        by_id = {i["id"]: i for i in snap["indicators"]}
        lab = {"alert": "경계", "watch": "주의", "normal": "정상", "down": "하락", "verify": "확인 필요", "none": "값 없음"}
        rows = [["부품", "주요 재질", "판정", "근거", "지표", "현재값", "단위", "월변동(%)", "지표상태", "출처", "예시값"]]
        for p in snap["parts"]:
            for x in p["indicators"]:
                i = by_id.get(x, {})
                rows.append([p["name"], p["materials"], lab[p["status"]], p["reason"], i.get("name"),
                             None if i.get("value") is None else round(i["value"], 2), i.get("unit"), i.get("change"),
                             lab.get(i.get("status"), ""), i.get("source", ""), "Y" if i.get("sample") else ""])
        return self._csv(rows, f"MAT-EYE_parts_{date.today():%Y%m%d}.csv")

    def _csv(self, rows, filename):
        import io
        buf = io.StringIO()
        csv.writer(buf).writerows(rows)
        body = buf.getvalue().encode("utf-8-sig")     # 엑셀에서 한글이 깨지지 않게 BOM
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f"attachment; filename={filename}")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--share", action="store_true", help="사내망 다른 PC 에서도 접속 허용")
    ap.add_argument("--once", action="store_true", help="한 번 받고 끝(시험용)")
    ap.add_argument("--open", action="store_true", help="서버가 뜬 뒤 브라우저 열기")
    a = ap.parse_args()
    if a.once:
        s = refresh(news=True)
        print(json.dumps({"updated": s["updated"], "stats": s["stats"], "news": len(s["news"])}, ensure_ascii=False))
        return
    import webbrowser
    url = f"http://localhost:{a.port}"
    host = "0.0.0.0" if a.share else "127.0.0.1"
    # Windows 에서는 SO_REUSEADDR 이 켜져 있으면 같은 포트에 서버가 여러 개 떠 버린다 → 끈다
    ThreadingHTTPServer.allow_reuse_address = False
    try:
        httpd = ThreadingHTTPServer((host, a.port), Handler)   # 포트를 먼저 잡고
    except OSError:
        # 이미 다른 창에서 켜져 있으면(포트 사용 중) 그 화면만 연다
        print(f"[알림] {a.port} 포트가 이미 사용 중입니다. MAT-EYE 가 이미 켜져 있으면 브라우저만 엽니다 → {url}")
        if a.open:
            webbrowser.open(url)
        raise SystemExit(3)   # run.bat 이 창을 바로 닫도록
    threading.Thread(target=loop, daemon=True).start()
    log.info("MAT-EYE 시작 → %s  (share=%s)", url, a.share)
    print(f"MAT-EYE 실행 중 → {url}   (이 창을 닫으면 멈춥니다)")
    if a.open:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()  # 서버가 뜬 뒤 브라우저
    httpd.serve_forever()


if __name__ == "__main__":
    main()
