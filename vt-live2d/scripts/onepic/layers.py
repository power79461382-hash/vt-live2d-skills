"""Partition a portrait, restore hidden overlap bands and pack texture pages."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .moc import require


def smooth(lo, hi, values):
    t = np.clip((values - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def morph(mask, r, op=cv2.MORPH_DILATE):
    r = int(round(r))
    if r < 1:
        return mask
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    return cv2.morphologyEx(mask.astype("uint8"), op, kernel).astype(bool)


def components(mask, threshold):
    count, ids, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"))
    use = stats[:, cv2.CC_STAT_AREA] >= threshold
    use[0] = False
    return use[ids]


def rectangle(mask, pad=0):
    x, y, w, h = cv2.boundingRect(mask.astype("uint8"))
    return (
        max(x - pad, 0),
        max(y - pad, 0),
        min(x + w + pad, mask.shape[1]),
        min(y + h + pad, mask.shape[0]),
    )


@dataclass
class Piece:
    name: str
    art: np.ndarray
    box: tuple
    part: str
    hidden: int = 0
    atlas: tuple = ()

    def details(self):
        return {
            "name": self.name,
            "group": self.part,
            "bounds": list(self.box),
            "atlas": list(self.atlas),
            "underpaint_px": self.hidden,
            "ink_px": int(np.count_nonzero(self.art[:, :, 3] > 24)),
        }


def patch(name, rgba, mask, part, origin=(0, 0)):
    x, y, r, b = rectangle(mask, 1)
    cut = rgba[y:b, x:r].copy()
    cut[:, :, 3] = np.minimum(cut[:, :, 3], mask[y:b, x:r])
    box = (x + origin[0], y + origin[1], r + origin[0], b + origin[1])
    return Piece(name, cut, box, part)


def nearest(mask):
    dist, labels = cv2.distanceTransformWithLabels(
        (~mask).astype("uint8"), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
    )
    ys, xs = np.nonzero(mask)
    return dist, ys[labels - 1], xs[labels - 1]


def extend(rgba, ids, index, distance, name, part, interior=None):
    """Reconstruct a strip UNDER the next layer, never outside the silhouette.

    Use reflected material samples rather than scaling foreground seams.
    Confidence falls towards the unobserved region, where we blend a
    smoothed continuation. The original visible pixels are never replaced.
    """
    own = (ids == index) & (rgba[:, :, 3] > 0)
    x, y, r, b = rectangle(own, distance + 3)
    region = np.s_[y:b, x:r]
    base = own[region]
    image = rgba[region]
    out = image.copy()
    out[~base] = 0
    hidden = 0
    if distance:
        donor = base & (image[:, :, 3] > 192)
        if donor.sum() > 6:
            d, py, px = nearest(donor)
            opaque = image[:, :, 3] == 255
            if interior is not None:
                opaque |= interior[region]
            cover = (d <= distance) & (ids[region] > index) & opaque
            yy, xx = np.nonzero(cover)
            hidden = int(len(xx))
            if hidden:
                iy, ix = py[cover], px[cover]
                my = np.clip(iy * 2 - yy, 0, len(out) - 1)
                mx = np.clip(ix * 2 - xx, 0, out.shape[1] - 1)
                inside = donor[my, mx]
                iy = np.where(inside, my, iy)
                ix = np.where(inside, mx, ix)
                out[cover, :3] = image[iy, ix, :3]
                # Keep slight translucency in soft, nearly opaque interior
                # edges. Never extend underneath external wisps.
                alpha = image[cover, 3].astype(float)
                out[cover, 3] = np.clip(255.0 * 14.0 / np.maximum(1.0, 255 - alpha), 155.0, 255.0)
                soft = cv2.GaussianBlur(out[:, :, :3], (5, 5), 1.1)
                out[cover, :3] = cv2.addWeighted(out[cover, :3], 0.58, soft[cover], 0.42, 0)
    left, t, u, v = rectangle(out[:, :, 3], 1)
    return Piece(name, out[t:v, left:u].copy(), (x + left, y + t, x + u, y + v), part, hidden)


def labels(rgba, face, logits):
    """Order material categories, correct uncertain labels using head and leg anchors."""
    h, w = rgba.shape[:2]
    fg = rgba[:, :, 3] > 0
    scale = face.span
    cx, cy = face.center
    chin = face.chin
    yy, xx = np.ogrid[:h, :w]
    fx = ((xx - cx) * face.u[0] + (yy - cy) * face.u[1]) / scale
    fy = ((xx - cx) * face.v[0] + (yy - cy) * face.v[1]) / scale
    body_h = h - chin[1]
    stance = min(1.0, body_h / (13.5 * scale))
    require(body_h > scale * 0.88 and face.center[1] < h * 0.62, "Need at least the neck and shoulders.")
    seg = cv2.resize(logits.argmax(0).astype("uint8"), (w, h), interpolation=cv2.INTER_NEAREST)
    strength = cv2.resize(logits.max(0), (w, h))
    useful = (strength > -1.0) & fg
    require(
        (useful & (seg == 0)).sum() > scale**2 * 0.12
        and (useful & np.isin(seg, [2, 3, 7, 8])).sum() > scale**2 * 0.33
        and np.mean(useful[fg]) > 0.43,
        "Weak anime part recognition: use a single clear illustration.",
    )
    # Interpolating scores around the uncertain boundary avoids stair-step edges.
    best = np.full((h, w), -999, np.float32)
    for i, s in enumerate(logits):
        if s.max() < -2:
            continue
        up = cv2.resize(s, (w, h), interpolation=cv2.INTER_LINEAR)
        wins = up > best
        seg[wins] = i
        best[wins] = up[wins]

    long_body = stance > 0.66
    low = chin[1] + body_h * (0.34 if long_body else 0.78)
    legs = np.isin(seg, [14, 15]) & (yy > low) & long_body & (best > -1)
    dress = ((seg == 13) & (yy > chin[1] + body_h * 0.18) | (yy > low)) & long_body
    arms = (seg == 12) & (best > -0.5) & (yy > chin[1] - scale * 0.3) & (yy < chin[1] + 0.7 * body_h)
    cranial = (fy < face.local[2, 1] + 0.035) & (abs(fx) < 1.14)
    head = (np.isin(seg, [2, 3, 4, 5, 6, 7, 8]) & cranial) | ((abs(fx) < 1.1) & (fy < 0.25))
    # Preserve lower cheek even if a nose or chin was classified as background.
    hull = cv2.convexHull(np.int32(face.points[[0, 1, 2, 3, 4, 10, 5]]))
    keep = cv2.fillConvexPoly(np.zeros_like(seg), hull, 1).astype(bool)
    head |= keep
    hair = (seg == 0) & (best > -2) & (yy < chin[1] + body_h * 0.77)
    hair |= (fy < -0.42) & (abs(fx) < 1.68)
    hair &= ~((abs(fx) < 0.55) & (fy > 0.13) & (fy < face.local[2, 1] + 0.04))
    hair &= ~((seg == 3) & (abs(fx) < 0.85))
    bow = np.isin(seg, [1, 6]) & (fy < 1.45) & (best > -0.6)
    # Relative head-space split: the crown follows rotation; distal hair
    # receives an additional free tip. Do not assume level eyes.
    cap = (fy < -0.28 + 0.46 * np.exp(-np.square(fx / 0.76))) | ((abs(fx) < 0.94) & (fy < 0.58))
    cap |= (fy < -0.48) & ((abs(fx) < 1.3) | (seg == 0))
    hair = components(hair & fg, max(7, scale**2 * 0.018))
    bow = components(bow & fg, max(10, scale**2 * 0.027))
    arms = components(arms & fg, max(26, scale**2 * 0.28))
    legs = components(legs & fg, max(40, scale**2 * 0.42))
    torso = fg & ~dress & ~head & ~hair & ~arms & (yy > chin[1])
    xs = np.nonzero(torso & (yy < chin[1] + body_h * 0.30))[1]
    center = float(np.median(xs)) if len(xs) else float(cx)
    center = float(np.clip(center, cx - 0.86 * scale, cx + 0.86 * scale))
    names = []
    ids = np.zeros_like(seg)

    # The lower material must cover the SUM of the opposing excursions
    # (hair and hem may move diagonally apart), plus sampling support.
    def take(name, part, mask, margin):
        m = mask & fg
        if m.sum() > 6:
            names.append((name, part, int(round(margin * scale))))
            ids[m] = len(names)

    take("Torso", "Body", fg, 0.42)
    take("Outfit", "Hem", dress & ~legs, 0.416)
    take("FeetR", "Legs", legs & (xx < center), 0.248)
    take("FeetL", "Legs", legs & (xx >= center), 0.248)
    take("SleeveR", "Arms", arms & (xx < center), 0.316)
    take("SleeveL", "Arms", arms & (xx >= center), 0.316)
    take("Complexion", "Head", head, 0.25)
    take("LocksR", "Hair", hair & ~cap & (fx < 0), 0.18)
    take("LocksL", "Hair", hair & ~cap & (fx >= 0), 0.18)
    take("Fringe", "Hair", hair & cap, 0.11)
    take("Ornament", "Hair", bow, 0)
    # Tiny misclassified islands borrow the nearest continuous region.
    reliable = np.zeros_like(fg)
    for k, (name, _, _) in enumerate(names, 1):
        threshold = max(5, scale**2 * (0.009 if name.startswith("Locks") else 0.015))
        reliable |= components(ids == k, threshold)
    unknown = fg & ~reliable
    if unknown.any() and reliable.any():
        _, py, px = nearest(reliable)
        ids[unknown] = ids[py[unknown], px[unknown]]
    counts = {name: int((ids == i).sum()) for i, (name, _, _) in enumerate(names, 1)}
    require(
        counts.get("Complexion", 0) > scale**2 * 0.45 and counts.get("Torso", 0) > scale**2 * 0.45,
        "Incomplete face or torso split.",
    )
    profile = {"center": center, "long_body": bool(long_body), "waist": float(low), "counts": counts}
    return ids, names, profile


def pack(pieces, side=2048, gutter=5):
    """Deterministic free-rectangle packing. The baked UV origin is upper left."""
    pages, spaces = [], []
    for p in sorted(pieces, key=lambda k: (-k.art.shape[0] * k.art.shape[1], k.name)):
        h, w = p.art.shape[:2]
        tw, th = w + 2 * gutter, h + 2 * gutter
        require(max(tw, th) <= side, "Layer is too large: " + p.name)
        options = [
            (min(sw - tw, sh - th), sw * sh, i, x, y) for i, x, y, sw, sh in spaces if sw >= tw and sh >= th
        ]
        if not options:
            i = len(pages)
            pages.append(np.zeros((side, side, 4), np.uint8))
            spaces.append((i, 0, 0, side, side))
            x, y = 0, 0
        else:
            _, _, i, x, y = min(options)
        require(i < 8, "More than eight atlases.")
        revised = set()
        for page, a, b, dw, dh in spaces:
            if page != i or x + tw <= a or y + th <= b or x >= a + dw or y >= b + dh:
                revised.add((page, a, b, dw, dh))
                continue
            if b < y:
                revised.add((i, a, b, dw, y - b))
            if b + dh > y + th:
                revised.add((i, a, y + th, dw, b + dh - y - th))
            if a < x:
                revised.add((i, a, b, x - a, dh))
            if a + dw > x + tw:
                revised.add((i, x + tw, b, a + dw - x - tw, dh))
        spaces = [
            s
            for s in sorted(revised)
            if not any(
                s != o
                and s[0] == o[0]
                and s[1] >= o[1]
                and s[2] >= o[2]
                and s[1] + s[3] <= o[1] + o[3]
                and s[2] + s[4] <= o[2] + o[4]
                for o in revised
            )
        ]
        p.atlas = (i, x + gutter, y + gutter, w, h)
        tile = cv2.copyMakeBorder(p.art, gutter, gutter, gutter, gutter, cv2.BORDER_REPLICATE)
        # Bleed straight RGB into transparent texels for linear texture sampling.
        valid = tile[:, :, 3] > 8
        if valid.any() and not valid.all():
            dist, py, px = nearest(valid)
            region = (dist <= gutter) & (tile[:, :, 3] == 0)
            tile[region, :3] = tile[py[region], px[region], :3]
        pages[i][y : y + th, x : x + tw] = tile
    return pages
