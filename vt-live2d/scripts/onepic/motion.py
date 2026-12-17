"""Diagnostic timeline only. No clip, synthetic input or oscillator enters the ZIP."""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np

from .moc import area2, require
from .render import Preview, face_box


def trace(model, cfg, physics):
    """Exercise the actual tracking map. Delay and spring model are illustrative,
    not VTS's proprietary smoothing or a recording from a camera or microphone.
    """
    # Time, X/Y position, XYZ angle, smile, gaze XY, brow L/R.
    keys = np.array(
        [
            [0.0, 0, 0, 0, 0, 0, 0.462, 0, 0, 0.5, 0.5],
            [0.32, 0, 0, 0, 0, 0, 0.53, 0.25, 0.12, 0.56, 0.51],
            [1.14, -0.83, 0.36, -15, 7, -11, 0.68, 0.47, 0.19, 0.65, 0.54],
            [1.56, -0.89, 0.12, -13, 4, -5, 0.59, -0.17, -0.16, 0.5, 0.48],
            [2.53, 0.98, -0.55, 16, -8, 12, 0.34, -0.52, 0.1, 0.43, 0.38],
            [2.98, 0.69, -0.31, 10, -7, 6, 0.63, 0.04, 0.32, 0.42, 0.57],
            [3.51, 0.02, 0.19, -0.9, 6, -5, 0.80, 0, 0.06, 0.56, 0.62],
            [4.08, -0.59, 0.34, 11, 3, -9, 0.85, -0.31, -0.04, 0.63, 0.55],
            [4.42, -0.39, -0.28, 8, -9, -6, 0.71, 0.22, -0.04, 0.51, 0.5],
            [4.94, 0.49, 0.14, -9, 5, 6, 0.55, 0.31, 0.18, 0.46, 0.55],
            [5.70, 0, 0, 0, 0, 0, 0.462, 0, 0, 0.5, 0.5],
            [6.4, 0, 0, 0, 0, 0, 0.462, 0, 0, 0.5, 0.5],
        ]
    )
    words = np.array(
        [
            [0.0, 0.0],
            [0.38, 0.0],
            [0.50, 0.235],
            [0.64, 0.027],
            [0.79, 0.48],
            [1.0, 0.17],
            [1.22, 0.39],
            [1.45, 0.01],
            [1.83, 0.01],
            [2.03, 0.25],
            [2.15, 0.03],
            [2.33, 0.42],
            [2.51, 0.18],
            [2.72, 0.005],
            [3.03, 0.01],
            [3.26, 0.37],
            [3.53, 0.624],
            [3.85, 0.22],
            [4.07, 0.03],
            [4.28, 0.16],
            [4.42, 0.015],
            [4.7, 0.44],
            [4.97, 0.17],
            [5.13, 0.30],
            [5.36, 0.005],
            [6.4, 0.0],
        ]
    )
    channels = (
        "FacePositionX",
        "FacePositionY",
        "FaceAngleX",
        "FaceAngleY",
        "FaceAngleZ",
        "MouthSmile",
        "EyeRightX",
        "EyeRightY",
        "BrowLeftY",
        "BrowRightY",
    )
    pos = dict(zip(model.params, map(float, model.default), strict=True))
    speed = dict.fromkeys(model.params, 0.0)
    frames = []
    for tick in range(384):
        t = tick / 60
        j = int(np.searchsorted(keys[:, 0], t, side="right"))
        before, after = keys[j - 1], keys[j]
        u = (t - before[0]) / (after[0] - before[0])
        value = before + (after - before) * (u * u * (3.0 - 2.0 * u))
        inputs = dict(zip(channels, value[1:], strict=True))
        inputs["MouthOpen"] = float(np.interp(t, words[:, 0], words[:, 1]))
        for side in ("Right", "Left"):
            events = [(0.416, 0.093), (1.88, 0.11), (4.36, 0.114), (5.27, 0.09)]
            if side == "Right":
                events.append((3.38, 0.19))
            u = min(min(1.0, abs(t - t0) / dt) for t0, dt in events)
            inputs["EyeOpen" + side] = 0.02 + 0.61 * u * u * (3.0 - 2.0 * u)
        for rule in cfg["ParameterSettings"]:
            k = rule["OutputLive2D"]
            lo, hi = rule["InputRangeLower"], rule["InputRangeUpper"]
            u = min(max((inputs[rule["Input"]] - lo) / (hi - lo), 0.0), 1.0)
            a, b = rule["OutputRangeLower"], rule["OutputRangeUpper"]
            target = a + (b - a) * u
            pos[k] += (target - pos[k]) / (1.0 + 0.112 * rule["Smoothing"])
        for group in physics["PhysicsSettings"]:
            dest = group["Output"][0]
            k = dest["Destination"]["Id"]
            aim = 0.0
            for row in group["Input"]:
                if row["Type"] != "Angle":
                    continue
                source = row["Source"]["Id"]
                sign = -1.0 if row["Reflect"] else 1.0
                aim += pos[source] / model.high[model.index[source]] * sign * 0.01 * row["Weight"]
            bob = group["Vertices"][1]
            target = dest["Scale"] * aim
            rate = 0.50 * bob["Acceleration"] / math.sqrt(bob["Radius"])
            speed[k] += (target - pos[k]) * rate * rate - 1.34 * rate * speed[k]
            pos[k] = min(1.0, max(-1.0, pos[k] + speed[k]))
        if tick % 2 == 0:
            frames.append({k: round(float(v), 6) for k, v in pos.items()})
    return frames


def movie(model, pages, face, frames, path: Path, label="SYNTHETIC INPUTS", fps=30):
    from imageio_ffmpeg import write_frames

    require(not path.exists() and path.suffix == ".mp4", "Expected a new MP4 preview path")
    w, h = model.size
    span = max(h * 1.108, h + 1.20 * face.span, 1.22 * w)
    rect = ((w - span) * 0.5, (h - span) * 0.5, span, span)
    bg = (0.088, 0.118, 0.165, 1.0)
    writer = write_frames(
        str(path),
        (1408, 736),
        fps=fps,
        codec="libx264",
        pix_fmt_in="rgb24",
        pix_fmt_out="yuv420p",
        quality=8,
        macro_block_size=16,
        output_params=["-threads", "4", "-movflags", "+faststart"],
    )
    writer.send(None)
    try:
        with Preview(model, pages) as draw:
            for index, values in enumerate(frames):
                require(set(values) == set(model.params), "Missing replay parameter")
                xy, _, _ = model.pose(values)
                require(
                    all(
                        np.min(area2(points, tri)) > 0.0 for points, tri in zip(xy, model.tris, strict=True)
                    ),
                    "Folded motion frame: " + str(index),
                )
                frame = np.empty((736, 1408, 3), np.uint8)
                frame[:] = [19, 25, 35]
                frame[16:720, :704] = draw.draw(values, rect, (704, 704), bg)[:, :, :3]
                portrait = draw.draw(values, face_box(model, face, values, 3.75), (704, 704), bg)
                frame[56:680, 744:1368] = portrait[40:664, 40:664, :3]
                cv2.putText(
                    frame,
                    "ONEPIC    /    CUBISM CORE    /    " + label,
                    (744, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.51,
                    (194, 217, 235),
                    1,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    frame,
                    f"{index / fps:05.2f} s",
                    (1292, 714),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.50,
                    (194, 217, 235),
                    1,
                    cv2.LINE_AA,
                )
                cv2.line(
                    frame, (744, 708), (744 + int(510 * (index + 1) / len(frames)), 708), (96, 192, 181), 3
                )
                writer.send(frame)
    finally:
        writer.close()
    # Decode the saved video, and reject a truncated, blank or frozen preview.
    stream = cv2.VideoCapture(str(path))
    try:
        total, delta, rest = 0, 0.0, None
        while True:
            ok, frame = stream.read()
            if not ok:
                break
            require(frame.shape == (736, 1408, 3), "Unexpected preview dimensions")
            face_img = frame[56:680, 744:1368]
            if rest is None:
                rest = face_img.copy()
            delta = max(delta, float(cv2.absdiff(face_img, rest).mean()))
            total += 1
        require(total == len(frames) and delta > 1.0, "Preview failed to round-trip or was static")
        return dict(frames=total, fps=fps, source=label, max_face_change=round(delta, 3))
    finally:
        stream.release()
