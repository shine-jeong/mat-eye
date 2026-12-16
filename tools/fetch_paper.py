"""한국제지연합회 「국내 제지산업 월별 수급현황」 받기 (2026-12-16, 정혁 요청 msg_af251a94)

출처: http://www.paper.or.kr/sub_5/5_1_2.php (무료 · 로그인 없음). 화면이 부르는 주소
      POST http://www.paper.or.kr/main/ajax_toxml.html  mkind=monsupply&year=YYYY  → {"gb1": 생산, "gb2": 내수, "gb3": 수출} 표 HTML
저장: data/paper_kpa.csv  (year, month, kind, 신문용지 … 골판지원지, 기타, 합계 · 단위 톤)
가격이 아니라 물량(수급) 자료다. MAT-EYE 는 전년 같은 달 대비 증감으로 수요 신호만 본다.

실행: python -X utf8 tools/fetch_paper.py   (올해 · 작년 두 해를 받는다)
밖으로 나가는 것: 연도 숫자뿐.
"""
from __future__ import annotations

import csv
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "data" / "paper_kpa.csv"
URL = "http://www.paper.or.kr/main/ajax_toxml.html"
COLS = ["신문용지", "인쇄용지", "포장용지", "위생용지", "백판지", "골판지원지", "기타", "합계"]
KINDS = {"gb1": "생산", "gb2": "내수", "gb3": "수출"}


def fetch_year(year: int) -> list[dict]:
    body = urllib.parse.urlencode({"mkind": "monsupply", "year": year}).encode()
    req = urllib.request.Request(URL, data=body, headers={"User-Agent": "Mozilla/5.0 (MAT-EYE internal monitor)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8", errors="replace"))
    rows = []
    for key, kind in KINDS.items():
        for tr in re.findall(r"<tr>(.*?)</tr>", data.get(key, ""), re.S):
            cells = [re.sub(r"<[^>]+>", "", c).strip().replace(",", "") for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            cells = cells[-(len(COLS) + 1):]          # 첫 줄은 연도 칸이 하나 더 있다(rowspan)
            if len(cells) != len(COLS) + 1 or not cells[0].isdigit():
                continue
            rows.append({"year": year, "month": int(cells[0]), "kind": kind,
                         **{c: (int(v) if v.isdigit() else "") for c, v in zip(COLS, cells[1:])}})
    return rows


def main() -> int:
    y = date.today().year
    rows = []
    for year in (y - 2, y - 1, y):
        try:
            rows += fetch_year(year)
        except Exception as e:                       # 사이트 · 형식이 바뀌면 이전 파일을 그대로 둔다
            print(f"실패 {year}: {e}", file=sys.stderr)
    if not rows:
        print("받은 줄 없음 — 이전 파일 유지", file=sys.stderr)
        return 1
    rows.sort(key=lambda r: (r["year"], r["month"], r["kind"]))
    with OUT.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["year", "month", "kind"] + COLS)
        w.writeheader()
        w.writerows(rows)
    last = rows[-1]
    print(f"저장 {OUT.name}: {len(rows)}줄 · 최신 {last['year']}-{last['month']:02d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
