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
    ser = lambda d: [(ym, u / k, k) for ym, (u, k) in sorted(d.items()) if k > 0]

    rows = []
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
        for ct in cfg["countries"]:
            cells[ct["code"]] = _cell(ser(byc.get((r["hs"], ct["code"]), {})), f"{ct['name']}산 한국 수입 단가(CIF)", "관세청 수출입무역통계")
        cells["KR_EXP"] = _cell(ser(exp.get(r["hs"], {})), "한국산 수출 단가(FOB, 전 국가 합)", "관세청 수출입무역통계")
        rows.append({**r, "cells": cells})

    cols = [{"code": "CN_SPOT", "name": "중국 현물", "sub": "주간 · SunSirs"},
            {"code": "ASIA", "name": "아시아 국제가", "sub": "주간 · CFR · PLAS.COM"}] + \
           [{"code": c["code"], "name": c["name"], "sub": "수입 단가 · 월"} for c in cfg["countries"]] + \
           [{"code": "KR_EXP", "name": "한국", "sub": "수출 단가 · 월"}]
    return {"columns": cols, "rows": rows, "usdcny": usdcny, "usdkrw": usdkrw,
            "has_key": bool(load_key()), "has_import": bool(imp),
            "import_updated": time.strftime("%Y-%m-%d %H:%M", time.localtime(IMPORT_CSV.stat().st_mtime)) if IMPORT_CSV.exists() else None}


def to_csv_rows(t: dict) -> list[list]:
    rows = [["수지", "구분", "쓰는 부품", "HS", "국가·기준", "기간", "단가(USD/kg)", "단가(원/kg)", "전기 대비(%)", "물량(kg)", "기준", "출처"]]
    k = t.get("usdkrw")
    names = {c["code"]: c["name"] for c in t["columns"]}
    for r in t["rows"]:
        for code, c in r["cells"].items():
            if c.get("value") is None:
                continue
            rows.append([r["name"], r["kind"], r["parts"], r["hs"], names.get(code, code), c.get("period"), c["value"],
                         round(c["value"] * k) if k else None, c.get("change"), c.get("kg"), c.get("basis"), c.get("source")])
    return rows


if __name__ == "__main__":   # 시험: python resin.py fetch  → 관세청 값 받기
    import sys
    logging.basicConfig(level=logging.INFO)
    if len(sys.argv) > 1 and sys.argv[1] == "fetch":
        print(update_imports(force=True))
    print(json.dumps(build(7.1, 1400)["rows"][1]["cells"]["CN_SPOT"], ensure_ascii=False))
