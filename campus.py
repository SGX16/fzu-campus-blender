# Fuzhou University | Qishan • Residential campus. Blender 4.5 LTS, Shapely 2.1+
import bpy, bmesh, random, os, sys, math
from math import cos, sin, pi, atan2, hypot, radians
from mathutils import Vector
from pathlib import Path
import shapely as sh
from shapely.geometry import Point, Polygon, LineString, box
from shapely.affinity import rotate, translate, scale
from shapely.ops import unary_union

R = random.Random(4128)
pick = R.choice
U = R.uniform
base = Path(__file__).resolve().parent
if not bpy.app.background or bpy.data.filepath:
    raise RuntimeError(
        "Run this script in a new background process, without an open project."
    )
if (base / "FZU.blend").exists():
    raise FileExistsError(
        "FZU.blend exists. Rename the previous file before rebuilding."
    )
bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
S.name = "福州大学 · 旗山校区生活区"
S.unit_settings.system = "METRIC"
bpy.context.preferences.filepaths.save_version = 0


def layer(name):
    c = bpy.data.collections.new(name)
    S.collection.children.link(c)
    return c


land = layer("00   地形与沙盘底座")
roads = layer("01   车行道与步道")
water = layer("02   生态人工湖与桥梁")
groups = [
    layer(x)
    for x in [
        "03   学生公寓 01–08",
        "04   学生公寓 09–24",
        "05   博学苑 25–36",
        "06   C区与D区",
        "07   公寓 46–51",
        "08   公寓 52–63",
        "09   研究生公寓 64",
    ]
]
public = layer("10   食堂与公共建筑")
home = layer("11   专家公寓")
sports = layer("12   运动场")
green = layer("13   行道树与庭院")
forest = layer("14   山林")
details = layer("15   交通与街景")
cams = layer("16   摄影与日光")
pal = dict(
    ivory="f9f4e6",
    wall="e7d5bc",
    white="f7f6ed",
    sand="eacdaa",
    brick="c97350",
    red="ae563d",
    clay="d89062",
    warm="edd6bd",
    navy="28475b",
    glass="467187",
    sky="8cb2bd",
    shade="344954",
    steel="637784",
    cool="aab8ba",
    roof="c4c2b9",
    pale="dbdad1",
    tile="b5aaa0",
    solar="405e70",
    edge="fff6df",
    gold="d39959",
    base="e6dec9",
    desk="e6eff5",
    grass="a4c87d",
    grass2="b6d78c",
    grass3="95bd75",
    ivy="699955",
    path="e8dbbf",
    walk="d4c8b3",
    road="869198",
    line="fff8d9",
    blue="277aa0",
    pool="4aaabb",
    lagoon="6cbfc1",
    shore="9dd7c9",
    wood="b67948",
    court="ce7455",
    paint="6b9d93",
    tree0="39805c",
    tree1="56904a",
    tree2="77a747",
    tree3="9fbe4d",
    tree4="639c69",
    tree5="3d846e",
    tree6="b5c860",
    tree7="679440",
    pink="e9948c",
    golden="e8af4e",
    trunk="75553d",
    black="23333c",
    car="df563e",
    cyan="56a7c4",
    yellow="f6bb46",
    linen="f4b991",
)


def srgb(h):
    def f(v):
        return v / 12.92 if v < 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return tuple(f(int(h[i : i + 2], 16) / 255) for i in [0, 2, 4]) + (1,)


mats = {}
for k, h in pal.items():
    m = bpy.data.materials.new(k)
    m.diffuse_color = srgb(h)
    m.use_nodes = True
    p = m.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = m.diffuse_color
    p.inputs["Roughness"].default_value = 0.75
    if k in ("pool", "lagoon", "glass", "solar", "sky"):
        p.inputs["Roughness"].default_value = 0.23
        p.inputs["Metallic"].default_value = 0.19
    mats[k] = m
unit = 1 / 1.775


def world(x, y, z):
    return ((x - 800) * unit, (1300 - y) * unit, z * unit)


def xy(x, y, a, l, b):
    return (x + l * cos(a) - b * sin(a), y + l * sin(a) + b * cos(a))


def rect(x, y, w, d, a=0):
    return rotate(
        box(x - w / 2, y - d / 2, x + w / 2, y + d / 2),
        a,
        origin=(x, y),
        use_radians=True,
    )


def curve(coords, n=2, closed=False):
    for _ in range(n):
        q = [] if closed else [coords[0]]
        for (x, y), (u, v) in zip(coords, coords[1:] + ([coords[0]] if closed else [])):
            q.extend(
                [
                    (0.75 * x + 0.25 * u, 0.75 * y + 0.25 * v),
                    (0.25 * x + 0.75 * u, 0.25 * y + 0.75 * v),
                ]
            )
        coords = q if closed else q + [coords[-1]]
    return coords


def smooth(coords, n=2):
    return Polygon(curve(coords, n, True)).buffer(0)


def disk(x, y, r, d=None):
    return scale(Point(x, y).buffer(r, quad_segs=12), 1, d / r if d else 1)


def polys(g):
    if g.is_empty:
        return
    if g.geom_type == "Polygon":
        yield g
    elif hasattr(g, "geoms"):
        for i in g.geoms:
            yield from polys(i)


class Mesh:
    def __init__(self):
        self.v = []
        self.f = []
        self.idx = []
        self.colors = {}

    def add(self, v, f, m):
        start = len(self.v)
        self.v.extend((x * unit, -y * unit, z * unit) for x, y, z in v)
        self.f.extend(tuple(start + j for j in face) for face in f)
        self.idx.extend([self.colors.setdefault(m, len(self.colors))] * len(f))

    def cube(self, x, y, z, w, d, h, m, a=0):
        c = cos(a) * w / 2
        s = sin(a) * w / 2
        t = -sin(a) * d / 2
        u = cos(a) * d / 2
        self.add(
            [
                (x + i * c + j * t, y + i * s + j * u, k)
                for k in (z, z + h)
                for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))
            ],
            [
                (0, 1, 2, 3),
                (7, 6, 5, 4),
                (0, 4, 5, 1),
                (1, 5, 6, 2),
                (2, 6, 7, 3),
                (3, 7, 4, 0),
            ],
            m,
        )

    def poly(self, g, z, m, b=None):
        for shape in polys(g):
            if shape.area < 0.001:
                continue
            tris = sh.constrained_delaunay_triangles(shape)
            for tri in tris.geoms:
                pts = list(tri.exterior.coords)[:-1]
                if tri.exterior.is_ccw:
                    pts.reverse()
                self.add([(x, y, z) for x, y in pts], [(0, 1, 2)], m)
                if b != None:
                    self.add([(x, y, b) for x, y in pts], [(2, 1, 0)], m)
            if b != None:
                for ring in [shape.exterior, *shape.interiors]:
                    p = list(ring.coords)
                    if ring.is_ccw:
                        p.reverse()
                    for (x, y), (u, v) in zip(p, p[1:]):
                        self.add(
                            [(x, y, b), (u, v, b), (u, v, z), (x, y, z)],
                            [(0, 1, 2, 3)],
                            m,
                        )

    def line(self, pts, w, z, m, b=None, n=0):
        self.poly(LineString(curve(pts, n)).buffer(w / 2, quad_segs=3), z, m, b)

    def cylinder(self, x, y, z, r, h, m, N=12, r2=None):
        pts = [
            (x + rr * cos(i * 2 * pi / N), y + rr * sin(i * 2 * pi / N), k)
            for rr, k in [(r, z), (r if r2 == None else r2, z + h)]
            for i in range(N)
        ]
        self.add(
            pts,
            [tuple(range(N)), tuple(reversed(range(N, 2 * N)))]
            + [(i, i + N, (i + 1) % N + N, (i + 1) % N) for i in range(N)],
            m,
        )

    def finish(self, name, col, x=0, y=0, z=0, a=0):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        for m in self.colors:
            me.materials.append(mats[m])
        me.polygons.foreach_set("material_index", self.idx)
        me.update()
        o = bpy.data.objects.new(name, me)
        col.objects.link(o)
        o.location = world(x, y, z)
        o.rotation_euler.z = -a
        return o


# Footprint follows the public general plan, shown in drawing coordinates.
site = smooth(
    [
        (140, 482),
        (211, 470),
        (420, 490),
        (665, 453),
        (865, 386),
        (1095, 177),
        (1155, 160),
        (1240, 426),
        (1320, 780),
        (1366, 1140),
        (1376, 1580),
        (1327, 1970),
        (1240, 2350),
        (1202, 2365),
        (658, 2299),
        (633, 2263),
        (645, 2080),
        (615, 1970),
        (486, 1750),
        (451, 1692),
        (618, 1626),
        (522, 1457),
        (350, 1549),
        (152, 1195),
        (91, 970),
        (91, 720),
    ],
    2,
)
# Adjacent school grounds are outside the residential site.
outside = smooth(
    [(847, 330), (868, 522), (1230, 408), (1410, 374), (1370, 12), (825, 16)], 1
)
site = site.difference(outside).buffer(-12).buffer(12)
g = Mesh()
for offset, z, b, m in [
    (10, -24, -34, "base"),
    (11, -20, -24, "gold"),
    (12, -2, -20, "ivory"),
    (12, -0.6, -2, "edge"),
    (0, 0, -0.6, "grass"),
]:
    g.poly(site.buffer(offset, quad_segs=3), z, m, b)
g.cube(800, 1300, -39, 24000, 24000, 4.8, "desk")
g.finish("象牙白模型底板 · 黄铜嵌边", land)
blocks = []
paths = []
avenues = []
lakes = []
trees = []
brown = Mesh()
lanes = Mesh()
pav = Mesh()
props = Mesh()


def path(pts, w=5, n=1):
    line = LineString(curve(pts, n))
    paths.append(line.buffer(w / 2, quad_segs=3))


def avenue(pts, w=14, n=2, marks=True, treeside=True):
    line = LineString(curve(pts, n))
    avenues.append((line, w, treeside))
    if marks:
        for i in range(6, int(line.length) - 6, 13):
            a = line.interpolate(i)
            b = line.interpolate(i + 6)
            if not site.contains(a) or not site.contains(b):
                continue
            lanes.cube(
                (a.x + b.x) / 2,
                (a.y + b.y) / 2,
                0.41,
                6,
                0.48,
                0.025,
                "line",
                atan2(b.y - a.y, b.x - a.x),
            )


def lake(pts, name):
    l = smooth(pts, 3)
    lakes.append(l)
    g = Mesh()
    for d, z, m in [
        (6, 0.16, "path"),
        (3, 0.23, "ivory"),
        (0, 0.25, "shore"),
        (-3, 0.27, "lagoon"),
        (-8, 0.29, "pool"),
    ]:
        g.poly(l.buffer(d, quad_segs=3), z, m)
    for j in range(int(l.area / 480)):
        x = U(l.bounds[0], l.bounds[2])
        y = U(l.bounds[1], l.bounds[3])
        if l.contains(Point(x, y).buffer(5)):
            g.cube(x, y, 0.31, 0.56, U(2, 8), 0.025, pick(["lagoon", "shore"]), 0.09)
    g.finish(name, water)


lake(
    [
        (869, 998),
        (985, 1008),
        (1015, 1240),
        (965, 1260),
        (943, 1363),
        (995, 1410),
        (1045, 1470),
        (1023, 1695),
        (924, 1700),
        (916, 1500),
        (878, 1250),
    ],
    "生态人工湖 · 主湖",
)
lake(
    [
        (926, 1757),
        (1028, 1762),
        (997, 1941),
        (970, 1975),
        (941, 1950),
        (956, 1860),
        (927, 1830),
    ],
    "生态人工湖 · 南段",
)
lake(
    [
        (492, 1213),
        (551, 1235),
        (564, 1290),
        (631, 1293),
        (665, 1370),
        (625, 1320),
        (564, 1326),
        (512, 1368),
        (484, 1306),
    ],
    "专家公寓 · 内湖",
)
lake(
    [(666, 1370), (710, 1433), (852, 1445), (850, 1493), (790, 1457), (708, 1447)],
    "林间水渠",
)
avenue(
    [
        (424, 499),
        (660, 467),
        (823, 417),
        (1040, 267),
        (1130, 183),
        (1198, 406),
        (1275, 694),
        (1322, 976),
        (1352, 1360),
        (1334, 1761),
        (1265, 2125),
        (1220, 2250),
        (951, 2219),
        (650, 2183),
    ],
    18,
    3,
)
avenue(
    [
        (155, 509),
        (432, 516),
        (475, 672),
        (570, 891),
        (666, 1019),
        (714, 1072),
        (830, 1058),
    ],
    12,
    2,
    False,
)
avenue(
    [
        (766, 445),
        (790, 669),
        (825, 928),
        (859, 1200),
        (892, 1500),
        (919, 1770),
        (949, 2135),
        (953, 2221),
    ],
    14,
)
avenue(
    [
        (818, 417),
        (926, 681),
        (989, 890),
        (1036, 1124),
        (1056, 1462),
        (1042, 1748),
        (1014, 1924),
        (951, 2219),
    ],
    15,
)
avenue([(881, 541), (1211, 444)], 13)
avenue([(580, 920), (824, 894), (971, 850), (1290, 756)], 13)
avenue([(1000, 976), (1314, 926)], 10, 1, False)
avenue([(1034, 1192), (1338, 1171)], 11, 1, False)
avenue([(1056, 1511), (1343, 1520)], 12, 1, False)
avenue([(470, 1710), (610, 1686), (754, 1575), (888, 1566)], 11, 2, False)
avenue([(548, 1846), (736, 1739), (902, 1727), (1329, 1748)], 22, 2, True, False)
avenue([(635, 1966), (930, 1944)], 12)
avenue([(1010, 1989), (1286, 2037)], 13)
avenue([(642, 2189), (643, 2021), (618, 1958), (459, 1683)], 14)
avenue(
    [
        (164, 512),
        (107, 773),
        (123, 1040),
        (195, 1241),
        (356, 1526),
        (517, 1430),
        (635, 1639),
    ],
    11,
    2,
    False,
)
avenue([(236, 1337), (421, 1218), (544, 1194), (857, 1194)], 10, 2, False)
avenue([(397, 1218), (518, 1436)], 9, 1, False)
for p in [
    [(668, 1194), (678, 1320), (754, 1320), (766, 1440)],
    [(755, 1198), (767, 1346), (855, 1365)],
    [(550, 1462), (672, 1444), (806, 1444)],
    [(677, 1365), (721, 1432), (850, 1438)],
    [(973, 839), (992, 917), (1303, 819)],
    [(617, 2009), (950, 2179)],
]:
    if p[0] not in [(617, 2009), (973, 839)]:
        path(p, 7)
for x, y in ((952, 2214), (914, 1728), (1042, 1734)):
    r = 29 if y > 2000 else 22
    lanes.cylinder(x, y, 0.32, r, 0.14, "road", 48)
    lanes.cylinder(x, y, 0.46, r * 0.61, 0.21, "ivory", 48)
    lanes.cylinder(x, y, 0.67, r * 0.52, 0.23, "ivy", 48)
    lanes.cylinder(x, y, 0.9, r * 0.35, 0.6, "grass2", 36)
    blocks.append(disk(x, y, r))
    if y > 2000:
        lanes.cylinder(x, y, 1.5, 8.6, 1.5, "ivory", 32)
        lanes.cylinder(x, y, 3, 7.6, 0.5, "lagoon", 32)
        for j in range(5):
            t = j * 2 * pi / 5
            lanes.cylinder(
                x + 3 * cos(t),
                y + 3 * sin(t),
                3.5,
                1.65,
                9 + 3 * sin(t),
                "gold",
                6,
                0.43,
            )
for x, y, a in [
    (1345, 1748, 0.04),
    (1303, 777, -0.30),
    (801, 433, -0.43),
    (526, 1799, 1.06),
    (227, 1317, 1.06),
]:
    for j in range(-4, 5):
        xx, yy = xy(x, y, a, 0, j * 1.75)
        if any(
            l.distance(Point(xx, yy)) < w / 2 - 2 for l, w, _ in avenues
        ) and site.contains(Point(xx, yy)):
            lanes.cube(xx, yy, 0.455, 7, 0.85, 0.03, "ivory", a)
for x, y, a in [
    (1295, 758, -0.31),
    (1327, 1747, 0.05),
    (1317, 922, -0.12),
    (780, 436, 1.16),
    (634, 2180, 0),
    (227, 1335, -0.5),
]:
    if not site.contains(Point(x, y)):
        continue
    p0 = xy(x, y, a, -23, 0)
    p1 = xy(x, y, a, 62, 0)
    avenue([p0, p1], 19, 0, False, False)
    for k in [-1, 1]:
        u, v = xy(x, y, a, 6, k * 8)
        props.cube(u, v, 0.4, 4.6, 2.5, 9, "wall", a)
        props.cube(u, v, 1, 4.85, 1.2, 7, "red", a)
        u, v = xy(x, y, a, 2, k * 14)
        props.cube(u, v, 0.39, 8.4, 7.5, 5, "glass", a)
        props.cube(u, v, 5.39, 10, 9, 0.8, "ivory", a)
        blocks.append(rect(u, v, 14, 13, a))
    u, v = xy(x, y, a, 6, 0)
    props.cube(u, v, 9.4, 6.4, 23, 1.6, "ivory", a)
    props.cube(u, v, 11, 5.7, 22, 0.74, "brick", a)
for x, y, angle in [
    (1050, 1703, 1.6),
    (1041, 1769, 1.69),
    (919, 1694, 1.49),
    (925, 1762, 1.49),
    (983, 877, 1.30),
    (1001, 957, 1.33),
    (1018, 1971, 1.76),
    (824, 873, 1.48),
]:
    for j in range(-4, 5):
        u, v = xy(x, y, angle, 0, j * 1.54)
        lanes.cube(u, v, 0.453, 6, 0.82, 0.035, "ivory", angle)
# Curving boardwalk over the lake
g = Mesh()
pts = curve(
    [(1046, 1242), (989, 1246), (939, 1290), (925, 1374), (960, 1434), (1047, 1498)], 3
)
p = LineString(pts)
blocks.append(p.buffer(11))
g.poly(p.buffer(8), 4, "wood", 2.7)
for off in (-7, 7):
    edge = p.offset_curve(off)
    for i in range(0, int(edge.length), 5):
        pt = edge.interpolate(i)
        g.cylinder(pt.x, pt.y, 4, 0.46, 2.1, "ivory", 6)
    g.poly(edge.buffer(0.4), 6.3, "ivory", 5.85)
for i in range(0, int(p.length), 20):
    pt = p.interpolate(i)
    g.cylinder(pt.x, pt.y, 0.3, 2.1, 2.5, "wall")
for x, y in [(952, 1333), (988, 1439), (1001, 1261)]:
    blocks.append(disk(x, y, 15))
    g.cylinder(x, y, 0.3, 15, 3.7, "wood", 16)
    for t in range(6):
        g.cylinder(
            x + 10 * cos(t * pi / 3), y + 10 * sin(t * pi / 3), 4, 0.65, 6, "red"
        )
    g.cylinder(x, y, 10, 14, 1.4, "ivory", 8, 13)
    g.cylinder(x, y, 11.4, 13.8, 6, "brick", 8, 1.5)
g.finish("湖心栈道与休憩亭", water)


def roof(g, x, y, w, d, h, material="roof", trim="white"):
    g.cube(x, y, h, w + 1, d + 1, 0.62, trim)
    g.cube(x, y, h + 0.62, w - 0.42, d - 0.42, 0.08, material)
    for j in (-1, 1):
        g.cube(x, y + j * d / 2, h + 0.62, w + 0.5, 0.5, 1.08, trim)
        g.cube(x + j * w / 2, y, h + 0.62, 0.48, d, 1.08, trim)


wings = {}


def dorm(num, x, y, w, deg, floors=6, d=23, idx=None):
    a = radians(deg)
    g = Mesh()
    C = g.cube
    wings[num] = (x, y, w, a)
    if idx == None:
        idx = (
            0 if num < 9 else 1 if num < 25 else 2 if num < 37 else 4 if num < 52 else 5
        )
    high = idx == 6
    h = floors * 5.65 + 1.35
    b = d / 2
    accent = ["brick", "clay", "brick", "red", "clay", "brick", "cool"][idx]
    plaster = "white" if high else ["warm", "wall", "sand", "warm", "wall", "pale"][idx]
    C(0, 0, 0.22, w, d, h - 0.22, plaster)
    C(0, 0, 0.25, w + 0.45, d + 0.45, 2.65, "steel")
    roof(g, 0, 0, w, d, h, pick(["roof", "pale", "tile"]) if not high else "pale")
    count = round((w - 4) / 6.6)
    step = (w - 4) / count
    for side in (-1, 1):
        sy = side * b
        for k in range(floors):
            z = 1.35 + k * 5.65
            C(0, sy + side * 1.18, z, w, 3, 0.53, "ivory")
            C(0, sy + side * 2.46, z + 0.5, w, 0.38, 0.58, accent)
            C(
                0,
                sy + side * 2.48,
                z + 1.12,
                w,
                0.26,
                0.98,
                "steel" if side == 1 else "cool",
            )
            C(0, sy + side * 2.52, z + 2.09, w, 0.37, 0.18, "white")
            for i in range(count):
                xx = (i - (count - 1) * 0.5) * step
                C(
                    xx,
                    sy + side * 0.08,
                    z + 0.54,
                    step * 0.77,
                    0.32,
                    3.94,
                    pick(["glass", "navy", "shade", "sky", "glass"]),
                )
                C(xx + 0.55, sy + side * 0.3, z + 0.55, 0.17, 0.21, 3.9, "white")
                if idx == 2 and R.random() < 0.24:
                    C(
                        xx,
                        sy + side * 1.98,
                        z + 1.6,
                        U(0.8, 2.3),
                        0.28,
                        1.5,
                        pick(["white", "cyan", "linen", "blue", "brick"]),
                    )
                if idx == 2 and i % 2 == 0:
                    C(
                        xx - step * 0.39,
                        sy + side * 1.04,
                        z + 3.82,
                        1.4,
                        1.14,
                        0.91,
                        "pale",
                    )
        for i in range(count + 1):
            xx = (i - count * 0.5) * step
            C(
                xx,
                sy + side * 1.28,
                1.2,
                0.52 if i % 3 else 0.87,
                2.85,
                h - 1.08,
                "ivory" if i % 3 else accent,
            )
        C(0, sy + side * 1.3, h, w + 0.95, 3.2, 0.87, "white")
        for xx in [-w * 0.28, w * 0.28] if w > 85 else [0]:
            C(xx, sy + side * 2.65, 0.38, 6.6, 2.4, h + 1.2, accent)
            C(xx, sy + side * 3.91, 2, 3, 0.3, h - 2, "glass")
            for k in range(floors):
                C(xx, sy + side * 4, k * 5.65 + 1.7, 3.25, 0.32, 0.48, "white")
            C(xx, sy + side * 2.65, h + 1.4, 7.8, 3.5, 0.78, "white")
        for k in range(floors):
            C(
                side * (w / 2 + 0.12),
                -d * 0.26,
                k * 5.65 + 2.45,
                0.36,
                2.2,
                3.3,
                "glass",
            )
            C(side * (w / 2 + 0.12), d * 0.26, k * 5.65 + 2.45, 0.36, 2.2, 3.3, "glass")
        C(side * (w / 2 + 0.12), 0, 1, 0.43, 5.5, h - 1, accent)
        C(side * (w / 2 + 0.36), 0, 3, 0.32, 2.05, h - 6, "sky")
        C(side * w * 0.29, 0, h + 0.69, 9, 8, 3.4, "white")
        C(side * w * 0.29, 0, h + 4.09, 10, 9, 0.54, "cool")
        for j in range(3):
            C(side * w * 0.29 + 2.15 * j - 2, 0, h + 4.63, 1.06, 5, 0.22, "steel")
        if w > 65:
            for j in range(3):
                C(side * (w * 0.1 + j * 3.4), -4, h + 0.85, 3.04, 5.4, 0.73, "solar")
        for j in range(2):
            C(side * (w * 0.35 + j * 2.86), d * 0.29, h + 0.75, 2.3, 2.6, 1.38, "cool")
            g.cylinder(
                side * (w * 0.35 + j * 2.86), d * 0.29, h + 2.13, 0.83, 0.19, "steel", 8
            )
        C(side * w * 0.18, 4, h + 0.72, w * 0.29, 0.24, 0.12, "white")
        if idx in (0, 1, 5):
            C(side * (w * 0.5 - 4), 0, h + 0.71, 7, d - 0.65, 0.61, accent)
        if idx == 2:
            C(side * w * 0.21, 7, h + 0.73, w * 0.38, 1, 0.29, "cool")
    C(0, b + 3.2, 0.34, 10, 4.1, 8.8, "steel")
    C(0, b + 5.31, 0.5, 8.1, 0.29, 7.9, "glass")
    for j in [-4, -2, 0, 2, 4]:
        C(j, b + 5.5, 0.5, 0.17, 0.26, 7.9, "white")
    C(0, b + 5.52, 5, 8.4, 0.35, 0.24, "white")
    C(0, b + 5.4, 9, 13, 7, 0.72, "ivory")
    C(0, b + 8.82, 9, 13, 0.27, 0.72, "red")
    C(0, b + 6.2, 0.29, 11, 5, 0.34, "pale")
    name = str(num) + "号楼" if isinstance(num, int) else str(num)
    obj = g.finish(name, groups[idx], x, y, 0, a)
    obj["地上层数（示意）"] = floors
    blocks.append(rect(x, y, w + 2, d + 9, a))
    pad = rect(x, y, w + 8, d + 17, a)
    pav.poly(pad, 0.21, "walk")
    for off in [-b - 7, b + 7]:
        path([xy(x, y, a, -w / 2 - 6, off), xy(x, y, a, w / 2 + 6, off)], 4, 0)
    # circular blue enamel building sign on the sunlit end wall
    if isinstance(num, int):
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=32, radius=2.85 * unit, depth=0.48 * unit
        )
        badge = bpy.context.object
        badge.name = name + " · 门牌"
        badge.data.materials.append(mats["blue"])
        for coll in list(badge.users_collection):
            coll.objects.unlink(badge)
        groups[idx].objects.link(badge)
        badge.parent = obj
        badge.location = ((w / 2 + 0.85) * unit, 0, (h - 6.7) * unit)
        badge.rotation_euler = (0, pi / 2, 0)
        c = bpy.data.curves.new("编号", "FONT")
        c.body = str(num)
        c.align_x = "CENTER"
        c.align_y = "CENTER"
        c.size = 3.52 * unit
        c.extrude = 0.06
        t = bpy.data.objects.new("楼号 " + str(num), c)
        groups[idx].objects.link(t)
        t.parent = obj
        t.location = ((w / 2 + 1.15) * unit, 0, (h - 6.7) * unit)
        t.rotation_euler = (pi / 2, 0, pi / 2)
        c.materials.append(mats["white"])


for i, (x, y, w) in enumerate(
    [
        (1045, 754, 124),
        (1190, 708, 116),
        (1018, 685, 116),
        (1173, 640, 99),
        (998, 616, 116),
        (1158, 569, 106),
        (983, 548, 132),
        (1134, 498, 126),
    ]
):
    dorm(i + 1, x, y, w, -17)
for i, (x, y, w, a) in enumerate(
    [
        (1230, 981, 116, -10),
        (1085, 1007, 104, -10),
        (1249, 1047, 98, -9),
        (1091, 1076, 97, -10),
        (1249, 1130, 117, -6),
        (1105, 1141, 105, -5),
        (1255, 1212, 108, -4),
        (1121, 1216, 107, -3),
        (1260, 1276, 98, -4),
        (1125, 1282, 104, -3),
        (1264, 1345, 103, -1),
        (1128, 1350, 101, -1),
        (1261, 1415, 103, 2),
        (1129, 1422, 101, 2),
        (1258, 1478, 105, 3),
        (1135, 1478, 107, 3),
        (1232, 1818, 101, 4),
        (1100, 1805, 87, 5),
        (1231, 1894, 86, 8),
        (1085, 1879, 76, 8),
        (1212, 1968, 100, 9),
        (1081, 1950, 87, 9),
        (1196, 2058, 104, 10),
        (1065, 2034, 90, 10),
        (1183, 2127, 82, 11),
        (1042, 2102, 79, 11),
        (1150, 2205, 85, 12),
        (1034, 2182, 89, 12),
    ]
):
    dorm(i + 9, x, y, w, a, 6)
for name, x, y, w, a in [
    ("C-1", 651, 1859, 85, -7),
    ("C-2", 760, 1820, 82, -6),
    ("C-3", 710, 1920, 128, -6),
    ("D-1", 727, 2001, 116, -6),
    ("D-2", 865, 1984, 101, -7),
    ("D-3", 726, 2078, 93, -4),
    ("D-4", 880, 2070, 87, -4),
    ("D-5", 757, 2153, 88, 0),
    ("D-6", 880, 2153, 96, 0),
]:
    dorm(name, x, y, w, a, 7, 24, 3)
for i, (x, y, w, a) in enumerate(
    [
        (619, 1777, 105, -30),
        (715, 1726, 58, -24),
        (828, 1692, 104, -6),
        (580, 1720, 125, -29),
        (698, 1647, 113, -32),
        (821, 1605, 115, -6),
    ]
):
    dorm(46 + i, x, y, w, a, 7 if i < 3 else 9, 21 if i < 3 else 26)
for i, (x, y, w) in enumerate(
    [
        (747, 877, 96),
        (628, 889, 76),
        (739, 804, 93),
        (599, 815, 81),
        (736, 732, 88),
        (577, 745, 94),
        (722, 661, 100),
        (562, 673, 120),
        (709, 585, 111),
        (542, 603, 151),
        (528, 521, 168),
        (698, 500, 109),
    ]
):
    dorm(52 + i, x, y, w, -6)
dorm("64号楼 · 北翼", 859, 1784, 81, -5, 13, 28, 6)
dorm("64号楼 · 南翼", 862, 1904, 103, -5, 13, 29, 6)
dorm("64号楼 · 临湖翼", 894, 1842, 89, 85, 11, 22, 6)
dorm("64号楼 · 内院", 850, 1850, 65, 85, 8, 20, 6)
# Covered connections between residential blocks
for left, right in [
    (10, 9),
    (14, 13),
    (24, 23),
    (26, 25),
    (30, 29),
    (32, 31),
    (36, 35),
    ("C-1", "C-2"),
    ("D-1", "D-2"),
    ("D-5", "D-6"),
    (53, 52),
    (61, 60),
    (62, 63),
]:
    x, y, w, a = wings[left]
    u, v, t, r = wings[right]
    x, y = xy(x, y, a, w / 2 - 1, 0)
    u, v = xy(u, v, r, 1 - t / 2, 0)
    ang = atan2(v - y, u - x)
    L = hypot(v - y, u - x)
    g = Mesh()
    for z in [0.4, 6.9]:
        g.cube(0, 0, z, L, 7.3, 0.7, "walk" if z < 2 else "white")
    for k in [-1, 1]:
        for j in range(1, int(L / 6) + 1):
            g.cube(
                (j / (int(L / 6) + 1) - 0.5) * L, 3 * k, 0.6, 0.74, 0.8, 6.5, "ivory"
            )
        g.cube(0, k * 3.5, 6.6, L, 0.47, 0.7, "red")
    g.cube(0, 0, 7.6, L, 6.8, 0.4, "clay")
    g.finish(
        str(left) + " – " + str(right) + "  连廊",
        details,
        (x + u) / 2,
        (y + v) / 2,
        0,
        ang,
    )
    blocks.append(rect((x + u) / 2, (y + v) / 2, L, 8, ang))


def hall(name, x, y, w, d, h, a=0, style=0):
    a = radians(a)
    g = Mesh()
    C = g.cube
    C(0, 0, 0.24, w, d, h, "warm")
    roof(g, 0, 0, w, d, h, "pale")
    for s in (-1, 1):
        for i in range(round(h / 8)):
            C(0, s * d / 2, i * 8 + 1, w - 1, 1, 5.7, "glass")
            C(s * w / 2, 0, i * 8 + 1, 1, d - 1, 5.7, "glass")
            C(0, s * (d / 2 + 0.5), i * 8 + 6.7, w + 3, 2, 1, "white")
            C(s * (w / 2 + 0.5), 0, i * 8 + 6.7, 2, d + 3, 1, "ivory")
        for i in range(-int(w / 2), int(w / 2) + 1, 8):
            C(i, s * (d / 2 + 0.3), 0.2, 1.1, 1.55, h, "white")
        for i in range(-int(d / 2), int(d / 2) + 1, 8):
            C(s * (w / 2 + 0.3), i, 0.2, 1.55, 1.1, h, "clay")
        C(s * w * 0.33, 0, h + 0.7, 0.23 * w, 0.65 * d, 3, "ivory")
        C(
            s * w * 0.33,
            0,
            h + 3.7,
            0.23 * w + 1,
            0.65 * d + 1,
            0.92,
            "brick" if style else "cool",
        )
        for i in range(3):
            C(s * w * 0.33, 6 * i - 6, h + 4.65, 0.18 * w, 4, 0.65, "solar")
    C(0, 0, h + 1, w * 0.25, d * 0.77, 3.2, "sky")
    for j in range(-3, 4):
        C(j * w / 27, 0, h + 4.2, 1.1, d * 0.77, 0.44, "white")
    C(w / 2, 0, 8, 22, d * 0.4, 1.3, "red")
    g.finish(name, public, x, y, 0, a)
    blocks.append(rect(x, y, w + 4, d + 4, a))
    pav.poly(rect(x, y, w + 18, d + 17, a), 0.2, "path")


hall("学生食堂 · 西楼", 1113, 1617, 90, 135, 24, 3, 1)
hall("学生食堂 · 东楼", 1240, 1621, 91, 138, 24, 3, 1)
hall("学生餐厅", 1161, 919, 195, 35, 24, -10, 1)
hall("湖畔公共建筑", 878, 1008, 43, 176, 32, -5)
hall("电镜中心", 766, 1025, 98, 34, 24, -5)
hall("电镜中心 · 西翼", 673, 986, 85, 34, 16, 49)
hall("后勤服务", 853, 768, 26, 51, 8, -5)
g = Mesh()
g.cube(1177, 1650, 10, 49, 12, 6, "glass", 0.05)
g.cube(1177, 1650, 16, 50, 13, 0.9, "ivory", 0.05)
p = rotate(disk(1218, 867, 21, 37), 35)
g.poly(p, 22, "glass", 0.25)
g.poly(p.buffer(2), 24, "ivory", 22)
g.poly(p.buffer(-2), 24.4, "clay", 24)
blocks.append(p)
g.finish("食堂 · 连廊与椭圆餐厅", public)
# The hillside housing is represented by smaller pitched and flat-roof courtyard blocks.
for i, (x, y, n, a) in enumerate(
    [
        (724, 1110, 2, -6),
        (694, 1169, 3, -6),
        (581, 1232, 4, 8),
        (696, 1243, 2, -6),
        (772, 1230, 3, -5),
        (675, 1297, 3, -5),
        (773, 1286, 3, -5),
        (780, 1337, 3, -4),
        (591, 1365, 2, -3),
        (581, 1415, 2, -4),
        (596, 1467, 3, -5),
        (640, 1512, 4, -4),
        (667, 1564, 3, -4),
        (760, 1490, 2, -5),
        (768, 1544, 4, -5),
        (730, 1391, 5, 6),
        (219, 1130, 1, -30),
        (243, 1176, 1, -30),
        (272, 1221, 1, -30),
        (296, 1266, 1, -30),
        (300, 1344, 3, -30),
        (321, 1391, 2, -30),
        (366, 1432, 3, -30),
        (387, 1475, 3, -30),
        (423, 1334, 2, -30),
        (444, 1379, 2, -30),
        (468, 1419, 2, -30),
    ]
):
    a = radians(a)
    g = Mesh()
    sep = 52 if i in [0, 1, 20, 21] else 26
    for k in range(n):
        xx = k * sep
        w = 34 if sep == 52 or n == 1 else 23
        h = 15.4
        g.cube(xx, 0, 0.21, w, 21, h, "ivory")
        for j in (-1, 1):
            for f in range(3):
                g.cube(xx, j * 10.5, 1.5 + f * 5, w - 4, 1, 2.9, "glass")
                g.cube(xx, j * 11, 1 + f * 5, w - 3, 2, 0.47, "white")
        g.cube(xx, 0, h, w + 2, 23, 1, "ivory")
        g.cube(xx, 0, h + 1, w, 21, 1, "brick" if i % 3 else "steel")
        g.cube(xx - 4, 0, h + 2, 7, 16, 1.7, "clay" if i % 3 else "cool")
        u, v = xy(x, y, a, xx, 0)
        blocks.append(rect(u, v, w + 2, 24, a))
    g.finish("专家公寓 %02d" % (i + 1), home, x, y, 0, a)
    path([xy(x, y, a, -20, 17), xy(x, y, a, (n - 1) * sep + 19, 17)], 5)
# Groups of courts with playing lines, boards and hoops
for x, y, num, a in [(706, 2250, 4, 7), (1022, 2291, 3, 7), (825, 479, 2, -18)]:
    a = radians(a)
    for i in range(num):
        xx, yy = xy(x, y, a, 36 * i, 0)
        g = Mesh()
        g.cube(0, 0, 0.1, 34, 58, 0.25, "paint")
        g.cube(0, 0, 0.35, 28, 50, 0.045, "court")
        g.poly(rect(0, 0, 28, 50).boundary.buffer(0.21), 0.41, "white")
        g.cube(0, 0, 0.42, 28, 0.36, 0.04, "white")
        for j in [-1, 1]:
            g.cube(0, 20 * j, 0.4, 8, 10, 0.07, "paint")
            g.poly(disk(0, 15 * j, 4).boundary.buffer(0.17), 0.5, "white")
            g.cube(0, 25 * j, 0.48, 0.64, 0.65, 6, "white")
            g.cube(0, 23 * j, 5.5, 3.6, 0.31, 2.1, "ivory")
            g.cube(0, 24 * j, 5.51, 0.5, 2, 0.37, "steel")
        g.poly(disk(0, 0, 4).boundary.buffer(0.18), 0.5, "white")
        g.finish("篮球场", sports, xx, yy, 0, a)
        blocks.append(rect(xx, yy, 35, 59, a))

for x, y, rx, ry, ang in [
    (1083, 658, 14, 98, -17),
    (1167, 1077, 19, 46, -8),
    (1158, 1886, 22, 57, 8),
    (1107, 2116, 21, 57, 11),
    (799, 2080, 17, 51, -5),
    (653, 745, 18, 65, -5),
    (962, 2024, 20, 60, 9),
    (628, 555, 17, 15, 0),
]:
    p = rotate(disk(x, y, rx, ry), ang)
    pav.poly(p.buffer(4), 0.26, "path")
    pav.poly(p, 0.28, "grass2")
    pav.poly(p.buffer(-5), 0.31, "ivy")
    blocks.append(disk(x, y, rx * 0.65))
    pav.poly(disk(x, y, rx * 0.65), 0.34, "ivory")
    pav.poly(disk(x, y, rx * 0.49), 0.37, "lagoon")
    for j in range(10):
        t = j * pi / 5
        u, v = xy(x, y, radians(ang), rx * cos(t) * 0.8, ry * sin(t) * 0.88)
        trees.append((u, v, 0, U(0.55, 0.85), j % 4))
for x, y, dx, dy in [
    (1121, 734, 1119, 764),
    (1127, 1038, 1210, 1023),
    (1100, 1146, 1245, 1130),
    (1090, 1250, 1307, 1240),
    (1077, 1387, 1310, 1379),
    (1053, 1839, 1272, 1856),
    (1035, 1910, 1248, 1944),
    (1006, 2062, 1239, 2104),
    (994, 2136, 1215, 2182),
    (663, 2040, 923, 2025),
    (667, 2112, 932, 2112),
    (634, 1889, 800, 1880),
    (469, 562, 771, 534),
    (512, 630, 774, 609),
    (528, 702, 784, 685),
    (551, 784, 790, 760),
    (588, 855, 790, 833),
]:
    path([(x, y), (dx, dy)], 4)
for pts in [
    [(1096, 528), (1161, 736)],
    [(1152, 949), (1187, 1183)],
    [(1184, 1186), (1193, 1511)],
    [(1188, 1785), (1146, 1999)],
    [(1133, 2000), (1092, 2229)],
    [(622, 492), (666, 900)],
    [(804, 1953), (810, 2206)],
    [(515, 1736), (756, 1605), (872, 1613), (884, 1727)],
    [(600, 917), (642, 989), (717, 1059), (808, 1047)],
    [(1087, 1446), (1326, 1447)],
    [(1211, 1523), (1195, 1732)],
    [(864, 509), (810, 558), (829, 745), (871, 825), (951, 809)],
    [(984, 1199), (1022, 1178)],
    [
        (430, 531),
        (305, 542),
        (179, 537),
        (165, 747),
        (188, 998),
        (275, 1027),
        (399, 1019),
        (472, 932),
        (369, 805),
        (198, 786),
    ],
    [(939, 1984), (964, 2099), (934, 2178)],
]:
    path(pts, 6, 2)


def union(items):
    return unary_union(items)


bld = union(blocks)
lks = union(lakes)
rd = union([l.buffer(w / 2, quad_segs=4) for l, w, _ in avenues])
rd = rd.intersection(site.buffer(7))
foot = union(paths).intersection(site).difference(lks)
pav.poly(foot, 0.18, "path")
pav.poly(rd.buffer(3.6, quad_segs=3).intersection(site.buffer(8)), 0.32, "walk")
lanes.poly(rd.buffer(0.73), 0.36, "ivory")
lanes.poly(rd, 0.39, "road")
for l, w, side in avenues:
    if w >= 12:
        for d in [w / 2 - 1, 1 - w / 2]:
            lanes.poly(l.offset_curve(d).buffer(0.15).intersection(site), 0.425, "pale")
pav.finish("步道、广场与庭院", roads)
lanes.finish("主干道、环岛与道路标线", roads)
print("streets done", flush=True)
# Relief, elliptical ridgeline and tree canopy.
hill = smooth(
    [
        (175, 567),
        (292, 531),
        (398, 595),
        (367, 709),
        (448, 804),
        (504, 924),
        (615, 1080),
        (599, 1152),
        (483, 1113),
        (383, 979),
        (220, 1057),
        (155, 969),
        (127, 785),
    ],
    3,
)


def ht(x, y):
    def bump(u, v, rx, ry):
        return math.exp(-(((x - u) / rx) ** 2) - ((y - v) / ry) ** 2)

    return (
        58 * bump(274, 714, 127, 182)
        + 39 * bump(335, 874, 136, 114)
        + 25 * bump(495, 1021, 98, 120)
    ) * min(1, hill.boundary.distance(Point(x, y)) / 55)


g = Mesh()
pts = [
    (x + U(-5, 5), y + U(-5, 5))
    for x in range(125, 624, 14)
    for y in range(530, 1150, 14)
    if hill.contains(Point(x, y))
] + list(hill.exterior.coords)[:-1]
for tri in sh.delaunay_triangles(sh.MultiPoint(pts)).geoms:
    if not hill.covers(tri.centroid):
        continue
    p = list(tri.exterior.coords)[:3]
    if tri.exterior.is_ccw:
        p.reverse()
    g.add(
        [(x, y, 0.15 + ht(x, y)) for x, y in p],
        [(0, 1, 2)],
        pick(["ivy", "grass3", "grass3", "grass"]),
    )
g.finish("山地 · 三角网地貌", land)
# small shelters for bicycles, and courtyard shade structures
for x, y, a in [
    (1038, 2214, 11),
    (1142, 2240, 11),
    (1112, 2002, 9),
    (1223, 2025, 9),
    (1090, 1775, 4),
    (1236, 1784, 4),
    (1160, 1498, 2),
    (749, 1947, -6),
    (649, 474, -6),
    (593, 930, -6),
]:
    a = radians(a)
    if not site.contains(Point(x, y)):
        continue
    g = Mesh()
    for i in range(-3, 4):
        g.cube(i * 6, 0, 0.4, 0.5, 0.5, 4.9, "steel")
        g.cube(i * 6, 0, 5.3, 5.93, 7, 0.39, "sky")
        g.cube(i * 6 - 3, 0, 5.3, 0.3, 7.4, 0.54, "white")
        for j in [-1, 1]:
            g.cube(
                i * 6 + 1.43 * j,
                0,
                1,
                1.2,
                3,
                1,
                pick(["blue", "yellow", "car", "navy", "steel"]),
            )
            for t in [-1, 1]:
                g.cube(i * 6 + 1.43 * j, t * 1.3, 0.36, 0.6, 1, 0.86, "black")
    g.finish("车棚", details, x, y, 0, a)
    blocks.append(rect(x, y, 43, 8, a))
exclude = union(
    [
        bld.buffer(2.7),
        rd.buffer(1),
        foot.buffer(0.2),
        lks.buffer(2),
        union(blocks[-10:]),
    ]
)
# linked broadleaved trees
bm = bmesh.new()
bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1)
bm.verts.ensure_lookup_table()
bm.verts.index_update()
verts = [tuple(v.co) for v in bm.verts]
faces = [tuple(v.index for v in reversed(f.verts)) for f in bm.faces]
bm.free()
models = []
for k in range(30):
    g = Mesh()
    g.cylinder(0, 0, 0, 0.79, 10, "trunk", 7, 0.38)
    h = U(10, 14)
    r = U(4.4, 6.9)
    color = "tree" + str(k % 8) if k < 27 else ["pink", "golden", "pink"][k - 27]
    for j in range(5):
        a = pi * 0.5 * j + U(-0.4, 0.4)
        u, v = (cos(a) * r * 0.62, sin(a) * r * 0.62) if j else (0, 0)
        rr = r * U(0.52, 0.74) if j else r * 0.87
        z = h + U(-2, 1) if j else h + 3
        g.add(
            [
                (
                    u + xx * rr * U(0.87, 1.14),
                    v + yy * rr * U(0.89, 1.14),
                    z + zz * rr * 1.24 * U(0.87, 1.16),
                )
                for xx, yy, zz in verts
            ],
            faces,
            color,
        )
    me = g.finish("树种", green)
    models.append(me.data)
    bpy.data.objects.remove(me, do_unlink=True)

sh.prepare(exclude)
sh.prepare(site)
sh.prepare(hill)
taken = {}


def plant(x, y, z, s, k):
    key = (int(x / 10), int(y / 10))
    for u in range(key[0] - 1, key[0] + 2):
        for v in range(key[1] - 1, key[1] + 2):
            for a, b, t in taken.get((u, v), []):
                if (x - a) ** 2 + (y - b) ** 2 < (4.8 * (s + t)) ** 2:
                    return
    taken.setdefault(key, []).append((x, y, s))
    o = bpy.data.objects.new("山林" if z > 1 else "乔木", models[k])
    (forest if z > 1 else green).objects.link(o)
    o.location = world(x, y, z)
    o.rotation_euler.z = U(0, 6.28)
    o.scale = (s, s, s * U(0.86, 1.17))


for tree in trees:
    plant(*tree)


def can(x, y):
    return sh.contains_xy(site, x, y) and not sh.contains_xy(exclude, x, y)


for l, w, side in avenues:
    for off in (w / 2 + 5, -w / 2 - 5):
        line = l.offset_curve(off)
        for i in range(2, int(line.length), 15):
            p = line.interpolate(i)
            x = p.x
            y = p.y
            if side and can(x, y):
                plant(
                    x,
                    y,
                    0,
                    U(0.73, 1.07),
                    pick([0, 1, 2, 4, 5, 7, 9, 10, 11, 12, 14, 16, 19, 21, 22, 24, 26]),
                )
        for i in range(13, int(line.length), 49):
            p = line.interpolate(i)
            x = p.x
            y = p.y
            if can(x, y):
                props.cylinder(x, y, 0.25, 0.29, 9.1, "steel", 7)
                props.cylinder(x, y, 9.35, 0.78, 1.4, "ivory", 8)
                props.cylinder(x, y, 10.75, 0.93, 0.46, "navy", 8)
    for i in range(19, int(l.length) - 10, 22):
        if R.random() > 0.25:
            continue
        q = l.interpolate(i)
        q2 = l.interpolate(i + 2)
        a = atan2(q2.y - q.y, q2.x - q.x)
        x, y = xy(q.x, q.y, a, 0, pick([-1, 1]) * w * 0.22)
        if not site.contains(Point(x, y).buffer(4)) or bld.contains(Point(x, y)):
            continue
        m = pick(["white", "white", "steel", "blue", "car", "navy", "yellow", "ivory"])
        props.cube(x, y, 0.82, 7.65, 3.22, 1.58, m, a)
        props.cube(x, y, 2.4, 4.5, 3.06, 1.02, "navy", a)
        props.cube(x, y, 3.42, 3.46, 3.1, 0.27, m, a)
        for dx in [-2.48, 2.48]:
            for dy in [-1.55, 1.55]:
                u, v = xy(x, y, a, dx, dy)
                props.cube(u, v, 0.43, 1.32, 0.41, 1.27, "black", a)
for j in range(9950):
    x = U(110, 1361)
    y = U(220, 2340)
    if not can(x, y):
        continue
    if sh.contains_xy(hill, x, y):
        continue
    if x > 903 and y < 437 and x < 1180:
        continue
    s = U(0.45, 1.11)
    if bld.distance(Point(x, y)) < 6:
        s *= 0.74
    plant(x, y, 0, s, R.randrange(27) if R.random() < 0.944 else R.randrange(27, 30))
for j in range(5500):
    x = U(130, 620)
    y = U(533, 1150)
    if sh.contains_xy(hill, x, y) and can(x, y):
        plant(
            x,
            y,
            max(0, ht(x, y) - 1.1),
            U(0.8, 1.57),
            pick([0, 1, 2, 4, 5, 7, 8, 9, 10, 12, 16, 17, 20, 21, 23, 24, 25]),
        )
props.finish("路灯和车辆", details)
print("trees", len(green.objects), len(forest.objects), flush=True)
# Studio lighting
W = bpy.data.worlds.new("天光")
W.use_nodes = True
W.node_tree.nodes["Background"].inputs[0].default_value = (0.73, 0.86, 1, 1)
W.node_tree.nodes["Background"].inputs[1].default_value = 0.52
S.world = W
light = bpy.data.lights.new("午后阳光", "SUN")
light.energy = 4.1
light.angle = 0.10
light.color = (1, 0.868, 0.71)
sun = bpy.data.objects.new("午后阳光", light)
cams.objects.link(sun)
sun.rotation_euler = Vector((0.33, -0.95, 1.05)).to_track_quat("Z", "Y").to_euler()


def cam(name, x, y, z, az, el, width):
    data = bpy.data.cameras.new(name)
    data.type = "ORTHO"
    data.ortho_scale = width
    data.clip_start = 0.1
    data.clip_end = 8000
    o = bpy.data.objects.new(name, data)
    cams.objects.link(o)
    az, el = radians(az), radians(el)
    d = Vector((cos(az) * cos(el), -sin(az) * cos(el), sin(el)))
    o.location = Vector(world(x, y, z)) + d * 2000
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    return o


main = cam("01 · 生活区全景", 750, 1215, 5, 21, 43, 1395)
close = cam("02 · 博学苑", 1084, 2087, 13, 58, 33, 297)
lakecam = cam("03 · 湖畔", 979, 1502, 11, 25, 34, 538)
top = cam("04 · 总平面", 735, 1260, 0, 0, 89.95, 1405)
S.camera = main
S.render.engine = "CYCLES"
S.cycles.samples = 24
S.cycles.adaptive_threshold = 0.021
S.cycles.use_denoising = True
S.cycles.max_bounces = 4
S.cycles.diffuse_bounces = 2
S.render.resolution_x = 3840
S.render.resolution_y = 2160
S.render.resolution_percentage = 100
S.render.image_settings.file_format = "PNG"
S.render.filepath = "//FZU-render.png"
S.view_settings.view_transform = "AgX"
S.view_settings.look = "AgX - Medium High Contrast"
S.view_settings.exposure = 0.07
for scr in bpy.data.screens:
    for area in scr.areas:
        if area.type == "VIEW_3D":
            sp = area.spaces.active
            sp.clip_end = 9000
            sp.clip_start = 0.1
            sp.shading.color_type = "MATERIAL"
            sp.shading.show_cavity = True
            sp.shading.cavity_type = "WORLD"
            sp.overlay.show_overlays = False
            sp.region_3d.view_perspective = "CAMERA"
            sp.region_3d.view_camera_zoom = 12
            sp.region_3d.view_distance = 840
readme = bpy.data.texts.new("关于模型.txt")
readme.write("""福州大学 · 旗山校区生活区
按闽侯县自然资源和规划局2023年10月公示的调整后总平面图手工转绘。按图示比例估算，楼层与外观、景观、场地及道路均已简化。仅供视觉展示，非测绘或施工模型。
参考 https://www.minhou.gov.cn/xjwz/zwgk/ghjh/zxgh/202310/t20231019_4700821.htm
64号楼 https://hjz.fzu.edu.cn/info/1071/2162.htm
对象按片区分组。相机 01 全景，02 博学苑，03 湖畔，04 俯视。1 个 Blender 单位为 1 米。""")
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = None
bpy.ops.wm.save_as_mainfile(filepath=str(base / "FZU.blend"), compress=True)
print("Saved", flush=True)
