"""
MAT-EYE — 플라스틱 수지 × 국가별 단가 (Phase 1: 중국 현물 + 관세청 국가별 수입 단가)

값의 출처 두 가지
  1) 중국 현물   data/resin_spot.csv  (SunSirs 공개 화면 값을 매주 채움, CNY/t)
  1-2) 아시아 국제가 data/resin_asia.csv (PLAS.COM 공개 「Global Polymer Prices」 CFR 값을 매주 채움, USD/t)
  2) 국가별 수입 단가  관세청 「품목별 국가별 수출입실적」 공공데이터 API (월, USD · kg)
     단가(USD/kg) = 수입금액(USD) ÷ 수입중량(kg)
     한국 수출 단가(USD/kg) = 모든 국가 수출금액 합 ÷ 수출중량 합   ← 국내 생산품 가격 참고

API 키: mat-eye/.env 파일에  DATA_GO_KR_KEY=발급받은키  한 줄 (코드 · 화면에 키를 적지 않는다)
밖으로 나가는 것: 품목번호(HS 6자리) · 조회 기간 · API 키 뿐. 회사 자료는 나가지 않는다.
"""
from __future__ import annotations

import csv
import json
import logging
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
CONFIG, DATA = BASE / "config", BASE / "data"
SPOT_CSV = DATA / "resin_spot.csv"
IMPORT_CSV = DATA / "resin_import.csv"
ASIA_CSV = DATA / "resin_asia.csv"   # 아시아 국제가(PLAS.COM 공개 「Global Polymer Prices」, USD/t, 매주 채움)
API_URL = "https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList"
REFRESH_DAYS = 7          # 수입 통계는 월 1회 나오므로 7일마다 한 번만 받는다
SMALL_KG = 1000           # 한 달 수입이 1톤 미만이면 단가가 튀므로 「소량」 표시
# ---- 신뢰도 기준 (2026-12-31 정혁 msg_31016162 「신뢰성 있는 자료로 판단」) ----
WIN = 3                   # 월 통계는 3개월 가중평균(금액 합 ÷ 중량 합)으로 본다 — 한 달 값은 물량·등급에 따라 튐
MIN_KG3 = 3000            # 3개월 합 3톤 미만이면 C(판정 제외)
CV_B = 0.35               # 12개월 월 단가의 변동계수(표준편차 ÷ 평균)가 이보다 크면 B(출렁임 큼)
CROSS_PT = 15             # 국제 공개 시세(아시아 → 중국 현물) 변동과 15%p 넘게 어긋나면 A → B
OUTLIER_X = 3.0           # 같은 수지 다른 나라 값의 중앙값과 3배 넘게 차이 나면 C(등급·품목 섞임 의심)
log = logging.getLogger("mat-eye")


# ---------------------------------------------------------------- 공통
def _f(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    for enc in ("utf-8-sig", "cp949"):
        try:
            with path.open(encoding=enc, newline="") as f:
                return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]
        except UnicodeDecodeError:
            continue
    return []


def load_cfg() -> dict:
    return json.loads((CONFIG / "resins.json").read_text(encoding="utf-8"))


def load_key() -> str | None:
    """mat-eye/.env 의 DATA_GO_KR_KEY (없으면 None)."""
    p = BASE / ".env"
    if not p.exists():
        return None
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        k, _, v = line.partition("=")
        if k.strip() == "DATA_GO_KR_KEY" and v.strip():
            return v.strip().strip('"').strip("'")
    return None


def _ym_add(ym: str, n: int) -> str:
    y, m = int(ym[:4]), int(ym[4:])
    t = y * 12 + (m - 1) + n
    return f"{t // 12:04d}{t % 12 + 1:02d}"


# ---------------------------------------------------------------- 관세청 API
def fetch_customs(key: str, hs: str, start: str, end: str) -> list[dict]:
    """한 품목번호의 국가별 월 수출입. start/end = YYYYMM (1년 이내)."""
    q = urllib.parse.urlencode({"strtYymm": start, "endYymm": end, "hsSgn": hs})
    # 키는 포털에서 이미 인코딩된 값(Encoding 키)과 아닌 값(Decoding 키)이 있다 → 둘 다 받게 처리
    k = key if "%" in key else urllib.parse.quote(key, safe="")
    url = f"{API_URL}?serviceKey={k}&{q}"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "MAT-EYE"}), timeout=30) as r:
        body = r.read()
    root = ET.fromstring(body)
    code = (root.findtext(".//resultCode") or "").strip()
    if code not in ("00", "0", ""):
        raise RuntimeError(f"관세청 API 오류 {code}: {root.findtext('.//resultMsg')}")
    if root.find(".//returnAuthMsg") is not None:   # 키 오류는 이 모양으로 온다
        raise RuntimeError(f"API 키 오류: {root.findtext('.//returnAuthMsg')}")
    rows = []
    for it in root.iter("item"):
        g = lambda t: (it.findtext(t) or "").strip()
        ym = g("year").replace(".", "")
        if len(ym) != 6 or not ym.isdigit():        # 「총계」 줄은 건너뛴다
            continue
        rows.append({"ym": ym, "hs": hs, "country": g("statCd"), "country_name": g("statCdCntnKor1"),
                     "imp_usd": _f(g("impDlr")) or 0, "imp_kg": _f(g("impWgt")) or 0,
                     "exp_usd": _f(g("expDlr")) or 0, "exp_kg": _f(g("expWgt")) or 0})
    return rows


def update_imports(force: bool = False) -> dict:
    """키가 있으면 최근 12개월 국가별 수출입을 받아 data/resin_import.csv 에 저장."""
    key = load_key()
    if not key:
        return {"ok": False, "msg": "API 키 없음 (.env 의 DATA_GO_KR_KEY)"}
    if not force and IMPORT_CSV.exists() and time.time() - IMPORT_CSV.stat().st_mtime < REFRESH_DAYS * 86400:
        return {"ok": True, "msg": "최근에 받음 — 건너뜀"}
    end = _ym_add(f"{date.today():%Y%m}", -1)       # 이번 달은 아직 없다
    start = _ym_add(end, -11)
    cfg, out, errs = load_cfg(), [], []
    for hs in sorted({r["hs"] for r in cfg["resins"] if r.get("hs")}):
        try:
            out += fetch_customs(key, hs, start, end)
        except Exception as e:  # 한 품목이 실패해도 나머지는 계속
            errs.append(f"{hs}: {e}")
            log.warning("관세청 %s 실패: %s", hs, e)
        time.sleep(0.3)
    if not out:
        return {"ok": False, "msg": "받은 값 없음 · " + " / ".join(errs)}
    tmp = IMPORT_CSV.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    tmp.replace(IMPORT_CSV)
    log.info("관세청 수입통계 %s줄 저장 (%s~%s), 실패 %s", len(out), start, end, len(errs))
    return {"ok": True, "msg": f"{len(out)}줄 · {start}~{end}", "errors": errs}


# ---------------------------------------------------------------- 표 만들기
def _cell(series: list[tuple[str, float, float]], basis: str, src: str) -> dict:
    """series = [(기간, 단가 USD/kg, 물량 kg)] 오래된 것부터."""
    if not series:
        return {"value": None}
    ym, v, kg = series[-1]
    prev = series[-2][1] if len(series) >= 2 else None
    chg = round((v / prev - 1) * 100, 1) if prev else None
    return {"value": round(v, 3), "period": ym, "prev": None if prev is None else round(prev, 3), "change": chg,
            "kg": kg, "small": kg is not None and kg < SMALL_KG, "basis": basis, "source": src,
            "series": [[a, round(b, 3)] for a, b, _ in series[-12:]]}


def _ym_list(end: str, n: int) -> list[str]:
    return [_ym_add(end, -i) for i in range(n - 1, -1, -1)]


def _cell_monthly(d: dict, end: str, basis: str, src: str, mixed: bool) -> dict:
    """d = {ym: [usd, kg]}. 값 = 최근 3개월 가중평균, 변동 = 그 전 3개월 가중평균 대비. 신뢰도 A/B/C 와 까닭을 붙인다."""
    d = {ym: v for ym, v in d.items() if v[1] > 0}
    if not d:
        return {"value": None}
    cur_m, prev_m = _ym_list(end, WIN), _ym_list(_ym_add(end, -WIN), WIN)
    agg = lambda ms: (sum(d[m][0] for m in ms if m in d), sum(d[m][1] for m in ms if m in d))
    cu, ck = agg(cur_m)
    pu, pk = agg(prev_m)
    monthly = [(ym, u / k, k) for ym, (u, k) in sorted(d.items())]
    why = []
    if ck > 0:
        v, period, window = cu / ck, end, f"{cur_m[0]}~{cur_m[-1]}"
    else:   # 최근 3개월 거래 없음 → 마지막 달 값만 참고로
        period, v, ck = monthly[-1][0], monthly[-1][1], monthly[-1][2]
        window = period
        why.append("최근 3개월 거래 없음 — 마지막 거래 달 값")
    chg = round((v / (pu / pk) - 1) * 100, 1) if pk >= MIN_KG3 and ck >= MIN_KG3 and not why else None
    if ck < MIN_KG3:
        why.append(f"물량 적음(3개월 {ck / 1000:,.1f}t < {MIN_KG3 // 1000}t)")
    if not why and pk < MIN_KG3:
        why.append("비교할 앞 3개월 물량 부족 — 변동 판정 안 함")
    trust = "C" if why else "A"
    vals = [x[1] for x in monthly[-12:] if x[2] >= SMALL_KG]
    if trust == "A" and len(vals) >= 4:
        mean = sum(vals) / len(vals)
        cv = (sum((x - mean) ** 2 for x in vals) / len(vals)) ** .5 / mean if mean else 0
        if cv > CV_B:
            trust = "B"; why.append(f"월별 단가 출렁임 큼(변동계수 {cv:.2f})")
    if trust == "A" and mixed:
        trust = "B"; why.append("품목번호에 다른 수지가 섞임 — 방향만 참고")
    return {"value": round(v, 3), "period": period, "window": window, "prev": round(pu / pk, 3) if pk else None,
            "prev_window": f"{prev_m[0]}~{prev_m[-1]}", "change": chg, "kg": ck, "kg_prev": pk,
            "small": ck < MIN_KG3, "trust": trust, "why": " · ".join(why) or "3개월 물량 충분 · 단가 안정",
            "basis": basis, "source": src, "series": [[a, round(b, 3)] for a, b, _ in monthly[-12:]]}


def _flag_outliers(cells: dict, codes: list[str]) -> None:
    """같은 수지의 나라별 값이 중앙값과 3배 넘게 차이 나면 C — 고급 등급 · 다른 품목이 섞였을 가능성."""
    vals = sorted(cells[c]["value"] for c in codes if cells[c].get("value") and cells[c].get("trust") != "C")
    if len(vals) < 3:
        return
    med = vals[len(vals) // 2]
    for c in codes:
        x = cells[c]
        if x.get("value") and (x["value"] > med * OUTLIER_X or x["value"] < med / OUTLIER_X):
            x["trust"], x["change_raw"], x["change"] = "C", x.get("change"), None
            x["why"] = f"다른 나라 중앙값 {med:.2f}와 {x['value'] / med:.1f}배 차이 — 등급·품목 섞임 의심" + (" · " + x["why"] if x["trust"] == "C" and "물량" in x.get("why", "") else "")


def build(usdcny: float | None, usdkrw: float | None) -> dict:
    cfg = load_cfg()
    spot = {r["id"].strip(): r for r in _read_csv(SPOT_CSV) if r.get("id")}
    asia = {r["id"].strip(): r for r in _read_csv(ASIA_CSV) if r.get("id")}
    imp = _read_csv(IMPORT_CSV)
    # (hs, 국가) → {ym: [usd, kg]},  hs → {ym: [수출 usd, kg]}
    byc: dict = {}
    exp: dict = {}
    for r in imp:
        hs, c, ym = r["hs"], r["country"], r["ym"]
        iu, ik, eu, ek = (_f(r.get(x)) or 0 for x in ("imp_usd", "imp_kg", "exp_usd", "exp_kg"))
        if ik > 0:
            a = byc.setdefault((hs, c), {}).setdefault(ym, [0.0, 0.0]); a[0] += iu; a[1] += ik
        if ek > 0:
            a = exp.setdefault(hs, {}).setdefault(ym, [0.0, 0.0]); a[0] += eu; a[1] += ek
    all_ym = sorted({r["ym"] for r in imp})
    end = all_ym[-1] if all_ym else f"{date.today():%Y%m}"   # 통계가 있는 마지막 달

    rows = []
    share: dict = {}   # 같은 관세 품목번호를 나눠 쓰는 수지들 — 화면에 「같은 번호」로 알린다
    for r in cfg["resins"]:
        share.setdefault(r["hs"], []).append(r["name"])
    for r in cfg["resins"]:
        cells = {}
        s = spot.get(r["id"], {})
        v, ma = _f(s.get("value")), _f(s.get("month_ago"))
        if v and usdcny:   # CNY/t → USD/kg
            to_usd = lambda x: x / usdcny / 1000
            series = ([(s.get("month_ago_date", ""), to_usd(ma), None)] if ma else []) + [(s.get("date", ""), to_usd(v), None)]
            c = _cell(series, "중국 현물(내수, 부가세 포함 추정)", s.get("source", ""))
            c["raw"] = f"{v:,.0f} CNY/t"
            cells["CN_SPOT"] = c
        else:
            cells["CN_SPOT"] = {"value": None, "memo": s.get("memo", "")}
        a = asia.get(r["id"], {})
        av, ap = _f(a.get("value")), _f(a.get("prev"))
        if av:   # USD/t → USD/kg
            series = ([(a.get("prev_date", ""), ap / 1000, None)] if ap else []) + [(a.get("date", ""), av / 1000, None)]
            c = _cell(series, f"아시아 국제가 {a.get('basis', '')} {a.get('grade', '')}".strip(), a.get("source", ""))
            c["raw"] = f"{av:,.0f} USD/t"
            cells["ASIA"] = c
        else:
            cells["ASIA"] = {"value": None, "memo": a.get("memo") or "공개 값 없음"}
        mixed = bool(r.get("hs_check"))
        for ct in cfg["countries"]:
            cells[ct["code"]] = _cell_monthly(byc.get((r["hs"], ct["code"]), {}), end, f"{ct['name']}산 한국 수입 단가(CIF)", "관세청 수출입무역통계", mixed)
        cells["KR_EXP"] = _cell_monthly(exp.get(r["hs"], {}), end, "한국산 수출 단가(FOB, 전 국가 합)", "관세청 수출입무역통계", mixed)
        _flag_outliers(cells, [ct["code"] for ct in cfg["countries"]])
        bk = next((k for k in ("ASIA", "CN_SPOT") if cells[k].get("change") is not None), None)
        if bk:   # 교차 확인: 통관 단가 변동이 공개 시세와 크게 어긋나면 한 단계 내림
            bc, bn = cells[bk]["change"], "아시아 국제가" if bk == "ASIA" else "중국 현물"
            for code in [ct["code"] for ct in cfg["countries"]] + ["KR_EXP"]:
                x = cells[code]
                if x.get("trust") == "A" and x.get("change") is not None and abs(x["change"] - bc) > CROSS_PT:
                    x["trust"], x["why"] = "B", f"{bn} {bc:+.1f}% 흐름과 {abs(x['change'] - bc):.0f}%p 어긋남 — 등급·물량 구성 바뀜 의심"
                elif x.get("trust") == "A" and x.get("change") is not None:
                    x["why"] += f" · {bn} {bc:+.1f}% 흐름과 같음"
        else:    # 공개 시세가 없는 수지: 같은 수지 다른 나라 변동의 중앙값과 견준다
            codes = [ct["code"] for ct in cfg["countries"]] + ["KR_EXP"]
            chs = sorted(cells[c]["change"] for c in codes if cells[c].get("change") is not None and cells[c].get("trust") != "C")
            if len(chs) >= 3:
                med = chs[len(chs) // 2]
                for code in codes:
                    x = cells[code]
                    if x.get("trust") == "A" and x.get("change") is not None and abs(x["change"] - med) > CROSS_PT:
                        x["trust"], x["why"] = "B", f"다른 나라 변동 중앙값 {med:+.1f}%와 {abs(x['change'] - med):.0f}%p 어긋남 — 이 나라만 튐(공개 시세 없음)"
                    elif x.get("trust") == "A" and x.get("change") is not None:
                        x["why"] += f" · 다른 나라 변동 중앙값 {med:+.1f}%와 같은 흐름"
            else:
                for code in codes:
                    x = cells[code]
                    if x.get("trust") == "A" and x.get("change") is not None:
                        x["trust"], x["why"] = "B", "견줄 공개 시세 · 다른 나라 값이 부족 — 교차 확인 못 함"
        for k in ("CN_SPOT", "ASIA"):   # 주간 공개 시세: 한 곳 값이라 A, 변동은 직전 값 대비
            if cells[k].get("value") is not None:
                cells[k].update(trust="A", why="공개 시세(주간) · 직전 발표 대비")
        rows.append({**r, "cells": cells, "hs_share": [n for n in share[r["hs"]] if n != r["name"]]})

    cols = [{"code": "CN_SPOT", "name": "중국 현물", "sub": "주간 · SunSirs"},
            {"code": "ASIA", "name": "아시아 국제가", "sub": "주간 · CFR · PLAS.COM"}] + \
           [{"code": c["code"], "name": c["name"], "sub": "수입 단가 · 3개월"} for c in cfg["countries"]] + \
           [{"code": "KR_EXP", "name": "한국", "sub": "수출 단가 · 3개월"}]
    return {"columns": cols, "rows": rows, "usdcny": usdcny, "usdkrw": usdkrw,
            "has_key": bool(load_key()), "end": end, "types": cfg.get("types") or sorted({r["kind"] for r in cfg["resins"]}), "has_import": bool(imp),
            "import_updated": time.strftime("%Y-%m-%d %H:%M", time.localtime(IMPORT_CSV.stat().st_mtime)) if IMPORT_CSV.exists() else None}


def to_csv_rows(t: dict) -> list[list]:
    rows = [["수지", "구분", "쓰는 부품", "HS", "국가·기준", "기간", "단가(USD/kg)", "단가(원/kg)", "전기 대비(%)", "물량(kg)", "신뢰도", "신뢰도 까닭", "기준", "출처"]]
    k = t.get("usdkrw")
    names = {c["code"]: c["name"] for c in t["columns"]}
    for r in t["rows"]:
        for code, c in r["cells"].items():
            if c.get("value") is None:
                continue
            rows.append([r["name"], r["kind"], r["parts"], r["hs"], names.get(code, code), c.get("window") or c.get("period"), c["value"],
                         round(c["value"] * k) if k else None, c.get("change"), c.get("kg"), c.get("trust"), c.get("why"), c.get("basis"), c.get("source")])
    return rows


if __name__ == "__main__":   # 시험: python resin.py fetch  → 관세청 값 받기
    import sys
    logging.basicConfig(level=logging.INFO)
    if len(sys.argv) > 1 and sys.argv[1] == "fetch":
        print(update_imports(force=True))
    print(json.dumps(build(7.1, 1400)["rows"][1]["cells"]["CN_SPOT"], ensure_ascii=False))
