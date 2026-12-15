"""산업통상부 「석유화학 원자재가격동향」(공공데이터포털 파일데이터 3073978) 받기.

- 무료 · 키 필요 없음. 분기 평균 국제가: 원유(Dubai, USD/bbl) · 나프타 · 에틸렌 · 프로필렌 · HDPE · PP (USD/t).
- 받은 파일: data/motie_petchem.csv (원본 그대로, UTF-8). server.py 가 지표 기록(그래프) 앞부분으로 씀.
- 공개 주기는 「연간」(보통 5월에 직전 분기까지 갱신). 매월 출처 점검 때 한 번 돌리면 충분.
- 밖으로 나가는 것: 공공데이터포털에 「이 파일 주세요」 요청뿐. 회사 자료는 나가지 않는다.

실행:  python tools/fetch_motie.py
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "motie_petchem.csv"
PK, DETAIL = "3073978", "uddi:e8600d22-f157-4180-b3c5-e9e4a6e14ab5"
UA = {"User-Agent": "Mozilla/5.0 MAT-EYE"}


def main() -> int:
    # 1) 파일 번호 묻기 (포털 화면의 [다운로드] 버튼과 같은 요청)
    body = urllib.parse.urlencode({"publicDataDetailPk": DETAIL, "publicDataPk": PK, "atchFileId": "",
                                   "fileDetailSn": "1", "publicDataTyCode": "PR0051"}).encode()
    req = urllib.request.Request("https://www.data.go.kr/tcs/dss/selectFileDataDownload.do", body, UA)
    info = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))
    fid = info.get("atchFileId") or info.get("dataSetFileDetailInfo", {}).get("atchFileId")
    sn = info.get("fileDetailSn") or "1"
    if not fid:
        print("파일 번호를 못 받음 — 포털 화면이 바뀌었을 수 있음"); return 1
    # 2) 파일 받기
    url = f"https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId={fid}&fileDetailSn={sn}"
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
    text = raw.decode("utf-8-sig") if raw[:3] == b"\xef\xbb\xbf" else raw.decode("cp949", errors="replace")
    if not text.startswith("품목"):
        print("받은 파일 모양이 다름 — 저장하지 않음"); return 1
    OUT.write_text(text, encoding="utf-8")
    head = text.splitlines()[0].split(",")
    print(f"저장 {OUT.name} · {head[1]} ~ {head[-1]} · {len(text.splitlines()) - 1}개 품목")
    return 0


if __name__ == "__main__":
    sys.exit(main())
