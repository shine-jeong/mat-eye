"""MAT-EYE 아이콘(.ico) 만들기 — 표준 라이브러리만 사용.
HUD 느낌: 청남색 둥근 사각 배경 + 하늘색 빛 링 + 눈 모양 + 눈동자 + 눈금.
실행: python -X utf8 tools/make_icon.py  →  static/mat-eye.ico, static/mat-eye.png
"""
import math, struct, zlib
from pathlib import Path

N = 256          # 최종 크기
SS = 3           # 가장자리를 부드럽게(슈퍼샘플링)

def lerp(a, b, t): return a + (b - a) * t
def mix(c1, c2, t): return tuple(lerp(x, y, t) for x, y in zip(c1, c2))
def over(dst, src, a):  # 알파 합성(dst: rgba, src: rgb)
    r, g, b, da = dst
    oa = a + da * (1 - a)
    if oa <= 0: return (0, 0, 0, 0)
    return tuple((s * a + d * da * (1 - a)) / oa for s, d in zip(src, (r, g, b))) + (oa,)

NAVY1, NAVY2 = (10, 22, 48), (4, 10, 26)
CYAN, CYAN2, WHITE = (90, 220, 255), (40, 140, 230), (235, 250, 255)

def shade(x, y):
    """0~1 좌표에서 한 점의 색(rgba)."""
    cx, cy = x - 0.5, y - 0.5
    px = (0, 0, 0, 0.0)
    # 1) 둥근 사각 배경 (세로 그라데이션)
    m, rr = 0.03, 0.2
    qx, qy = max(abs(cx) - (0.5 - m - rr), 0), max(abs(cy) - (0.5 - m - rr), 0)
    if math.hypot(qx, qy) <= rr:
        px = over(px, mix(NAVY1, NAVY2, y), 1.0)
        # 가장자리 얇은 빛 테두리
        if math.hypot(qx, qy) > rr - 0.012 and (qx > 0 or qy > 0):
            px = over(px, CYAN2, 0.55)
    else:
        return px
    d = math.hypot(cx, cy)
    ang = math.atan2(cy, cx)
    # 2) 가운데 은은한 빛
    px = over(px, CYAN2, max(0, 0.28 - d) * 0.9)
    # 3) 바깥 링(일부 끊긴 HUD 링) + 눈금
    if 0.355 < d < 0.375 and not (-0.35 < ang < 0.15 or 2.8 < abs(ang)):
        px = over(px, CYAN, 0.95)
    if 0.33 < d < 0.345:
        k = (ang + math.pi) / (2 * math.pi) * 48
        if abs(k - round(k)) < 0.18:
            px = over(px, CYAN, 0.7)
    # 4) 눈 모양(두 원호의 교집합)
    R = 0.36; off = R - 0.17
    in_eye = math.hypot(cx, cy - off) < R and math.hypot(cx, cy + off) < R
    edge = (abs(math.hypot(cx, cy - off) - R) < 0.012 or abs(math.hypot(cx, cy + off) - R) < 0.012) and \
           math.hypot(cx, cy - off) < R + 0.012 and math.hypot(cx, cy + off) < R + 0.012
    if in_eye:
        px = over(px, (8, 30, 60), 0.85)
    if edge and abs(cx) < 0.31:
        px = over(px, WHITE, 0.95)
    # 5) 눈동자(빛나는 원) + 하이라이트
    if in_eye:
        if d < 0.115:
            px = over(px, mix(CYAN, CYAN2, d / 0.115), 1.0)
        elif d < 0.13:
            px = over(px, CYAN, 0.6)
        if d < 0.045:
            px = over(px, NAVY2, 0.95)
        if math.hypot(cx + 0.04, cy + 0.045) < 0.022:
            px = over(px, WHITE, 1.0)
    return px

def render(n):
    rows = []
    s = SS
    for j in range(n):
        row = bytearray()
        for i in range(n):
            acc = [0.0] * 4
            for a in range(s):
                for b in range(s):
                    r, g, bb, al = shade((i + (a + .5) / s) / n, (j + (b + .5) / s) / n)
                    acc[0] += r * al; acc[1] += g * al; acc[2] += bb * al; acc[3] += al
            al = acc[3] / (s * s)
            if acc[3] > 0:
                row += bytes([min(255, int(acc[0] / acc[3])), min(255, int(acc[1] / acc[3])), min(255, int(acc[2] / acc[3])), int(al * 255)])
            else:
                row += b"\0\0\0\0"
        rows.append(bytes(row))
    return rows

def png(rows, n):
    raw = b"".join(b"\0" + r for r in rows)
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")

def ico(images):  # images: [(size, pngbytes)]
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images); dirs = b""; data = b""
    for size, p in images:
        dirs += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(p), offset + len(data))
        data += p
    return head + dirs + data

if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "static"
    imgs = []
    for size in (256, 64, 48, 32, 16):
        p = png(render(size), size)
        imgs.append((size, p))
        if size == 256:
            (out / "mat-eye.png").write_bytes(p)
    (out / "mat-eye.ico").write_bytes(ico(imgs))
    print("OK", out / "mat-eye.ico")
