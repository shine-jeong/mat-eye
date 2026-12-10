"""MAT-EYE 지도 만들기 — 실제 대륙 윤곽(Natural Earth 1:110m, 공개 데이터)을 화면 배치에 맞춰 그린다.

화면은 동아시아(김해 · 상하이 · 한국)를 크게 보이도록 노드를 배치해 두었다.
그 배치를 그대로 두려고, 실제 경위도 → 화면 좌표를 '얇은 판 스플라인(TPS)'으로 부드럽게 휘어서 맞춘다.
  - 노드(산지 · 거래소)는 정확히 그 자리에 오도록 고정점으로 쓴다.
  - 대륙 끝점 몇 개는 약한 기준점으로 써서 모양이 뒤집히지 않게 한다.

실행:  python tools/make_map.py          → static/map_land.svg.txt 생성(지도 경로 조각)
그 다음 index.html 의 <!--LAND-->…<!--/LAND--> 사이가 자동으로 바뀐다.
외부 패키지 없음(표준 라이브러리만). 데이터: tools/geo/*.geojson
"""
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEO = ROOT / "tools" / "geo"
INDEX = ROOT / "static" / "index.html"

# (경도, 위도) → (x, y), 가중: 0 = 정확히 맞춤, 클수록 느슨하게
CTRL = [
    # 노드 — 정확히
    ((128.9, 35.2), (1560, 255), 0),    # 김해
    ((121.5, 31.2), (1400, 255), 0),    # 상하이
    ((-74.0, 40.7), (600, 150), 0),     # 뉴욕
    ((-0.1, 51.5), (860, 110), 0),      # 런던
    ((110.0, 40.6), (1290, 120), 0),    # 바오터우
    ((103.8, 1.35), (1280, 395), 0),    # 싱가포르
    ((121.5, -2.5), (1360, 430), 0),    # 술라웨시
    ((50.2, 26.6), (975, 262), 0),      # 중동
    ((-40.3, -19.8), (630, 400), 0),    # 브라질
    ((27.2, -25.7), (930, 425), 0),     # 남아공
    ((118.6, -20.3), (1490, 425), 0),   # 필바라
    ((-69.1, -24.3), (500, 450), 0),    # 칠레
    # 대륙 끝 — 느슨하게(옛 손그림 배치 기준)
    ((-166, 65), (430, 90), 30),        # 알래스카
    ((-80.5, 25), (615, 262), 30),      # 플로리다
    ((-35, -8), (668, 360), 30),        # 헤시피
    ((-68, -55), (560, 560), 30),       # 혼곶
    ((-81, -5), (505, 355), 30),        # 페루
    ((-42, 72), (745, 60), 30),         # 그린란드
    ((25, 71), (880, 40), 30),          # 노르카프
    ((-9, 39), (800, 140), 30),         # 리스본
    ((-17.5, 14.7), (785, 240), 30),    # 다카르
    ((20, -34.8), (905, 450), 30),      # 아굴라스곶
    ((51, 11.8), (1000, 300), 30),      # 아프리카의 뿔
    ((77.5, 8), (1128, 345), 30),       # 인도 끝
    ((-125, 49), (480, 150), 30),       # 밴쿠버
    ((100, 77), (1300, 30), 30),        # 시베리아 북
    ((178, 66), (1500, 70), 30),        # 추코트카
    ((153, -28), (1662, 500), 30),      # 호주 동
]
# 한국 · 일본 둘레는 모양이 찌그러지지 않게 같은 축척(김해 기준 13px/도)으로 묶는다
_K = [(126.9, 37.5), (124.4, 40.1), (128.5, 38.6), (126.4, 34.8), (129.4, 36.0), (130.4, 33.6),
      (139.7, 35.7), (135.5, 34.7), (141.3, 43.0), (131.9, 43.1), (130.5, 31.6), (125.7, 39.0)]
CTRL += [((lo, la), (1560 + 13 * (lo - 128.9), 255 - 14 * (la - 35.2)), 2) for lo, la in _K]

W, H = 1880, 900
LAT_MIN = -58          # 남극 제외
STEP = 1.0             # 선을 1도 간격으로 촘촘히 해서 휘어도 매끈하게


# ---------- TPS ----------
def _u(r2):
    return 0.0 if r2 <= 1e-12 else r2 * math.log(r2) * 0.5   # r² log r


def _solve(a, b):
    """가우스 소거(부분 피벗)"""
    n = len(a)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c and m[r][c]:
                f = m[r][c] / m[c][c]
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    return [m[i][n] / m[i][i] for i in range(n)]


def base(lon, lat):
    return lon, -lat * 1.15  # 위도를 조금 늘린 정거원통 바탕


class TPS:
    def __init__(self, ctrl):
        self.p = [base(*c[0]) for c in ctrl]
        n = len(ctrl)
        a = [[0.0] * (n + 3) for _ in range(n + 3)]
        for i in range(n):
            for j in range(n):
                dx, dy = self.p[i][0] - self.p[j][0], self.p[i][1] - self.p[j][1]
                a[i][j] = _u(dx * dx + dy * dy)
            a[i][i] += ctrl[i][2]
            a[i][n], a[i][n + 1], a[i][n + 2] = 1, self.p[i][0], self.p[i][1]
            a[n][i], a[n + 1][i], a[n + 2][i] = 1, self.p[i][0], self.p[i][1]
        self.wx = _solve(a, [c[1][0] for c in ctrl] + [0, 0, 0])
        self.wy = _solve(a, [c[1][1] for c in ctrl] + [0, 0, 0])
        self.n = n

    def __call__(self, lon, lat):
        x, y = base(lon, lat)
        n = self.n
        ox = self.wx[n] + self.wx[n + 1] * x + self.wx[n + 2] * y
        oy = self.wy[n] + self.wy[n + 1] * x + self.wy[n + 2] * y
        for i, (px, py) in enumerate(self.p):
            u = _u((x - px) ** 2 + (y - py) ** 2)
            ox += self.wx[i] * u
            oy += self.wy[i] * u
        return ox, oy


# ---------- 선 처리 ----------
def densify(ring):
    out = []
    for (a, b), (c, d) in zip(ring, ring[1:]):
        k = max(1, int(max(abs(c - a), abs(d - b)) / STEP))
        out += [(a + (c - a) * t / k, b + (d - b) * t / k) for t in range(k)]
    out.append(ring[-1])
    return out


def simplify(pts, tol=0.9):
    """가까운 점 줄이기(거리 기준)"""
    out = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, out[-1]) >= tol:
            out.append(p)
    return out


def to_path(rings, f, closed=True, min_area=0.0):
    d = []
    for ring in rings:
        ring = [(lo, max(la, LAT_MIN)) for lo, la in ring]
        if all(la <= LAT_MIN for _, la in ring):
            continue
        pts = simplify([f(lo, la) for lo, la in densify(ring)])
        if closed and len(pts) < 4:
            continue
        if closed and min_area:
            area = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]))) / 2
            if area < min_area:
                continue
        d.append("M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + (" Z" if closed else ""))
    return "".join(d)


def rings_of(geom):
    t, c = geom["type"], geom["coordinates"]
    if t == "Polygon":
        return c
    if t == "MultiPolygon":
        return [r for poly in c for r in poly]
    if t == "LineString":
        return [c]
    if t == "MultiLineString":
        return c
    return []


def main():
    f = TPS(CTRL)
    land = json.loads((GEO / "ne_110m_land.geojson").read_text(encoding="utf-8"))
    lines = json.loads((GEO / "ne_110m_admin_0_boundary_lines_land.geojson").read_text(encoding="utf-8"))
    ctry = json.loads((GEO / "ne_110m_admin_0_countries.geojson").read_text(encoding="utf-8"))

    land_d = to_path([r for ft in land["features"] for r in rings_of(ft["geometry"])], f, min_area=12)
    bord_d = to_path([r for ft in lines["features"] for r in rings_of(ft["geometry"])], f, closed=False)
    kor = next(ft for ft in ctry["features"] if ft["properties"].get("ADM0_A3") == "KOR")
    kor_d = to_path(rings_of(kor["geometry"]), f)

    # 경위선(30도 간격) — 같이 휘어서 그린다
    grat = []
    for lon in range(-180, 181, 30):
        grat.append([(lon, la) for la in range(LAT_MIN, 81, 2)])
    for lat in range(-30, 81, 30):
        grat.append([(lo, lat) for lo in range(-180, 181, 2)])
    grat_d = to_path(grat, f, closed=False)

    # 확인용: 노드 · 전시회 실제 위치가 화면 어디로 가는지
    check = {"KOPLAS(고양)": (126.8, 37.7), "NPE(올랜도)": (-81.4, 28.5), "CHINAPLAS(선전)": (113.9, 22.5),
             "중국 거래소(다롄)": (121.6, 38.9), "중국 거래소(정저우)": (113.6, 34.7)}
    for k, v in check.items():
        x, y = f(*v)
        print(f"{k}: {x:.0f}, {y:.0f}")

    block = (f'<!--LAND--><g id="land"><path d="{land_d}"/></g>'
             f'<path id="borders" d="{bord_d}"/>'
             f'<path id="grat" d="{grat_d}"/>'
             f'<path id="korea" d="{kor_d}"/><!--/LAND-->')
    html = INDEX.read_text(encoding="utf-8")
    if "<!--LAND-->" not in html:
        raise SystemExit("index.html 에 <!--LAND--> 표시가 없습니다")
    html = re.sub(r"<!--LAND-->.*?<!--/LAND-->", lambda _: block, html, flags=re.S)
    INDEX.write_text(html, encoding="utf-8")
    print("index.html 지도 갱신:", len(block) // 1024, "KB")


if __name__ == "__main__":
    main()
