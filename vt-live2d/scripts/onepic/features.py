"""Extract a tilted face in interpupillary units. Reconstruct only hidden pixels.

The original illustration remains the rest expression. Additional surfaces are
procedural brush profiles, not stamps from a different character.
"""

from __future__ import annotations

import cv2
import numpy as np

from .layers import Piece, components, morph, nearest, patch, smooth
from .moc import require


def lash(ink, side):
    # Taper both tips and repeat the small outer flick of a pen stroke.
    y, x = np.mgrid[-1:1:64j, -1:1:256j]
    t = x if side == "R" else -x
    u = (t + 0.04) / 0.94
    line = -0.33 + 0.76 * (1 - u * u)
    width = 0.015 + 0.185 * np.maximum(0, 1 - u * u) ** 0.68 * (1 - 0.59 * u)
    a = smooth(-0.097, 0.063, width - abs(y - line)) * smooth(0.99, 0.82, abs(u))
    for pos, length in ((-0.68, 0.254), (-0.55, 0.215), (-0.423, 0.144)):
        v = (pos - t) / length
        flick = -0.33 + 0.76 * (1 - ((pos + 0.04) / 0.94) ** 2) - v * (0.45 + 0.25 * abs(pos))
        a = np.maximum(
            a, smooth(-0.065, 0.055, 0.115 * (1 - v) - abs(y - flick)) * smooth(1.0, 0.72, v) * (v > 0)
        )
    a = a * 0.9 + 0.09 * cv2.GaussianBlur(a, (0, 0), 4.0)
    tex = np.zeros((*x.shape, 4), np.uint8)
    tex[:, :, :3] = np.clip(ink * 0.9 + np.array([23, 14, 16]), 0, 255)
    tex[:, :, 3] = np.rint(255 * a)
    return Piece("Lash" + side, tex, (), "Eyes")


def cavity(lips, skin):
    y, x = np.mgrid[-1:1:160j, -1:1:240j]
    # Round the corners. The physical contour comes from the lip keyforms
    # rather than from scaling a circular sprite.
    t = (y + 1) * 0.5 - 0.029 * x * x
    curve = np.abs(x) ** 2.3 + np.abs(y) ** 2.8
    outline = smooth(1.0, 0.876, curve)
    red = np.clip(0.42 * np.asarray(lips) + np.array([57, -5, 1]), [75, 23, 32], [137, 51, 69])
    rgb = red + (y + 1)[:, :, None] * [13, 6, 5]
    tongue = smooth(0.49, 0.58, t - 0.20 * x * x)
    tongue_color = np.array([221, 100, 112]) + np.exp(-18 * (t - 0.71) ** 2)[:, :, None] * [17, 30, 23]
    rgb += (tongue_color - rgb) * tongue[:, :, None]
    teeth = smooth(0.278, 0.202, t + 0.07 * x * x) * smooth(0.855, 0.53, abs(x)) * smooth(0.014, 0.106, t)
    rgb += (red * 0.79 - rgb) * smooth(0.61, 0.87, curve)[:, :, None]
    rgb *= (1 - 0.13 * x * x - 0.055 * np.cos(3.4 * t))[:, :, None]
    intensity = 0.124 + 0.127 * smooth(174, 240, np.mean(skin))
    rgb += (skin - rgb) * intensity * smooth(0.92, 0.48, curve)[:, :, None]
    rgba = np.dstack((np.clip(rgb, 0, 255), outline * 255)).astype("uint8")
    ivory = np.zeros_like(rgba)
    ivory[:, :, :3] = np.clip(
        np.array([254, 244, 239]) - (abs(x) ** 1.75)[:, :, None] * [18, 31, 36], 0, 255
    )
    ivory[:, :, 3] = np.rint(255 * teeth * outline)
    return Piece("LipInside", rgba, (), "Mouth"), Piece("LipTeeth", ivory, (), "Mouth")


def aperture(original, side, landmarks, x, y, d, origin):
    """Pair the original iris with a contracting, texture-aligned clipping ID.

    Extrapolate eye white to the sides; replicate pigment at the upper edge.
    Thus the pupil translates behind a closing lid rather than being flattened
    by it. The neutral overlap is pixel-identical inside the opening.
    """
    center = landmarks.mean(0)
    ex, ey = np.ptp(landmarks, axis=0)
    u = (x - center[0]) / ex
    v = (y - center[1]) / ey
    tilt = np.clip((landmarks[2, 1] - landmarks[0, 1]) / ey, -0.16, 0.16)
    t = np.clip((u - (landmarks[2, 0] + landmarks[0, 0] - 2 * center[0]) / (2 * ex)) / 0.489, -1.1, 1.1)
    upper = -0.488 + tilt * u + 0.374 * t * t
    lower = 0.44 + 0.32 * tilt * u - 0.298 * t * t
    outline = np.minimum(np.minimum(v - upper, lower - v), 0.975 - abs(t))
    scale = max(3, d * min(ex, ey))
    cov = np.rint(smooth(-0.55, 0.64, outline * scale) * 255).astype("uint8")
    screen = patch("Aperture" + side, original, cov, "Eyes", origin)
    # Extra material hidden behind the mask is deliberately opaque.
    buffer = ((abs(u) < 0.77) & (abs(v) < 1.18)).astype("uint8") * 255
    under = original.copy()
    under[:, :, 3] = 255
    inside = outline > -0.55 / scale
    _, iy, ix = nearest(inside)
    under[~inside, :3] = original[iy[~inside], ix[~inside], :3]
    white = np.array([254.0, 247.0, 246.0]) - (smooth(0.02, -0.53, v) * 62)[:, :, None] * [1.0, 1.12, 0.95]
    blend = smooth(0.03, 0.166, -outline) * (1 - smooth(0.42, 0.21, abs(u)) * smooth(0.15, -0.22, v))
    under[:, :, :3] = np.clip(under[:, :, :3] + (white - under[:, :, :3]) * blend[:, :, None], 0, 255)
    iris = patch("Iris" + side, under, buffer, "Eyes", origin)
    iris.hidden = int(np.count_nonzero((buffer > 0) & ~inside))
    return [screen, iris]


def isolate(rgba, face, logits, ids, names):
    h, w = rgba.shape[:2]
    d = face.span
    regions = {name: i for i, (name, _, _) in enumerate(names, 1)}
    x0, y0 = np.maximum(np.floor(face.center - d * 1.69).astype(int), 0).tolist()
    x1, y1 = np.minimum(np.ceil(face.center + d * 1.69).astype(int), [w, h]).tolist()
    region = np.s_[y0:y1, x0:x1]
    clean = rgba.copy()
    original, out = rgba[region], clean[region]
    rgb = original[:, :, :3].copy()
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype("float32")
    raw = face.local
    yy, xx = np.mgrid[y0:y1, x0:x1]
    x, y = face.project(np.stack([xx + 0.5, yy + 0.5], axis=-1)).transpose(2, 0, 1)
    eyes = cv2.resize(logits[3], (w, h))[region]
    skin = ids[region] == regions["Complexion"]
    painted = original[:, :, 3] > 240
    parts = []
    stats = {}
    taken = np.zeros_like(skin)

    def lift(name, group, alpha, base):
        # Inverse source-over at partially selected pixels. At rest the
        # recomposite has almost exactly the original RGB, even on blush.
        alpha = np.where(painted & ~taken, alpha, 0.0)
        alpha[alpha < 0.02] = 0.0
        ink = alpha > 0
        require(np.count_nonzero(ink) >= 4, "Missing facial detail: " + name)
        old = rgb[ink].astype(np.float32)
        bg = base[ink].astype(np.float32)
        v = alpha[ink, None]
        target = np.clip(old + (old - bg) * (1 - v) / v, 0, 255)
        bg = np.where(v >= 0.994, bg, (old - v * target) / np.maximum(1 - v, 0.006))
        out[ink, :3] = np.rint(np.clip(bg, 0, 255))
        front = original.copy()
        front[ink, :3] = np.rint(target)
        front[~ink] = 0
        parts.append(patch(name, front, np.rint(255 * alpha).astype("uint8"), group, (x0, y0)))
        taken[ink] = True
        stats[name] = int(np.count_nonzero(ink))

    # Skin-only normalized convolution is stable where a lash touches a
    # strand. A normal edge inpaint there would smear the hair over the eye.
    safe = skin & (eyes < -1.6) & painted & (y > -0.46) & (y < 0.85)
    safe &= ~((abs(x) < 0.36) & (y > 0.19))
    safe &= ~((abs(x) > 0.19) & (y > -0.215) & (y < 0.158))
    require(safe.sum() > 0.05 * d * d, "No visible skin for underpainting.")
    mid = np.median(rgb[safe], 0)
    safe &= np.linalg.norm(rgb.astype(float) - mid, axis=2) < 63
    require(safe.sum() > 0.04 * d * d, "Insufficient nearby skin samples.")

    def blur(a):
        return cv2.GaussianBlur(a, (0, 0), max(2.0, 0.166 * d), borderType=cv2.BORDER_CONSTANT)

    weights = blur(safe.astype("float32"))
    fill = (blur(safe[:, :, None] * rgb.astype("float32")) + 0.043 * mid) / (weights[:, :, None] + 0.043)

    for side, i in (("R", 11), ("L", 17)):
        landmarks = raw[i : i + 6]
        left, top = landmarks.min(0)
        r, bottom = landmarks.max(0)
        high = top - 0.112
        brow = raw[5:8] if side == "R" else raw[8:11]
        coeff = np.polyfit(brow[:, 0], brow[:, 1], 2)
        arc = np.polyval(coeff, np.clip(x, brow[0, 0], brow[-1, 0]))
        cx, cy = landmarks.mean(0)
        wx, wy = r - left, bottom - top
        nx = (x - cx) / wx
        lash_space = smooth(0.193, 0.246, wy)
        top_edge = (
            cy
            - wy * (0.96 + 0.14 * lash_space)
            + wy * (0.32 - 0.21 * lash_space) * np.minimum(1, (nx / 0.57) ** 2)
        )
        lim = np.maximum(np.maximum(high, top_edge), arc + 0.077 - 0.033 * lash_space)
        lower_edge = cy + wy * (
            0.60 + 0.075 * lash_space - (0.37 - 0.10 * lash_space) * np.minimum(1, (nx / 0.6) ** 2)
        )
        zone = (abs(nx) < 0.707) & (y > lim) & (y < lower_edge)
        hull = np.zeros_like(skin, np.uint8)
        vertices = np.rint(face.points[i : i + 6] - [x0, y0]).astype(np.int32)
        cv2.fillConvexPoly(hull, cv2.convexHull(vertices), 1)
        core = morph(hull.astype(bool), d * 0.031)
        recognized = components((eyes > -1.22) & zone, max(4, d * d * 0.008))
        dark = (gray < np.mean(mid) - 54) & zone & (y < bottom + 0.018)
        seed = core | recognized
        seed |= (
            dark
            & (skin | (eyes > -2.7) | (lash_space > 0.67))
            & morph(seed, d * (0.036 + 0.017 * lash_space))
        )
        require(
            np.all(painted[hull > 0]) and gray[core].std() > 11.0,
            "Both eyes must be visible, open and sharp.",
        )
        eye_mask = morph(seed, max(1, d * 0.013)) & zone
        feather = cv2.GaussianBlur(eye_mask.astype("float32"), (0, 0), max(0.72, 0.014 * d))
        a = np.maximum(smooth(0.09, 0.95, feather), (seed & zone).astype(float))
        # Continue the colours of bordering strands and blush a few
        # pixels into the reveal, not a hard ellipse of flat pink skin.
        mask = (a > 0.028).astype("uint8")
        rim = cv2.inpaint(rgb, mask, max(2.0, d * 0.021), cv2.INPAINT_NS).astype("float32")
        for _ in range(5):
            step = cv2.GaussianBlur(rim, (0, 0), max(0.72, d * 0.019))
            rim[mask > 0] = step[mask > 0]
        dist = cv2.distanceTransform(mask, cv2.DIST_L2, 5) / d
        mix = smooth(0.000, 0.091, dist)[:, :, None]
        base = rim * (1 - mix) + fill * mix
        lift("Eye" + side, "Eyes", a, base)
        parts.extend(aperture(original, side, landmarks, x, y, d, (x0, y0)))
        area = seed & (y < top * 0.39)
        values = rgb[area if area.any() else seed]
        line = np.percentile(values, 9, axis=0)
        parts.append(lash(line, side))

        # Select a narrow ridge rather than cutting a rectangle through
        # the fringe. Only visible brow pixels travel with the controller.
        err = abs(y - arc)
        zone = (
            (err < 0.071)
            & (x > brow[0, 0] - 0.065)
            & (x < brow[-1, 0] + 0.065)
            & (y < lim + 0.024)
            & ~taken
        )
        radius = max(2, round(0.039 * d))
        k = np.zeros((radius * 2 + 1, radius * 2 + 1), np.uint8)
        a, b = np.rint(face.v * radius).astype(int)
        cv2.line(k, (radius - a, radius - b), (radius + a, radius + b), 1)
        ridge = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, k) - gray
        branch = np.zeros_like(k)
        a, b = np.rint(face.u * radius).astype(int)
        cv2.line(branch, (radius - a, radius - b), (radius + a, radius + b), 1)
        strand = cv2.dilate(gray, branch) - gray
        match = zone & ((eyes > -0.36) | ((ridge > 8 + 0.66 * strand) & (err < 0.043) & skin))
        match = components(match, max(3, 0.0008 * d * d))
        if np.count_nonzero(match) >= max(5, 0.0012 * d * d):
            smoke = morph(match, max(1.0, 0.008 * d)) & zone
            base = cv2.inpaint(rgb, smoke.astype("uint8"), max(2, 0.045 * d), cv2.INPAINT_NS)
            # A continuous collar around the ink keeps crossing strands
            # connected when the centre travels and the edge is pinned.
            band = smooth(0.174, 0.120, err)
            band *= smooth(brow[0, 0] - 0.13, brow[0, 0], x) * smooth(brow[2, 0] + 0.13, brow[2, 0], x)
            alpha = np.maximum(match * 0.98, band * skin.astype(float))
            lift("Brow" + side, "Brows", alpha, base)

    left, level, r, lower = raw[24:28]
    mouth = (x > left[0] - 0.082) & (x < r[0] + 0.082)
    mouth &= (y > min(left[1], r[1], level[1]) - 0.062) & (
        y < max(lower[1], level[1], r[1], left[1]) + 0.078
    )
    mouth &= skin & painted
    require(mouth.sum() > 0.017 * d * d and np.ptp(gray[mouth]) > 13, "Resting mouth not visible.")
    # On painted lipstick, the lower lip and its highlight must not
    # vanish into the speaking cavity (or stay behind as a second mouth).
    column = (x > left[0] - 0.085) & (x < r[0] + 0.085)
    broader = (
        column
        & (y > min(left[1], r[1], level[1]) - 0.09)
        & (y < max(level[1] + 0.205, lower[1] + 0.10))
        & skin
        & painted
    )
    neighbors = morph(broader, 0.055 * d) & ~broader & painted & skin
    signal = rgb[:, :, 0] - 0.62 * rgb[:, :, 1] - 0.38 * rgb[:, :, 2]
    tint = False
    if neighbors.any():
        color = signal - np.median(signal[neighbors])
        lower_color = (color > 15) & broader & (y > level[1] + 0.028)
        tint = lower_color.sum() > d * d * 0.006
        if tint:
            mouth = broader
    selection = morph(mouth, 1)
    base = cv2.inpaint(rgb, selection.astype("uint8"), max(2, d * 0.049), cv2.INPAINT_NS)
    change = np.linalg.norm(base.astype(float) - rgb, axis=2)
    lips = np.percentile(rgb[mouth], 3, axis=0)
    alpha = smooth(2.0, 18.0, change) * mouth
    if tint:
        boundary = np.polyval(np.polyfit([left[0], level[0], r[0]], [left[1], level[1], r[1]], 2), x)
        above = y <= boundary
        lift("LipRest", "Mouth", alpha * above, base)
        lift("LipTint", "Mouth", alpha * ~above, base)
    else:
        lift("LipRest", "Mouth", alpha, base)
    parts.extend(cavity(lips, mid))
    return clean, parts, stats
