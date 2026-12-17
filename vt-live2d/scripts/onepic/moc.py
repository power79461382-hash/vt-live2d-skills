"""Small, deterministic MOC3 v4.00 encoder for the OnePic mesh/warp subset.

Geometry is authored in source pixels (Y down), with no data from another rig.
Every parameter owns one list of knots. A binding is an ordered Cartesian
product of parameters; the first axis varies fastest. Index arrays count
elements, not bytes. The only byte offsets are the section directory.
"""

from dataclasses import dataclass
from itertools import product
import re
import struct

import numpy as np


def require(condition, message):
    if not condition:
        raise ValueError(message)


def grid(box, columns, rows):
    left, t, r, b = box
    x, y = np.meshgrid(np.linspace(left, r, columns + 1), np.linspace(t, b, rows + 1))
    return np.column_stack((x.ravel(), y.ravel()))


def triangles(columns, rows):
    n = columns + 1
    start = np.arange(n * rows).reshape(rows, n)[:, :-1].reshape(-1, 1)
    return (start + np.array([0, n, 1, 1, n, n + 1])).reshape(-1, 3)


def area2(points, indices):
    a, b, c = points[indices].transpose(1, 0, 2)
    return (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])


def field(dtype, seq):
    return np.ascontiguousarray(seq, dtype=dtype).tobytes()


def ids(seq):
    return b"".join(s.encode("ascii").ljust(64, b"\0") for s in seq)


def valid_id(name):
    require(re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,62}", name), "Invalid identifier: " + str(name))


@dataclass
class Surface:
    name: str
    parent: int
    binding: int
    keys: list
    box: tuple = ()
    cols: int = 0
    rows: int = 0
    uv: object = None
    tris: object = None
    page: int = 0
    part: str = "Body"
    mask: str = ""


class Rig:
    def __init__(self, width, height, ppu=None):
        self.size = np.array([width, height], dtype=float)
        self.origin = self.size * 0.5
        self.ppu = float(ppu or max(width, height) * 0.5)
        self.params = {}
        self.bands = [()]
        self.warps = []
        self.meshes = []
        self.names = set()

    def param(self, name, stops=(-1.0, 0.0, 1.0), default=0.0):
        valid_id(name)
        require(
            name not in self.params
            and len(stops) >= 2
            and default in stops
            and np.isfinite(stops).all()
            and np.all(np.diff(stops) > 0),
            "Bad parameter: " + name,
        )
        self.params[name] = (tuple(stops), default)

    def _surface(self, name, parent, axes, points, mutate):
        valid_id(name)
        require(name not in self.names and len(axes) == len(set(axes)), "Duplicate ID or axis: " + name)
        self.names.add(name)
        axes = tuple(axes)
        if axes not in self.bands:
            self.bands.append(axes)
        if parent is None:
            index, base, span = -1, self.origin, self.ppu
        else:
            index = self.warps.index(parent)
            box = np.asarray(parent.box)
            base, span = box[:2], box[2:] - box[:2]
        keys = []
        for vals in product(*(self.params[k][0] for k in reversed(axes))):
            p = points.copy()
            opacity = 1.0
            if mutate:
                out = mutate(p, **dict(zip(axes, reversed(vals), strict=True)))
                if out is not None:
                    opacity = float(out)
            require(np.isfinite(p).all() and 0 <= opacity <= 1, "Invalid key: " + name)
            keys.append((((p - base) / span).astype("<f4"), opacity))
        return Surface(name, index, self.bands.index(axes), keys)

    def warp(self, name, parent, axes, bounds, cols, rows, mutate):
        points = grid(bounds, cols, rows)
        s = self._surface(name, parent, axes, points, mutate)
        s.box, s.cols, s.rows = tuple(bounds), cols, rows
        tri = triangles(cols, rows)
        for p, _ in s.keys:
            require((area2(p, tri) < -1e-11).all(), "Folded warp: " + name)
        self.warps.append(s)
        return s

    def mesh(self, name, parent, axes, points, uv, indices, page, part, mutate=None, mask=""):
        valid_id(part)
        require(
            3 <= len(points) <= 32767
            and points.shape == uv.shape
            and len(indices)
            and indices.min() >= 0
            and indices.max() < len(points)
            and np.all((uv >= 0) & (uv <= 1))
            and page >= 0,
            "Invalid mesh: " + name,
        )
        s = self._surface(name, parent, axes, points, mutate)
        s.uv, s.tris, s.page, s.part, s.mask = uv, indices, page, part, mask
        for p, _ in s.keys:
            require((area2(p, indices) < -1e-11).all(), "Folded mesh: " + name)
        self.meshes.append(s)
        return s

    def encode(self):
        w, m, p = self.warps, self.meshes, self.params
        parts = list(dict.fromkeys(s.part for s in m))
        n, d, a, b = len(parts), len(w), len(m), len(p)
        require(n and a and b and len(self.bands) > 1, "No live surfaces")
        require(set(p) == {key for band in self.bands for key in band}, "Unused parameter")
        require(500 + a < 32768, "Too many meshes")
        sections = {}

        def put(key, data):
            require(key not in sections, "Duplicate section")
            sections[key] = data

        def col(key, seq, typ="<i4"):
            put(key, field(typ, list(seq)))

        def begin(seq):
            return np.cumsum([0] + list(seq))[:-1]

        def repeat(key, value, count):
            col(key, [value] * count)

        def runtime(key, count):
            put(key, bytes(count * 8))

        # Parts, warp-only hierarchy and ArtMesh tables.
        runtime(2, n)
        put(3, ids(["Part" + s for s in parts]))
        repeat(4, 0, n)
        col(5, range(n))
        for i in (6, 7, 8):
            repeat(i, 1, n)
        repeat(9, -1, n)
        runtime(10, d)
        put(11, ids([s.name for s in w]))
        col(12, (s.binding for s in w))
        repeat(13, 1, d)
        repeat(14, 1, d)
        repeat(15, -1, d)
        col(16, (s.parent for s in w))
        repeat(17, 0, d)
        col(18, range(d))
        col(19, (s.binding for s in w))
        col(20, begin(len(s.keys) for s in w))
        col(21, (len(s.keys) for s in w))
        col(22, ((s.cols + 1) * (s.rows + 1) for s in w))
        col(23, (s.rows for s in w))
        col(24, (s.cols for s in w))
        for i in range(29, 33):
            runtime(i, a)
        names = [s.name for s in m]
        put(33, ids(names))
        col(34, (s.binding for s in m))
        col(35, begin(len(s.keys) for s in m))
        col(36, (len(s.keys) for s in m))
        repeat(37, 1, a)
        repeat(38, 1, a)
        col(39, (parts.index(s.part) for s in m))
        col(40, (s.parent for s in m))
        col(41, (s.page for s in m))
        col(42, [4] * a, "u1")  # double sided
        col(43, (len(s.uv) for s in m))
        col(44, begin(s.uv.size for s in m))
        col(45, begin(s.tris.size for s in m))
        col(46, (s.tris.size for s in m))
        clips = []
        offsets = []
        for s in m:
            offsets.append(len(clips) if s.mask else 0)
            if s.mask:
                require(s.mask != s.name, "Self mask")
                clips.append(names.index(s.mask))
        col(47, offsets)
        col(48, (int(bool(s.mask)) for s in m))
        # Parameters and their knot ranges.
        runtime(49, b)
        put(50, ids(p))
        col(51, (knots[-1] for knots, _ in p.values()), "<f4")
        col(52, (knots[0] for knots, _ in p.values()), "<f4")
        col(53, (v for _, v in p.values()), "<f4")
        repeat(54, 0, b)
        repeat(55, 3, b)
        col(56, range(b))
        repeat(57, 1, b)
        col(58, [500] * n, "<f4")
        # Keyform records reference one shared stream of positions.
        positions = bytearray()

        def append(surfaces, alpha_key, offset_key):
            off = []
            alpha = []
            for surface in surfaces:
                for pts, opacity in surface.keys:
                    off.append(len(positions) // 4)
                    positions.extend(pts.tobytes())
                    alpha.append(opacity)
            col(alpha_key, alpha, "<f4")
            col(offset_key, off)
            return len(off)

        wk = append(w, 59, 60)
        mk = append(m, 68, 70)
        col(69, (500 + j for j, s in enumerate(m) for _ in s.keys), "<f4")
        put(71, positions)
        axes = {k: i for i, k in enumerate(p)}
        refs = [axes[k] for band in self.bands for k in band]
        col(72, refs)
        col(73, begin(len(band) for band in self.bands))
        col(74, map(len, self.bands))
        col(75, begin(len(knots) for knots, _ in p.values()))
        col(76, (len(knots) for knots, _ in p.values()))
        knots = [v for x, _ in p.values() for v in x]
        col(77, knots, "<f4")
        put(78, field("<f4", np.vstack([s.uv for s in m])))
        put(79, field("<i2", np.vstack([s.tris for s in m])))
        col(80, clips or [-1])
        for key, x in enumerate([0, a, a, 499 + a, 500], start=81):
            col(key, [x])
        repeat(86, 0, a)
        col(87, range(a))
        repeat(88, -1, a)
        repeat(101, 1, d)
        counts = [
            n,
            d,
            d,
            0,
            a,
            b,
            n,
            wk,
            0,
            mk,
            len(positions) // 4,
            len(refs),
            len(self.bands),
            b,
            len(knots),
            len(sections[78]) // 4,
            len(sections[79]) // 2,
            len(sections[80]) // 4,
            1,
            a,
            0,
            0,
            0,
        ]
        put(0, struct.pack("<23I", *counts).ljust(128, b"\0"))
        put(1, struct.pack("<5fB", self.ppu, *self.origin, *self.size, 0))
        body = bytearray(1984)
        body[:5] = b"MOC3\x03"
        for i in range(102):
            struct.pack_into("<I", body, 64 + i * 4, len(body))
            body.extend(sections.get(i, b""))
            body.extend(bytes((-len(body)) % 64))
        return bytes(body + bytes(64))
