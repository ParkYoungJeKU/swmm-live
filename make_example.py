# 예제 SWMM 모델(example.inp) 생성
# 소유역 6개, 절점 6개, 방류구 1개, 관로 6개, 2시간 강우(5분 간격)
import math

# 절점: 이름, x, y, 관저고(m), 최대수심(m)
junctions = [
    ("J1", 100, 420, 10.0, 2.0),
    ("J2", 250, 420, 9.4, 2.0),
    ("J3", 400, 300, 8.6, 2.5),
    ("J4", 100, 110, 10.2, 2.0),
    ("J5", 250, 200, 9.5, 2.0),
    ("J6", 550, 260, 8.0, 2.5),
]
outfall = ("O1", 700, 260, 7.5)

# 관로: 이름, 시점, 종점, 직경(m)  -- C2는 일부러 작게 잡아 월류 유도
conduits = [
    ("C1", "J1", "J2", 0.6),
    ("C2", "J2", "J3", 0.5),
    ("C3", "J4", "J5", 0.6),
    ("C4", "J5", "J3", 0.7),
    ("C5", "J3", "J6", 0.9),
    ("C6", "J6", "O1", 1.2),
]

# 소유역: 이름, 유출 절점, 불투수율(%), 경사(%), 폴리곤 꼭짓점
subcatchments = [
    ("S1", "J1", 70, 2.0, [(20, 360), (175, 360), (175, 540), (20, 540)]),
    ("S2", "J2", 85, 1.5, [(175, 360), (330, 360), (330, 540), (175, 540)]),
    ("S3", "J4", 40, 3.0, [(20, 60), (175, 60), (175, 260), (20, 260)]),
    ("S4", "J5", 60, 2.0, [(175, 60), (330, 60), (330, 260), (175, 260)]),
    ("S5", "J3", 90, 1.0, [(330, 300), (480, 300), (480, 480), (330, 480)]),
    ("S6", "J6", 55, 1.5, [(480, 300), (630, 300), (630, 460), (480, 460)]),
]

coords = {j[0]: (j[1], j[2]) for j in junctions}
coords[outfall[0]] = (outfall[1], outfall[2])


def poly_area_ha(pts):
    # 신발끈 공식으로 면적(m2) → ha
    s = 0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2 / 10000


# 강우: 2시간, 5분 간격, 중앙 집중형 (mm/hr)
rain = []
for k in range(24):
    t = (k + 0.5) / 24
    rain.append(round(8 + 110 * math.exp(-((t - 0.4) / 0.12) ** 2), 1))
rain.append(0.0)

L = []
L += ["[TITLE]", "SWMM live viewer 예제 유역", ""]
L += ["[OPTIONS]",
      "FLOW_UNITS           CMS",
      "INFILTRATION         HORTON",
      "FLOW_ROUTING         DYNWAVE",
      "START_DATE           07/15/2026",
      "START_TIME           00:00:00",
      "REPORT_START_DATE    07/15/2026",
      "REPORT_START_TIME    00:00:00",
      "END_DATE             07/15/2026",
      "END_TIME             05:00:00",
      "WET_STEP             00:01:00",
      "DRY_STEP             01:00:00",
      "REPORT_STEP          00:01:00",
      "ROUTING_STEP         5",
      "ALLOW_PONDING        NO", ""]
L += ["[RAINGAGES]", "RG1  INTENSITY  0:05  1.0  TIMESERIES  TS1", ""]
L += ["[SUBCATCHMENTS]"]
for n, out, imp, slope, pts in subcatchments:
    area = poly_area_ha(pts)
    width = round(math.sqrt(area * 10000), 1)
    L.append(f"{n}  RG1  {out}  {area:.3f}  {imp}  {width}  {slope}  0")
L += ["", "[SUBAREAS]"]
for n, *_ in subcatchments:
    L.append(f"{n}  0.013  0.15  1.5  5  25  OUTLET")
L += ["", "[INFILTRATION]"]
for n, *_ in subcatchments:
    L.append(f"{n}  75  6  4  7  0")
L += ["", "[JUNCTIONS]"]
for n, x, y, inv, dmax in junctions:
    L.append(f"{n}  {inv}  {dmax}  0  0  0")
L += ["", "[OUTFALLS]", f"{outfall[0]}  {outfall[3]}  FREE  NO", ""]
inv = {j[0]: j[3] for j in junctions}
inv[outfall[0]] = outfall[3]
L += ["[CONDUITS]"]
for n, a, b, d in conduits:
    (x1, y1), (x2, y2) = coords[a], coords[b]
    length = round(math.hypot(x2 - x1, y2 - y1), 1)
    L.append(f"{n}  {a}  {b}  {length}  0.013  0  0  0  0")
L += ["", "[XSECTIONS]"]
for n, a, b, d in conduits:
    L.append(f"{n}  CIRCULAR  {d}  0  0  0  1")
L += ["", "[TIMESERIES]"]
for k, v in enumerate(rain):
    h, m = divmod(k * 5, 60)
    L.append(f"TS1  {h}:{m:02d}  {v}")
L += ["", "[REPORT]", "SUBCATCHMENTS ALL", "NODES ALL", "LINKS ALL", ""]
L += ["[COORDINATES]"]
for n, (x, y) in coords.items():
    L.append(f"{n}  {x}  {y}")
L += ["", "[POLYGONS]"]
for n, *_, pts in subcatchments:
    for x, y in pts:
        L.append(f"{n}  {x}  {y}")
L += ["", "[SYMBOLS]", "RG1  40  580", ""]

with open("example.inp", "w", encoding="utf-8") as f:
    f.write("\n".join(L))
print("example.inp 작성 완료, 총강우량 =", round(sum(rain) * 5 / 60, 1), "mm")
