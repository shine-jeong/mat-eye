"""MAT-EYE 알림 요약 (2026-12-16)

서버가 15분마다 쓰는 data/snapshot.json 을 읽어, 지난번 알린 뒤 바뀐 부품 판정만 골라 한국어 요약을 찍는다.
평일 예약(2026-12-31부터 NEGO 가 확인·공유, FRIDAY 는 개발)이 이 출력을 그대로 정혁님 DM 에 올린다(출력이 비면 알리지 않음).

실행:
  python -X utf8 tools/alert_digest.py            → 바뀐 것만 (없으면 아무것도 안 찍음)
  python -X utf8 tools/alert_digest.py --weekly   → 바뀐 것이 없어도 주간 요약
  --save 를 붙이면 이번 상태를 data/alert_state.json 에 저장(다음 비교 기준). 미리보기는 --save 없이.

밖으로 보내는 것 없음(파일만 읽고 화면에 찍는다).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SNAP = BASE / "data" / "snapshot.json"
STATE = BASE / "data" / "alert_state.json"
WEB = "https://shine-jeong.github.io/mat-eye/detail.html"
LAB = {"alert": "경계", "watch": "주의", "normal": "정상", "none": "판정 불가", "partial": "일부 미확인"}
RANK = {"alert": 3, "watch": 2, "partial": 1, "none": 1, "normal": 0}
STALE_SNAPSHOT_HOURS = 6       # 스냅샷이 이보다 오래되면 서버가 꺼진 것으로 보고 알린다
STALE_INDICATOR_DAYS = 10      # 지표 기준일이 이보다 오래되면 「낡은 값」으로 본다 (주 1회 지표 + 여유)
# 같은 원재료를 다른 출처로 보는 짝 — 방향이 엇갈리면 알린다 (2026-12-31 신뢰도 보강)
CROSS_PAIRS = [("ironore_cn", "ironore"), ("pulp", "pulp_nbsk"), ("pp", "pp_intl"), ("hrc_cn", "steel")]


def _asof_date(s: str | None) -> datetime | None:
    """asof 글자(2026-12-27 · 2026-12-31 08:04 · 2026-10)를 날짜로. 못 읽으면 None."""
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y-%m"):
        try:
            return datetime.strptime((s or "").strip()[:16], fmt)
        except ValueError:
            continue
    return None


def trust_line(p: dict, ind: dict[str, dict], today: datetime) -> str:
    """부품 판정의 근거 자료가 얼마나 믿을 만한지 한 줄로. [확정]은 아니고 자료 상태 점검이다.
    A: 지표 다 있고 기준일 10일 안 · 예시값 없음 / B: 일부 미확인이거나 낡은 값 / C: 절반 넘게 미확인 · 예시값 포함."""
    ids = [i for i in p.get("indicators", []) if i in ind]
    if not ids:
        return ""
    have = [ind[i] for i in ids if ind[i].get("change") is not None]
    missing = len(ids) - len(have)
    dates = [d for d in (_asof_date(x.get("asof")) for x in have if x.get("status") != "info") if d]
    oldest = min(dates) if dates else None
    # 월간 수급 통계(status=info)는 원래 두세 달 늦게 나오므로 낡은 값으로 세지 않는다
    old_names = [x.get("short") or x["name"] for x in have if x.get("status") != "info"
                 and ((d := _asof_date(x.get("asof"))) is None or (today - d).days > STALE_INDICATOR_DAYS)]
    samples = [x.get("short") or x["name"] for x in have if x.get("sample")]
    refs = [x.get("short") or x["name"] for x in have if "참고" in x.get("name", "")]
    cross = []
    for a, b in CROSS_PAIRS:
        if a in ids and a in ind and b in ind:
            ca, cb = ind[a].get("change"), ind[b].get("change")
            fresh = all((d := _asof_date(ind[k].get("asof"))) and (today - d).days <= STALE_INDICATOR_DAYS for k in (a, b))
            if fresh and ca is not None and cb is not None and ca * cb < 0 and max(abs(ca), abs(cb)) >= 1:
                cross.append(f"출처 엇갈림: {ind[a].get('short') or a} {ca:+.1f}% vs {ind[b].get('short') or b} {cb:+.1f}%(달러·위안 기준) → 담당자 확인 필요")
    if samples or missing * 2 > len(ids):
        grade = "C"
    elif missing or old_names or cross:
        grade = "B"
    else:
        grade = "A"
    bits = [f"지표 {len(have)}/{len(ids)}"]
    if oldest:
        bits.append(f"가장 오래된 기준일 {oldest:%m-%d}")
    if old_names:
        bits.append("낡은 값: " + ", ".join(old_names))
    if samples:
        bits.append("예시값: " + ", ".join(samples))
    if refs:
        bits.append("참고용: " + ", ".join(refs))
    bits += cross
    return f"  - 자료 신뢰도 {grade}: " + " · ".join(bits)


def key_of(p: dict) -> str:
    """부품 상태를 비교용 한 낱말로. 인하 근거가 새로 생겨도 바뀐 것으로 본다."""
    return p["status"] + ("+nego" if p.get("nego") else "")


def health_line(snap: dict, today: datetime) -> str:
    """주간 요약 끝에 붙이는 자료 점검 — 기준일이 없거나 오래된 지표 · 예시값 지표 (값 없는 지표 · 월간 통계는 뺀다)."""
    bad = []
    for x in snap.get("indicators", []):
        if x.get("status") in ("info", "nodata") or x.get("change") is None:
            continue
        d = _asof_date(x.get("asof"))
        name = x.get("short") or x["name"]
        if x.get("sample"):
            bad.append(f"{name}(예시값)")
        elif d is None:
            bad.append(f"{name}(기준일 없음)")
        elif (today - d).days > STALE_INDICATOR_DAYS:
            bad.append(f"{name}({d:%Y-%m-%d})")
    return ("- 자료 점검 [확인 필요]: " + ", ".join(bad) + " — FRIDAY 가 출처를 고치는 중") if bad else ""


def digest(snap: dict, prev: dict, weekly: bool) -> tuple[str, dict]:
    parts = snap["parts"]
    ind = {x["id"]: x for x in snap.get("indicators", [])}
    today = datetime.now()
    now = {p["id"]: key_of(p) for p in parts}
    changed = [p for p in parts if prev.get(p["id"]) != now[p["id"]]]
    # 처음 실행(prev 비어 있음)이면 경계 · 주의 · 인하 근거만 알린다
    if not prev:
        changed = [p for p in parts if p["status"] in ("alert", "watch") or p.get("nego")]
    lines: list[str] = []
    if changed or weekly:
        head = "주간 요약" if weekly else "판정이 바뀐 부품"
        cnt = {k: sum(1 for p in parts if p["status"] == k) for k in ("alert", "watch")}
        nego = sum(1 for p in parts if p.get("nego"))
        lines.append(f"**MAT-EYE {head}** ({snap['updated'][:16]} 기준 · 경계 {cnt['alert']} · 주의 {cnt['watch']} · 인하 근거 {nego})")
        show = changed if not weekly else sorted(parts, key=lambda p: (-RANK.get(p["status"], 0), not p.get("nego")))
        for p in show:
            if weekly and p["status"] == "normal" and not p.get("nego"):
                continue
            was = prev.get(p["id"], "")
            arrow = f" (이전 {LAB.get(was.split('+')[0], was)})" if was and was != now[p["id"]] else ""
            act = p.get("action") or {}
            lines.append(f"- **{p['name']}** {LAB.get(p['status'], p['status'])}{arrow}: {p['reason']}")
            if act:
                lines.append(f"  - {act.get('title')} [추정]: {act.get('text')}")
            tl = trust_line(p, ind, today)
            if tl:
                lines.append(tl)
        if weekly and (hl := health_line(snap, today)):
            lines.append(hl)
        lines.append(f"- 기준: 원화 기준 월 변동(경계 +3% · 주의 +1% · 인하 근거 −3%). 자료 신뢰도 A 그대로 참고 · B 일부 확인 · C 담당자 확인 후 사용. 자세히: [부품 연결표]({WEB})")
    return "\n".join(lines), now


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--weekly", action="store_true")
    ap.add_argument("--save", action="store_true")
    a = ap.parse_args()
    if not SNAP.exists():
        print("MAT-EYE 알림: data/snapshot.json 이 없습니다 — PC 서버(run.bat)가 한 번도 돌지 않았습니다.")
        return 1
    snap = json.loads(SNAP.read_text(encoding="utf-8"))
    age_h = (datetime.now() - datetime.strptime(snap["updated"], "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
    prev = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    text, now = digest(snap, prev, a.weekly)
    if age_h > STALE_SNAPSHOT_HOURS:
        text = (f"⚠ MAT-EYE PC 서버 값이 {age_h:.0f}시간 전 것입니다(서버가 꺼져 있을 수 있음).\n" + text).strip()
    if text:
        print(text)
    if a.save:
        STATE.write_text(json.dumps(now, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
