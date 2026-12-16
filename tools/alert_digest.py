"""MAT-EYE 알림 요약 (2026-12-16)

서버가 15분마다 쓰는 data/snapshot.json 을 읽어, 지난번 알린 뒤 바뀐 부품 판정만 골라 한국어 요약을 찍는다.
FRIDAY 의 평일 예약이 이 출력을 그대로 정혁님 DM 에 올린다(출력이 비면 알리지 않음).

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


def key_of(p: dict) -> str:
    """부품 상태를 비교용 한 낱말로. 인하 근거가 새로 생겨도 바뀐 것으로 본다."""
    return p["status"] + ("+nego" if p.get("nego") else "")


def digest(snap: dict, prev: dict, weekly: bool) -> tuple[str, dict]:
    parts = snap["parts"]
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
        lines.append(f"- 기준: 원화 기준 월 변동(경계 +3% · 주의 +1% · 인하 근거 −3%). 자세히: [부품 연결표]({WEB})")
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
