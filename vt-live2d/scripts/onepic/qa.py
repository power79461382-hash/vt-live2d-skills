"""Fail closed on invalid exports. These probes are NOT a human face capture."""

from __future__ import annotations

import json

import cv2
import numpy as np
from PIL import Image

from .core import Core
from .moc import area2, require
from .render import Preview, face_box


def directions(model, sign):
    controls = dict(
        AngleX=24,
        AngleY=10,
        AngleZ=19,
        BodyAngleX=18,
        BodyAngleY=9,
        BodyAngleZ=17,
        TrackShiftX=0.67,
        TrackShiftY=0.41,
        WeightX=0.61,
        FabricX=-0.62,
        FabricY=0.39,
        HairWave=-0.76,
        HairFloat=0.38,
        FringeX=-0.3,
        HemX=-0.47,
        HemY=0.25,
        SleeveX=-0.55,
        EyeBallX=0.48,
        MouthForm=0.6,
    )
    return {"Param" + k: sign * v for k, v in controls.items() if "Param" + k in model.index}


def expressions(model):
    def p(**args):
        return {"Param" + k: v for k, v in args.items() if "Param" + k in model.index}

    return [
        ("rest", {}),
        ("blink", p(EyeROpen=0, EyeLOpen=0)),
        ("opening", p(EyeROpen=0.53, EyeLOpen=0.53, MouthOpenY=0.19, BrowRY=0.4, BrowLY=0.4)),
        ("wink", p(EyeROpen=0, EyeLOpen=1, MouthForm=0.56, EyeBallX=0.52)),
        ("glance", p(EyeBallX=-0.78, EyeBallY=-0.42, MouthForm=-0.65, BrowRY=-0.67, BrowLY=-0.62)),
        ("talk", p(MouthForm=0.28, MouthOpenY=0.51)),
        ("laugh", p(MouthOpenY=1.0, MouthForm=0.86, BrowLY=0.77, BrowRY=0.77)),
        ("left", directions(model, -1)),
        ("right", directions(model, 1) | p(MouthOpenY=0.46)),
    ]


def geometry(rig, model, pieces, face, profile):
    require(
        model.params == list(rig.params)
        and model.size == tuple(rig.size)
        and model.names == [p.name for p in pieces],
        "Core IDs or canvas changed",
    )
    for i, mesh in enumerate(rig.meshes):
        ids = [model.names[k] for k in model.masks[i]]
        require(
            ids == ([mesh.mask] if mesh.mask else [])
            and model.page[i] == mesh.page
            and np.allclose(model.uv[i], mesh.uv * [1, -1] + [0, 1], atol=1e-6)
            and np.array_equal(model.tris[i], mesh.tris[:, ::-1]),
            "Mesh round trip: " + mesh.name,
        )
    axes = {
        key: [float(low), float(high), float(default)]
        for key, low, high, default in zip(model.params, model.low, model.high, model.default, strict=True)
    }
    for name, (knots, default) in rig.params.items():
        require(np.allclose(axes[name], [knots[0], knots[-1], default]), "Broken range: " + name)
    base, neutral, order = model.pose({})
    require(order.tolist() == list(range(len(base))), "Unexpected draw order")
    for piece, pos, uv in zip(pieces, base, model.uv, strict=True):
        if piece.box:
            expected = (uv - [0.0, 1.0]) * (2048, -2048) - piece.atlas[1:3] + np.array(piece.box[:2])
            require(np.max(np.abs(expected - pos)) < 0.01, "Moved rest mesh: " + piece.name)

    def areas(xy):
        return np.concatenate([area2(v, t) for v, t in zip(xy, model.tris, strict=True)])

    initial = areas(base)
    require(np.min(initial) > 0.00001, "Degenerate neutral triangle")
    worst, count = 1.0, 0

    def check(values):
        nonlocal worst, count
        xy, alpha, current_order = model.pose(values)
        count += 1
        relative = areas(xy) / initial
        require(
            np.isfinite(relative).all() and relative.min() > 0.0001, "Folded triangle in pose " + str(count)
        )
        require(
            np.array_equal(order, current_order)
            and np.isfinite(alpha).all()
            and np.min(alpha) >= -0.0001
            and np.max(alpha) < 1.0001,
            "Alpha/order failure",
        )
        worst = min(worst, float(relative.min()))
        return xy, alpha

    mesh = model.names.index
    live = {}
    for name, (lower, upper, default) in axes.items():
        excursion = 0.0
        for limit in [lower, 0.5 * (lower + default), 0.5 * (default + upper), upper]:
            xy, alpha = check({name: limit})
            movement = max(float(abs(v - ref).max()) for v, ref in zip(xy, base, strict=True))
            excursion = max(excursion, movement)
        require(excursion > 0.027, "Inactive parameter: " + name)
        live[name] = round(excursion, 4)

    # Deterministic full-range asynchronous corners plus interior values.
    rng = np.random.default_rng(0x271828)
    for vector in np.vstack(
        [
            model.low,
            model.high,
            rng.uniform(model.low, model.high, (48, len(axes))),
            np.where(rng.random((80, len(axes))) > 0.5, model.low, model.high),
        ]
    ):
        check(dict(zip(axes, vector, strict=True)))
    for _, pose in expressions(model):
        check(pose)
    for side, other in (("R", "L"), ("L", "R")):
        xy, a = check({"ParamEye" + side + "Open": 0.0})
        require(
            a[mesh("Lash" + side)] > 0.99
            and a[mesh("Eye" + other)] > 0.99
            and a[mesh("Eye" + side)] < 0.01
            and a[mesh("Iris" + side)] < 0.01
            and a[mesh("Lash" + other)] < 0.01
            and np.max(abs(xy[mesh("Eye" + other)] - base[mesh("Eye" + other)])) < 0.002,
            "Blink isolation: " + side,
        )
        idx = mesh("Iris" + side)
        mid, _ = check({"ParamEye" + side + "Open": 0.47})
        ratio = np.ptp(face.project(mid[idx]), axis=0) / np.ptp(face.project(base[idx]), axis=0)
        require(np.max(np.abs(ratio - 1)) < 0.02, "Flattened iris: " + side)
        moved, _ = check({"ParamEyeBallX": 0.78})
        require(
            np.linalg.norm((moved[idx] - base[idx]).mean(0)) > face.span * 0.016,
            "No horizontal gaze: " + side,
        )
    widths = []
    jaw = mesh("LipInside")
    for level in np.linspace(0, 1, 21):
        xy, alpha = check(dict(ParamMouthOpenY=level))
        middle = face.project(xy[jaw]).reshape(9, 25, 2)[:, 12, 1]
        widths.append(float((middle[-1] - middle[0]) * alpha[jaw]))
        if level >= 0.24:
            require(
                alpha[jaw] > 0.99 and (alpha[mesh("LipRest")] < 0.01 or "LipTint" in model.names),
                "Double mouth",
            )
    require(min(np.diff(widths)) > 0 and widths[-1] > 0.21 and widths[0] < 0.0001, "Mouth opening curve")
    metrics = {
        "poses": count,
        "triangles": len(initial),
        "min_area_ratio": round(worst, 6),
        "max_axis_motion_px": live,
        "lip_open_in_eye_units": [round(k, 4) for k in widths[::5]],
    }
    if profile["long_body"]:
        shifted, _ = check({"ParamTrackShiftX": 1.0})
        positions = np.concatenate(base)
        delta = np.concatenate(shifted) - positions
        fraction = (positions[:, 1] - face.chin[1]) / (model.size[1] - face.chin[1])
        mid = np.median(delta[(fraction > 0.51) & (fraction < 0.76), 0])
        bottom = np.median(delta[fraction > 0.932, 0])
        require(
            np.isfinite([mid, bottom]).all() and mid > 0.105 * face.span and abs(bottom) < mid * 0.24,
            "No grounded lower-body response",
        )
        metrics["leg_vs_base_px"] = [round(float(k), 4) for k in (mid, bottom)]
    metrics["poses"] = count
    return axes, metrics


def mosaic(frames, columns):
    return np.vstack([np.hstack(frames[n : n + columns]) for n in range(0, len(frames), columns)])


def seam_test(view, model, face):
    # Compare identical head/body poses with secondary surfaces resting vs.
    # displaced. Outside a quarter of the inter-ocular distance, a moving
    # silhouette is expected; deep inside an opaque region, a pinhole is not.
    keys = ["Param" + k for k in ("HairWave", "HemX", "FringeX", "SleeveX", "HairFloat", "HemY")]
    probes = []
    for direction in (-1, 0, 1):
        base = {k: v for k, v in directions(model, direction).items() if k not in keys}
        reference = view.draw(base)[:, :, 3]
        dist = cv2.distanceTransform((reference > 217).astype("uint8"), cv2.DIST_L2, 5)
        inside = dist > 0.25 * face.span
        require(np.count_nonzero(inside) > 0.18 * face.span**2, "Insufficient opaque interior")
        for n in range(8):
            side, cloth, lift = (1 if n & bit else -1 for bit in (1, 2, 4))
            sample = (side, cloth, -side, -cloth, lift, -lift)
            pose = {k: v for k, v in zip(keys, sample, strict=True) if k in model.index}
            alpha = view.draw(base | pose)[:, :, 3]
            holes = int(np.count_nonzero(inside & (alpha < 122)))
            probes.append(holes)
            require(holes == 0, f"Uncovered inner seam at direction {direction}, scenario {n}: {holes} px")
    return dict(tests=len(probes), inner_holes_px=sum(probes), inset_eye_units=0.25)


def edge_sheet(model, view, face):
    # Real composed alpha on dissimilar backgrounds; not a mock silhouette.
    rows = []
    for sign in (-1, 1):
        controls = directions(model, sign)
        controls.update({k: float(sign) for k in ("ParamHairWave", "ParamHairFloat") if k in model.index})
        picture = view.draw(controls, face_box(model, face, controls, 5.1), (480, 480))
        row = []
        for color in ([25, 28, 44], [242, 242, 238], [20, 163, 124]):
            frame = picture[:, :, :3] + (1.0 - picture[:, :, 3:4] / 255.0) * color
            row.append(np.rint(frame.clip(0, 255)).astype("uint8"))
        rows.append(np.hstack(row))
    return np.vstack(rows)


def preview(model, pages, rgba, face):
    width, height = model.size
    bg = (0.119, 0.158, 0.206, 1.0)
    with Preview(model, pages) as renderer:
        rest = renderer.draw({})
        target = rgba.copy()
        target[:, :, :3] = np.rint(rgba[:, :, :3] * rgba[:, :, 3:4].astype(float) / 255)
        diff = np.abs(rest.astype(np.int16) - target)
        fg = target[:, :, 3] > 8
        mae = float(diff[fg].mean())
        union = np.logical_or(rest[:, :, 3] > 127, rgba[:, :, 3] > 127)
        intersection = np.logical_and(rest[:, :, 3] > 127, rgba[:, :, 3] > 127)
        iou = float(intersection.sum() / union.sum())
        require(
            iou > 0.997 and mae < 0.55 and np.mean(diff[fg] > 16) < 0.003,
            f"Rest appearance mismatch: MAE={mae:.3f} IoU={iou:.6f}",
        )
        seams = seam_test(renderer, model, face)
        edges = edge_sheet(model, renderer, face)
        faces = []
        for name, pose in expressions(model):
            frame = renderer.draw(pose, face_box(model, face, pose, 3.24), (768, 768))
            core = frame[300:474, 223:545, 3]
            require(float(np.mean(core < 120)) < 0.007, "Transparent central face: " + name)
            blended = frame[:, :, :3] + np.rint((255 - frame[:, :, 3:4]) * np.array(bg[:3]))
            faces.append(
                cv2.resize(
                    np.clip(blended, 0, 255).astype("uint8"), (384, 384), interpolation=cv2.INTER_AREA
                )
            )
        # Compare raw anchor-aligned crops, not just vertex counts.
        changes = {}
        region = face_box(model, face, {}, 2.27)

        def compare(pose):
            return renderer.draw(pose, region, (384, 384), bg)[:, :, :3].astype("int16")

        original = compare({})
        for label, pose in (
            ("talk", dict(ParamMouthOpenY=0.42)),
            ("blink", dict(ParamEyeLOpen=0.0)),
            ("gaze", dict(ParamEyeBallX=0.72)),
            ("smile", dict(ParamMouthForm=0.89)),
        ):
            difference = np.abs(compare(pose) - original).max(2)
            changes[label] = int(np.count_nonzero(difference > 9))
            require(changes[label] > 58, "Insufficient rendered change: " + label)
        # Equal camera, center and scale across these frames.
        h = height + max(0.13 * height, face.span * 1.53)
        w = max(width + 0.25 * width, width + 1.86 * face.span, 0.53 * h)
        box = ((width - w) / 2, (height - h) / 2, w, h)
        size = (round(1216 * w / h), 1216)
        bodies = []
        for pose in (directions(model, -1), {}, directions(model, 1)):
            pic = renderer.draw(pose, box, size, bg)[:, :, :3]
            bodies.append(cv2.resize(pic, (round(912 * w / h), 912), interpolation=cv2.INTER_AREA))
    return (
        dict(rest_fg_mae=round(mae, 6), rest_iou=round(iou, 7), changed_pixels=changes, seams=seams),
        mosaic(faces, 3),
        mosaic(bodies, 3),
        edges,
    )


def validate(core_path, files, folder, rig, pieces, rgba, face, profile, movie_dir=None):
    """Decode the exact bytes destined for the runtime package, not a design proxy."""
    model = json.loads(files[folder + ".model3.json"])
    refs = model["FileReferences"]
    engine = Core(core_path, files[refs["Moc"]])
    axes, metrics = geometry(rig, engine, pieces, face, profile)
    import io

    pages = []
    for tex in refs["Textures"]:
        with Image.open(io.BytesIO(files[tex])) as im:
            require(im.mode == "RGBA" and im.size == (2048, 2048), "Atlas format")
            pages.append(np.array(im))
    images, expressions_sheet, body_sheet, edges = preview(engine, pages, rgba, face)
    replay = None
    if movie_dir is not None:
        from .motion import trace, movie
        from .package import dumps, digest

        config = json.loads(files[folder + ".vtube.json"])
        physics = json.loads(files[refs["Physics"]])
        samples = trace(engine, config, physics)
        target = movie_dir / "motion.mp4"
        replay = movie(engine, pages, face, samples, target)
        replay["sha256"] = digest(target.read_bytes())
        timeline = dumps(dict(source="synthetic_axes", fps=replay["fps"], frames=samples))
        with (movie_dir / "motion.json").open("xb") as f:
            f.write(timeline)
        replay["timeline_sha256"] = digest(timeline)
    return (
        axes,
        {"core_version": int(engine.version), "geometry": metrics, "image": images, "motion": replay},
        {"expressions.png": expressions_sheet, "body.png": body_sheet, "edges.png": edges},
    )
