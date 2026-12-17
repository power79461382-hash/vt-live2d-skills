"""Local portrait intake, verified network weights and facial landmark inference."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import tempfile
import time
import urllib.request

import cv2
import numpy as np
from PIL import Image, ImageOps

from .moc import require

# Pinned model revisions, exact lengths and SHA-256 of individual assets.
MODELS = {
    "face": (
        "deepghs/anime_face_detection",
        "784dc4c0bb692351ddcdbe6131a050b17d3025d5",
        "face_detect_v1.4_n/model.onnx",
        12102558,
        "fd860b650a4377046842c3cd80d01b0b408bdfbdb4acee5759630f82c6ef04a9",
    ),
    "landmarks": (
        "hysts/anime-face-detector-hrnetv2",
        "9b3435248b26aeb82e2a8578fe9d86d5d57158af",
        "model.safetensors",
        38917560,
        "e71271376406a743c01528a0460637fcc06e72aeeea583f85007cc72dc8b7a4a",
    ),
    "body": (
        "24yearsold/l2d_sam_iter2",
        "0b0608310fb7a89e32ecd7397147a249540cf1e7",
        "checkpoint-18000.pt",
        1294766917,
        "dda82b916f6c340bc5a6c3a077ff1214f9906906abe3707b1076d55b508f253f",
    ),
    "matte": (
        "skytnt/anime-seg",
        "493cb60893f47441b26ec4fb9a306bce9e342982",
        "isnetis.onnx",
        176069933,
        "f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99",
    ),
}


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def default_cache():
    return Path(os.environ.get("VT_ONEPIC_CACHE", Path.home() / ".cache/vt-onepic")).expanduser()


class Weights:
    """Only fetch static assets by immutable URL. Never send the input image."""

    def __init__(self, cache=None, offline=False):
        self.folder = Path(cache or default_cache()).resolve()
        self.offline = offline
        self.used = {}

    def get(self, name):
        if name in self.used:
            return self.used[name]
        repo, rev, leaf, size, sha = MODELS[name]
        dest = self.folder / (repo.split("/")[-1] + "-" + leaf.split("/")[-1])
        if not dest.exists():
            if self.offline:
                raise FileNotFoundError(
                    f"Offline: missing {dest.name}. Run --fetch once with network access."
                )
            self.folder.mkdir(parents=True, exist_ok=True)
            url = f"https://huggingface.co/{repo}/resolve/{rev}/{leaf}"
            print(f"Fetching {repo} ({size / 1e6:.1f} MB)", flush=True)
            for attempt in range(3):
                tmp = None
                try:
                    with tempfile.NamedTemporaryFile(dir=self.folder, delete=False) as f:
                        tmp = Path(f.name)
                        req = urllib.request.Request(url, headers={"User-Agent": "vt-live2d-skills/onepic"})
                        with urllib.request.urlopen(req, timeout=120) as remote:
                            require(remote.geturl().startswith("https://"), "Unsafe asset redirect")
                            while buf := remote.read(2**20):
                                require(f.tell() + len(buf) <= size, "Unexpected model length")
                                f.write(buf)
                    require(
                        tmp.stat().st_size == size and sha256(tmp) == sha,
                        "Incomplete or changed model: " + repo,
                    )
                    tmp.replace(dest)
                    break
                except OSError as e:
                    if attempt == 2:
                        raise OSError(
                            f"Could not download {repo}/{leaf} ({type(e).__name__}). "
                            "Retry --fetch or place the pinned file in the cache."
                        ) from None
                    time.sleep(attempt + 1)
                finally:
                    if tmp is not None:
                        tmp.unlink(missing_ok=True)
        require(
            dest.is_file()
            and not dest.is_symlink()
            and dest.stat().st_size == size
            and sha256(dest) == sha,
            "Unexpected cached file, not loaded: " + str(dest),
        )
        self.used[name] = dest
        return dest


def session(path):
    import onnxruntime as ort

    ort.disable_telemetry_events()
    config = ort.SessionOptions()
    config.intra_op_num_threads = min(os.cpu_count() or 2, 5)
    return ort.InferenceSession(str(path), sess_options=config, providers=["CPUExecutionProvider"])


def letterbox(rgb, side, color):
    h, w = rgb.shape[:2]
    s = side / max(h, w)
    nh, nw = round(h * s), round(w * s)
    x, y = (side - nw) // 2, (side - nh) // 2
    out = np.full((side, side, 3), color, np.uint8)
    out[y : y + nh, x : x + nw] = cv2.resize(
        rgb, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
    )
    return np.ascontiguousarray(out.transpose(2, 0, 1)[None], np.float32) / 255, (x, y, nw, nh), s


def flatten(rgba):
    alpha = rgba[:, :, 3:4].astype("f") / 255
    return np.rint(rgba[:, :, :3] * alpha + 245 * (1 - alpha)).astype(np.uint8)


def edge_colors(rgba):
    """Remove matte spill only when the rim actually fits a flat background.

    A classifier has limited resolution on hair. Infer subpixel coverage from
    observed RGB, local opaque foreground and a low-order background estimate.
    If the background has texture, keep the conservative learned cutout.
    """
    from .layers import components, nearest

    h, w = rgba.shape[:2]
    old = rgba[:, :, 3].astype("float32") / 255
    y, x = np.mgrid[0:h, 0:w].astype("float32")
    rim = ((x < 5) | (x >= w - 5) | (y < 5) | (y >= h - 5)) & (old < 0.06)
    if rim.sum() < 4 * (h + w) or np.mean(old > 0.75) < 0.01:
        return False
    coords = np.stack([np.ones_like(x), x / w, y / h, (x / w) * (y / h)], axis=2)
    foreground = rgba[:, :, :3].astype("float32")
    fit = rim.copy()
    for _ in range(2):
        coeff = np.linalg.lstsq(coords[fit], foreground[fit], rcond=None)[0]
        background = np.clip(coords @ coeff, 0, 255)
        gap = foreground - background
        contrast = np.linalg.norm(gap, axis=2)
        fit = rim & (contrast < 14)
        if fit.sum() < 0.90 * rim.sum():
            return False
    if np.percentile(contrast[rim], 90) > 9:
        return False
    solid = (old > 0.925) & (contrast > 47)
    if not np.any(solid):
        return False
    # A saturated halo can itself have high network confidence. At a
    # colour-key boundary do not let such a pixel be its own donor.
    peak = cv2.dilate(contrast, np.ones((5, 5), np.uint8))
    core = solid & (contrast >= 0.94 * peak) & (contrast > min(142, np.median(contrast[solid]) * 0.62))
    dist, py, px = nearest(core if core.any() else solid)
    donor = foreground[py, px] - background
    u = np.clip(np.sum(gap * donor, axis=2) / np.maximum(64, np.sum(donor**2, axis=2)), 0, 1)
    residual = np.linalg.norm(gap - donor * u[:, :, None], axis=2)
    # Extend through connected fine strands that the model nearly discarded.
    reach = cv2.dilate((old > 0.2).astype("uint8"), np.ones((23, 23), np.uint8)) > 0
    matte = np.maximum(old, np.clip((contrast - 12) / 77, 0, 1) * reach)
    reliable = (residual < 21) & (dist < 20) & (reach | (old > 0.02))
    reliable &= ~solid
    matte[reliable] = u[reliable]
    sky = components((contrast < 23) & (old < 0.94), 25)
    near_bg = cv2.dilate(sky.astype("uint8"), np.ones((7, 7), np.uint8)) > 0
    local = cv2.dilate(peak, np.ones((9, 9), np.uint8))
    local = np.maximum(local, min(184.0, np.median(contrast[solid]) * 0.68))
    spill = near_bg & (local > 80) & reach & (contrast < 0.78 * local)
    projected = np.minimum(1.0, contrast / np.maximum(local, 72.0))
    matte[spill] = np.minimum(matte[spill], np.clip(u, projected * 0.94, projected * 1.10)[spill])
    matte *= np.clip((contrast - 9) / 21, 0.0, 1.0)
    # Guard against erasing an opaque costume painted the background colour.
    far = cv2.erode((old > 0.96).astype("uint8"), np.ones((21, 21), np.uint8)) > 0
    far |= (old > 0.96) & ~near_bg & ~sky
    matte[far] = old[far]
    edge = (matte > 0.015) & (matte < 0.999) & ~far
    lifted = gap[edge] / np.maximum(0.08, matte[edge, None])
    trust = (np.clip(1.18 - 1.46 * matte[edge], 0, 1) * spill[edge])[:, None]
    lifted = lifted * (1 - trust) + donor[edge] * trust
    rgba[edge, :3] = np.rint(np.clip(background[edge] + lifted, 0, 255))
    rgba[:, :, 3] = np.rint(matte * 255).astype("uint8")
    return True


def read_art(path, weights):
    require(path.is_file() and path.stat().st_size <= 96 * 1024**2, "Expected one image file below 96 MiB.")
    with Image.open(path, formats=["PNG", "WEBP", "JPEG"]) as im:
        require(getattr(im, "n_frames", 1) == 1, "Use a still illustration, not an animation.")
        require(
            im.width * im.height <= 48_000_000
            and min(im.size) >= 256
            and 0.18 < im.width / im.height < 3.2,
            "Unsupported size. Use a portrait of at most 48 MP.",
        )
        im = ImageOps.exif_transpose(im).convert("RGBA")
        original_size = im.size
        im.thumbnail((1984, 1984), resample=Image.Resampling.LANCZOS)
        rgba = np.array(im)
    alpha = rgba[:, :, 3]
    opaque = np.mean(alpha < 24) < 0.01
    flat = False
    if opaque:
        data, (x, y, w, h), _ = letterbox(flatten(rgba), 1024, 0)
        mat = session(weights.get("matte")).run(None, {"img": data})[0][0, 0]
        mask = cv2.resize(
            mat[y : y + h, x : x + w], (rgba.shape[1], rgba.shape[0]), interpolation=cv2.INTER_LINEAR
        )
        alpha[:] = np.rint(alpha * np.clip((mask - 0.025) / 0.95, 0, 1)).astype(np.uint8)
        flat = edge_colors(rgba)
    alpha[alpha < 3] = 0
    if np.percentile(alpha, 99) >= 249:
        alpha[alpha >= 249] = 255
    require(np.mean(alpha > 160) >= 0.025, "No substantial foreground after matting.")
    # Crop empty margins, then keep a transparent border for antialiasing.
    x, y, w, h = cv2.boundingRect((alpha > 5).astype(np.uint8))
    result = cv2.copyMakeBorder(rgba[y : y + h, x : x + w], 8, 8, 8, 8, cv2.BORDER_CONSTANT)
    return result, {
        "size": original_size,
        "crop": [x, y, w, h],
        "matte": "IS-Net+edge" if flat else "IS-Net" if opaque else "source",
    }


@dataclass
class Face:
    points: np.ndarray
    confidence: float
    detection: float

    def __post_init__(self):
        left, r = [self.points[i : i + 6].mean(axis=0) for i in (11, 17)]
        self.center = (left + r) * 0.5
        self.span = float(np.linalg.norm(r - left))
        require(self.span >= 38, "Face too small. Use a higher-resolution portrait with both eyes visible.")
        self.u = (r - left) / self.span
        self.v = np.array([-self.u[1], self.u[0]])
        self.basis = np.stack([self.u, self.v])
        self.local = self.project(self.points)
        self.chin = self.points[2]
        require(
            self.u[0] > 0.77
            and 0.57 < self.local[2, 1] < 1.85
            and abs(self.local[2, 0]) < 0.52
            and 0.17 < self.local[25, 1] < self.local[2, 1] - 0.075,
            "Need a frontal or slightly turned face with visible chin and mouth.",
        )
        for i in (11, 17):
            eye = self.local[i : i + 6]
            require(
                0.22 < np.ptp(eye[:, 0]) < 0.87 and 0.085 < np.ptp(eye[:, 1]) < 0.69,
                "Both eyes must be open and visible.",
            )
        width = self.local[26, 0] - self.local[24, 0]
        require(
            0.11 < width < 0.88 and self.local[27, 1] - self.local[25, 1] < 0.18,
            "Use a resting mouth or a small closed smile.",
        )

    def project(self, p):
        return (p - self.center) @ self.basis.T / self.span

    def lift(self, local):
        return self.center + (np.asarray(local) @ self.basis) * self.span


def detect(rgb, weights):
    data, (dx, dy, _, _), ratio = letterbox(rgb, 800, 114)
    pred = session(weights.get("face")).run(None, {"images": data})[0][0].T
    xywh = pred[:, :4].copy()
    xywh[:, :2] -= xywh[:, 2:] * 0.5 + [dx, dy]
    xywh /= ratio
    ids = cv2.dnn.NMSBoxes(xywh.tolist(), pred[:, 4].tolist(), 0.34, 0.42)
    ids = sorted(np.asarray(ids).ravel(), key=lambda k: float(-pred[k, 4]))
    require(
        len(ids) and pred[ids[0], 4] >= 0.49, "No clear anime face found. Use one front-facing character."
    )
    require(len(ids) <= 5, "Too many face candidates. Use one full figure.")
    boxes = xywh[ids].copy()
    boxes[:, 2:] += boxes[:, :2]
    from anime_face_detector._landmark import load_landmark_model

    model = load_landmark_model(str(weights.get("landmarks")), device="cpu")
    found = model.detect(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), boxes)
    # Bows, shoes and ornamental badges may trigger the detector: check for
    # an independent face geometry rather than suppressing low scores blindly.
    for extra in found[1:]:
        other_eyes = extra[11:23, 2]
        require(
            not (extra[:, 2].mean() > 0.56 and other_eyes.min() > 0.32),
            "More than one face found. Crop to a single character.",
        )
    marks = found[0]
    confidence = float(np.mean(marks[:, 2]))
    require(
        np.isfinite(marks).all() and confidence > 0.58 and marks[11:23, 2].min() > 0.36,
        "Low eye/face landmark confidence.",
    )
    return Face(marks[:, :2].astype(float), confidence, float(pred[ids[0], 4]))
