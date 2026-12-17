"""Attach a continuous, grounded body, independent eye rigs and a speaking mouth."""

from __future__ import annotations

import math

import cv2
import numpy as np

from .features import isolate
from .layers import extend, labels, pack, smooth
from .moc import Rig, grid, require, triangles


def separate(rgba, face, logits):
    ids, plan, profile = labels(rgba, face, logits)
    clean, expressions, fills = isolate(rgba, face, logits, ids, plan)
    profile["feature_fill_px"] = fills
    coverage = cv2.distanceTransform((rgba[:, :, 3] > 216).astype("uint8"), cv2.DIST_L2, 5)
    interior = coverage > 0.053 * face.span
    parts = [
        extend(clean, ids, n, margin, name, group, interior)
        for n, (name, group, margin) in enumerate(plan, 1)
        if profile["counts"][name]
    ]
    parts.extend(expressions)
    pages = pack(parts)
    return parts, pages, profile, clean, ids


def author(rgba, face, pieces, profile):
    height, width = rgba.shape[:2]
    rig = Rig(width, height)
    d = face.span
    top = face.chin[1]
    body_h = height - top
    cx = profile["center"]
    long = profile["long_body"]
    full = (0.0, 0.0, width, height)
    axis = (-30.0, 0.0, 30.0)
    names = {piece.name for piece in pieces}
    require("Fringe" in names and "Torso" in names, "A distinct crown and torso are required.")
    for name in ("AngleX", "AngleY", "AngleZ", "BodyAngleX", "BodyAngleY", "BodyAngleZ"):
        rig.param("Param" + name, axis)
    for name in (
        "TrackShiftX",
        "TrackShiftY",
        "WeightX",
        "FabricX",
        "FabricY",
        "HairWave",
        "HairFloat",
        "MouthForm",
        "EyeBallX",
        "EyeBallY",
    ):
        rig.param("Param" + name)
    for side in "RL":
        rig.param(f"ParamEye{side}Open", (0.0, 0.11, 0.26, 0.56, 0.81, 1.0), 1.0)
        if "Brow" + side in names:
            rig.param("ParamBrow" + side + "Y")
    rig.param("ParamMouthOpenY", (0.0, 0.065, 0.17, 0.4, 0.72, 1.0))
    if "Outfit" in names:
        rig.param("ParamHemX")
        rig.param("ParamHemY")
    if any(name.startswith("Sleeve") for name in names):
        rig.param("ParamSleeveX")
    if "Fringe" in names and names.intersection({"LocksR", "LocksL"}):
        rig.param("ParamFringeX")

    def field(name, parent, inputs, fn, step):
        n, m = [min(106, max(6, math.ceil(i / (step * d)))) for i in [width, height]]
        return rig.warp(name, parent, ["Param" + k for k in inputs.split()], full, n, m, fn)

    def balance(p, ParamTrackShiftX, ParamTrackShiftY):
        # Feet are planted. A cropped bust keeps some lateral travel at the crop.
        t = (p[:, 1] - top) / body_h
        upper = 1.0 - smooth(-0.02, 1.025, t) * (1.0 if long else 0.48)
        p[:, 0] += (0.64 if long else 0.34) * d * upper * ParamTrackShiftX
        p[:, 1] -= (0.31 if long else 0.21) * d * upper * ParamTrackShiftY

    def body(p, ParamBodyAngleX, ParamBodyAngleY, ParamBodyAngleZ):
        yaw, lean = ParamBodyAngleX / 30, ParamBodyAngleZ / 30
        pitch = ParamBodyAngleY / 30
        x = (p[:, 0] - cx) / d
        t = (p[:, 1] - top) / body_h
        pivot = 1 - smooth(-0.058, 0.71 if long else 1.27, t)
        shoulders = np.exp(-np.square((t - (0.135 if long else 0.47)) / (0.17 if long else 0.55)))
        p[:, 0] += d * ((0.28 * yaw + 0.245 * lean) * pivot - 0.045 * shoulders * x * abs(yaw))
        p[:, 1] += d * (0.052 * lean + 0.018 * yaw) * shoulders * np.clip(x, -3, 3)
        # The nod passes through the collar; weight transfer dies out
        # toward the floor instead of lifting both feet as a single sprite.
        p[:, 1] -= d * pitch * (0.135 * pivot + 0.066 * shoulders)
        p[:, 0] += d * pitch * 0.019 * shoulders * np.clip(x, -2.8, 2.8)

    def spring(p, ParamWeightX):
        t = (p[:, 1] - top) / body_h
        rise = np.exp(-np.square((t - (0.42 if long else 0.8)) / (0.29 if long else 0.75)))
        move = (0.295 if long else 0.105) * rise * (1 - smooth(0.76, 0.98, t) if long else 1.0)
        p[:, 0] += d * move * ParamWeightX
        p[:, 1] += 0.068 * move * (p[:, 0] - cx) * ParamWeightX

    def fabric(p, ParamFabricX, ParamFabricY):
        # Local cloth lag. Falloff protects the collar and waist. Moving the
        # common parent carries any hands crossing the torso, without seams.
        x = (p[:, 0] - cx) / d
        y = (p[:, 1] - top) / d
        z = min(2.25, 0.68 * body_h / d)
        area = np.exp(-(((y - z) / 1.01) ** 2) - (x / 1.66) ** 4) * smooth(0.33, 1.1, y)
        p[:, 0] += d * 0.108 * area * ParamFabricX
        p[:, 1] += d * area * (0.133 * ParamFabricY + 0.027 * x * ParamFabricX)

    def roll(p, ParamAngleZ):
        # Neck/collar transition rather than rotating a rectangular head cutout.
        delta = p - face.chin
        k = 1 - smooth(-0.18, 2.72, delta[:, 1] / d)
        k *= 1 - smooth(2.05, 4.7, abs(delta[:, 0]) / d)
        a = np.deg2rad(0.43 * ParamAngleZ) * k
        co, si = np.cos(a), np.sin(a)
        p[:, 0] = face.chin[0] + delta[:, 0] * co - delta[:, 1] * si
        p[:, 1] = face.chin[1] + delta[:, 1] * co + delta[:, 0] * si

    def turn(p, ParamAngleX, ParamAngleY):
        x, y = face.project(p).T
        yaw, pitch = ParamAngleX / 30.0, ParamAngleY / 30.0
        neck = 1 - smooth(0.96, 1.95, y)
        volume = np.exp(-((x / 1.22) ** 2) - ((y - 0.20) / 1.29) ** 2)
        edge = np.exp(-((x / 1.94) ** 4) - ((y + 0.18) / 1.79) ** 4)
        x += neck * ((0.168 * volume + 0.072 * edge) * yaw - 0.036 * x * abs(yaw) * edge)
        y += neck * (-(0.126 * volume + 0.061 * edge) * pitch + 0.018 * y * abs(pitch) * edge)
        p[:] = face.lift(np.column_stack((x, y)))

    def jaw(p, ParamMouthOpenY):
        x, y = face.project(p).T
        chin = face.local[2, 1]
        w = smooth(face.local[25, 1], chin, y) * (1 - smooth(chin, chin + 0.57, y))
        y += 0.041 * ParamMouthOpenY * w * np.exp(-((x / 0.58) ** 2))
        p[:] = face.lift(np.column_stack((x, y)))

    root = field("Balance", None, "TrackShiftX TrackShiftY", balance, 1.0)
    chest = field("Shoulders", root, "BodyAngleX BodyAngleY BodyAngleZ", body, 0.62)
    weight = field("Hips", chest, "WeightX", spring, 0.75)
    cloth = field("Garment", weight, "FabricX FabricY", fabric, 0.32)
    tilt = field("Neck", cloth, "AngleZ", roll, 0.32)
    look = field("Turn", tilt, "AngleX AngleY", turn, 0.21)
    head = field("Jaw", look, "MouthOpenY", jaw, 0.155)

    def strip(piece, cols, rows, local, axes, fn, mask=""):
        page, x, y, w, h = piece.atlas
        uv = grid((x, y, x + w, y + h), cols, rows) / 2048
        p = grid(local or piece.box, cols, rows)
        rig.mesh(piece.name, head, axes, p, uv, triangles(cols, rows), page, piece.part, fn, mask=mask)

    def attach(piece):
        name = piece.name
        side = name[-1]
        if name.startswith(("Eye", "Lash", "Aperture", "Iris")):
            points = face.local[11:17] if side == "R" else face.local[17:23]
            center = points.mean(0)
            ex = np.ptp(points[:, 0])
            ey = np.ptp(points[:, 1])
            blink_id = "ParamEye" + side + "Open"

            def blink(p, ParamMouthForm, **kw):
                op = kw[blink_id]
                lx, ly = (face.project(p) - center).T
                u = np.clip(lx / (ex * 0.55), -1, 1)
                smiling = max(0.0, ParamMouthForm)
                floor = ey * (0.115 + 0.101 * (1 - u * u) - 0.105 * smiling)
                squeeze = 0.095 + 0.905 * op
                ly = floor + (ly - floor) * squeeze
                ly -= 0.041 * ey * smiling * op * smooth(-0.14, 0.37, ly / ey)
                p[:] = face.lift(np.column_stack((lx, ly)) + center)
                return smooth(0.063, 0.261, op)

            def iris(p, ParamEyeBallX, ParamEyeBallY, **kw):
                op = kw[blink_id]
                p[:] += face.u * (d * ex * 0.118 * ParamEyeBallX)
                p[:] += face.v * (d * ey * (0.086 * (1 - op) - 0.095 * ParamEyeBallY))
                return smooth(0.075, 0.256, op)

            def shut(p, ParamMouthForm, **kw):
                op = kw[blink_id]
                u, v = p.T.copy()
                smile = max(0.0, ParamMouthForm)
                lx = u * ex * 0.627
                ly = ey * (
                    0.12
                    + 0.086 * (1 - u * u)
                    + v * 0.37
                    - 0.33 * op
                    - 0.126 * smile
                    - 0.18 * smile * (1 - u * u)
                )
                p[:] = face.lift(np.column_stack((lx, ly)) + center)
                return 1 - smooth(0.097, 0.31, op)

            axes = [blink_id, "ParamMouthForm"]
            if name.startswith("Iris"):
                strip(
                    piece, 9, 7, None, [blink_id, "ParamEyeBallX", "ParamEyeBallY"], iris, "Aperture" + side
                )
            elif name.startswith(("Eye", "Aperture")):
                strip(piece, 24, 16, None, axes, blink)
            else:
                strip(piece, 24, 3, (-1.0, -1.0, 1.0, 1.0), axes, shut)
        elif name.startswith("Brow"):
            depth = cv2.distanceTransform((piece.art[:, :, 3] > 212).astype("uint8"), cv2.DIST_L2, 5)

            def brow(p, value_id=side, **kw):
                key = kw["ParamBrow" + value_id + "Y"]
                sign = 1 if value_id == "L" else -1
                x = face.project(p)[:, 0] * sign
                pixels = (p - np.array(piece.box[:2]) - 0.5).astype("float32")[:, None, :]
                safe = cv2.remap(depth, pixels, None, cv2.INTER_LINEAR).ravel()
                lift = np.minimum(0.46 * safe, d * (0.072 - 0.031 * (x - 0.44)))
                p[:] -= face.v * (np.maximum(0.0, lift) * key)[:, None]

            strip(piece, 22, 13, None, ["ParamBrow" + side + "Y"], brow)
        elif name.startswith("Lip"):
            a, mid, b, _ = face.local[24:28]
            center = np.array([0.5 * (a[0] + b[0]), mid[1]])
            span = (b[0] - a[0]) * 0.5
            tinted = "LipTint" in names

            def mouth(p, ParamMouthOpenY, ParamMouthForm):
                op, mood = ParamMouthOpenY, ParamMouthForm
                inside = name in ("LipInside", "LipTeeth")
                # Wider resting lips round inward during speech rather
                # than becoming a permanently stretched horizontal grin.
                broad = smooth(0.17, 0.338, span)
                rounding = smooth(0.038, 0.57, op) * broad * (0.242 - 0.128 * mood)
                half = (span + (0.028 if tinted else 0.048) * op) * (
                    1.0 + (0.156 if tinted else 0.225) * mood
                )
                half *= 1.0 - rounding
                full = 0.114 + 0.03 * smooth(0.122, 0.263, span)
                tall = 0.007 + full * op * (1 - 0.075 * mood)
                curve = np.clip(0.5 * (a[1] + b[1]) - mid[1], -0.051, 0.035)
                delta = -0.69 * op * curve - 0.046 * mood - 0.026 * op
                if inside:
                    u, v = p.T.copy()
                    x = u * half
                    y = v * tall + u * u * (curve + delta) + 0.082 * op + 0.5 * (b[1] - a[1]) * u
                else:
                    x, y = (face.project(p) - center).T
                    u = x / span
                    if tinted:
                        factor = np.maximum(0.006, 0.937 - np.minimum(1.0, abs(u)) ** 2.3) ** (1 / 2.8)
                        extent = (full - 0.004) * op * (1 - 0.075 * mood) * factor
                        y += delta * np.minimum(u * u, 1.15) + 0.082 * op
                        y += extent if name == "LipTint" else -extent
                        x *= half / span
                    else:
                        y += -0.046 * mood * np.minimum(1.64, u * u) - 0.026 * op
                        x *= 1.0 + 0.225 * mood + 0.045 * op
                p[:] = face.lift(np.column_stack((x, y)) + center)
                if name == "LipTeeth":
                    return smooth(0.19, 0.68, op) * (0.67 + 0.275 * mood)
                if tinted and not inside:
                    return 1.0
                return smooth(0, 0.082, op) if inside else 1.0 - smooth(0.0, 0.16, op)

            strip(
                piece,
                24,
                8,
                (-1.0, -1.0, 1.0, 1.0) if name in ("LipInside", "LipTeeth") else None,
                ["ParamMouthOpenY", "ParamMouthForm"],
                mouth,
            )
        else:

            def loose(p, **kw):
                x, y = face.project(p).T
                ox = (p[:, 0] - cx) / d
                t = (p[:, 1] - top) / body_h
                if name.startswith("Locks"):
                    swing = smooth(-0.16, 2.22, y)
                    travel = 0.083 * swing + 0.083 * smooth(1.0, 5.0, y)
                    p[:, 0] += kw["ParamHairWave"] * travel * d
                    p[:, 1] -= kw["ParamHairWave"] * np.clip(x, -2.5, 2.5) * 0.016 * d * swing
                    p[:, 1] += kw["ParamHairFloat"] * d * (0.072 * swing + 0.021 * smooth(1.0, 4.0, y))
                elif name == "Fringe":
                    k = kw.get("ParamFringeX", kw.get("ParamHairWave", 0.0))
                    weight = smooth(-1.19, -0.05, y) * (1 - smooth(0.46, 1.11, abs(x)))
                    p[:, 0] += 0.049 * d * weight * k
                    p[:, 1] += d * weight * (0.015 * x * k + 0.027 * kw["ParamHairFloat"])
                elif name == "Outfit":
                    f = smooth(0.35, 0.79, t) * kw["ParamHemX"]
                    p[:, 0] += 0.132 * d * f
                    p[:, 1] -= 0.009 * d * f * np.clip(ox, -5, 5)
                    p[:, 1] += 0.074 * d * kw["ParamHemY"] * smooth(0.37, 0.75, t)
                elif name.startswith("Sleeve"):
                    h = (p[:, 1] - top) / d
                    k = smooth(0.73, 4.1, h) * kw["ParamSleeveX"]
                    p[:, 0] += 0.069 * d * k
                    p[:, 1] -= 0.012 * d * k * ox

            axes = []
            if name.startswith("Locks"):
                axes = ["ParamHairWave", "ParamHairFloat"]
            elif name == "Fringe":
                axes = [
                    "ParamFringeX" if "ParamFringeX" in rig.params else "ParamHairWave",
                    "ParamHairFloat",
                ]
            elif name == "Outfit":
                axes = ["ParamHemX", "ParamHemY"]
            elif name.startswith("Sleeve"):
                axes = ["ParamSleeveX"]
            page, tx, ty, w, h = piece.atlas
            left, t, r, b = piece.box
            # Use comparable lattice density on shared outlines. Cull only
            # triangles with a fully transparent sampling footprint.
            step = max(5, round(0.133 * d))
            cols, rows = math.ceil(w / step), math.ceil(h / step)
            p = grid((left, t, r, b), cols, rows)
            uv = (p - [left, t] + [tx, ty]) / 2048
            tri = triangles(cols, rows)
            local = p[tri] - [left, t]
            x0, y0 = np.maximum(np.floor(local.min(1)).astype(int) - 1, 0).T
            x1, y1 = np.minimum(np.ceil(local.max(1)).astype(int) + 1, [w, h]).T
            total = cv2.integral((piece.art[:, :, 3] > 0).astype(np.uint8))
            kept = total[y1, x1] + total[y0, x0] > total[y1, x0] + total[y0, x1]
            indices, active = np.unique(tri[kept], return_inverse=True)
            rig.mesh(
                name, head, axes, p[indices], uv[indices], active.reshape(-1, 3), page, piece.part, loose
            )

    for piece in pieces:
        attach(piece)
    return rig
