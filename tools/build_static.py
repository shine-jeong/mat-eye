"""MAT-EYE 웹 배포판 만들기 — 서버 없이 열리는 정적 사이트(site/)를 만든다.

GitHub Actions 가 30분마다 이 파일을 실행해 GitHub Pages 에 올린다(.github/workflows/pages.yml).
PC 에서 시험:  python tools/build_static.py  →  python -m http.server 8800 -d site  →  http://localhost:8800

하는 일
  1) server.refresh(news=True) 로 시세 · 뉴스를 한 번 받는다(PC 판과 같은 계산).
  2) static/ 화면 파일을 site/ 로 복사하면서 '/api/…' 주소를 정적 파일 주소로 바꾼다.
  3) site/api/ 에 snapshot.json · resin.json · parts.csv · resin.csv 를 써 둔다.
외부 패키지 없음(표준 라이브러리만).
"""
import csv
import io
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import server  # noqa: E402  (server 를 불러도 웹서버는 켜지지 않는다 — main() 을 부르지 않으므로)

SITE = ROOT / "site"
API = SITE / "api"

# 화면 파일 안의 서버 주소 → 정적 파일 주소
REWRITE = [
    ('fetch("/api/refresh", { method: "POST" })', 'fetch("api/snapshot.json", { cache: "no-store" })'),
    ('fetch("/api/resin/fetch",{method:"POST"})', 'fetch("api/resin_fetch.json",{cache:"no-store"})'),
    ('"/api/snapshot"', '"api/snapshot.json"'),
    ('"/api/resin"', '"api/resin.json"'),
    ('"/api/parts.csv"', '"api/parts.csv"'),
    ('"/api/resin.csv"', '"api/resin.csv"'),
    ('href="/detail"', 'href="detail.html"'),
    ('href="/resin"', 'href="resin.html"'),
    ('href="/market"', 'href="market.html"'),
    ('"/api/history?id="+', '"api/history/"+'),
    ('+"&json=1"', '+".json"'),
    ('href="/"', 'href="index.html"'),
    ("사내 PC 안에서만 작동", "브라우저 안에서만 작동"),
    ("run.bat 이 켜져 있는지 확인", "잠시 뒤 새로고침"),
]


def csv_bytes(rows) -> bytes:
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue().encode("utf-8-sig")   # 엑셀 한글 깨짐 방지(BOM)


def parts_rows(snap: dict) -> list:
    by_id = {i["id"]: i for i in snap["indicators"]}
    lab = {"alert": "경계", "watch": "주의", "normal": "정상", "down": "하락", "verify": "확인 필요", "none": "값 없음"}
    rows = [["부품", "주요 재질", "판정", "근거", "지표", "현재값", "단위", "월변동(%)", "지표상태", "출처", "예시값"]]
    for p in snap["parts"]:
        for x in p["indicators"]:
            i = by_id.get(x, {})
            rows.append([p["name"], p["materials"], lab[p["status"]], p["reason"], i.get("name"),
                         None if i.get("value") is None else round(i["value"], 2), i.get("unit"), i.get("change"),
                         lab.get(i.get("status"), ""), i.get("source", ""), "Y" if i.get("sample") else ""])
    return rows


def main():
    snap = server.refresh(news=True)
    snap["static"] = True
    by = {i["id"]: i.get("value") for i in snap["indicators"]}
    resin_t = server.resin.build(by.get("usdcny"), by.get("usdkrw"))

    # OneDrive 폴더에서는 빈 폴더 지우기가 잠겨 실패할 수 있어, 지우기 실패는 무시하고 덮어쓴다
    if SITE.exists():
        shutil.rmtree(SITE, ignore_errors=True)
    shutil.copytree(server.STATIC, SITE, dirs_exist_ok=True)
    for f in SITE.glob("*.*"):
        if f.suffix in (".html", ".js"):
            s = f.read_text(encoding="utf-8")
            for a, b in REWRITE:
                s = s.replace(a, b)
            f.write_text(s, encoding="utf-8")

    API.mkdir(parents=True, exist_ok=True)
    (API / "snapshot.json").write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    (API / "resin.json").write_text(json.dumps(resin_t, ensure_ascii=False), encoding="utf-8")
    (API / "history").mkdir(exist_ok=True)
    for i in snap["indicators"]:          # 원소재 시세 탐색(market.html) 그래프용 월별 기록
        (API / "history" / f"{i['id']}.json").write_text(json.dumps(server.history(i["id"]), ensure_ascii=False), encoding="utf-8")
    (API / "resin_fetch.json").write_text(json.dumps({"ok": True, "msg": "웹 버전은 30분마다 자동으로 새 값을 받습니다"}, ensure_ascii=False), encoding="utf-8")
    (API / "parts.csv").write_bytes(csv_bytes(parts_rows(snap)))
    (API / "resin.csv").write_bytes(csv_bytes(server.resin.to_csv_rows(resin_t)))
    (SITE / ".nojekyll").write_text("", encoding="utf-8")

    ok, total = snap["stats"]["sources_ok"], snap["stats"]["sources_total"]
    print(f"site/ 생성 완료 · {snap['updated']} · 시세 {ok}/{total} · 뉴스 {len(snap['news'])}건")
    if ok == 0:
        sys.exit("시세를 하나도 못 받았습니다 — 배포하지 않습니다")


if __name__ == "__main__":
    main()
