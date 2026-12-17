# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#   "anime-face-detector==0.1.0", "numpy==2.2.6", "opencv-python-headless==4.12.0.88",
#   "pillow==12.3.0", "onnxruntime==1.23.2", "safetensors==0.8.0",
#   "torch==2.8.0", "torchvision==0.23.0", "segment-anything==1.0",
#   "moderngl==5.13.0", "glcontext==3.2.0", "imageio-ffmpeg==0.8.2",
# ]
# ///
"""Single-picture entry point. See ../references/onepic.md before first use."""

from __future__ import annotations

import argparse
import gc
import json
import os
from pathlib import Path
import sys

from onepic import VERSION


def parse():
    p = argparse.ArgumentParser(description="One local character PNG/JPEG/WebP -> VTube Studio runtime ZIP")
    p.add_argument("illustration", type=Path, nargs="?", help="single character, both eyes visible")
    p.add_argument(
        "--out", type=Path, default=Path("OnePic-results"), help="parent of a new delivery directory"
    )
    p.add_argument("--core", type=Path, help="absolute path to an installed trusted Cubism Core library")
    p.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    p.add_argument("--cache", type=Path, help="weight directory (defaults to ~/.cache/vt-onepic)")
    p.add_argument("--fetch", action="store_true", help="pre-fetch/verify all weights; image optional")
    p.add_argument("--offline", action="store_true", help="never download missing weights")
    p.add_argument(
        "--no-movie", action="store_true", help="keep static QA sheets but omit the diagnostic MP4"
    )
    p.add_argument("--test-vts", action="store_true", help="also require an isolated Windows VTS load test")
    p.add_argument("--version", action="version", version="OnePic " + VERSION)
    ns = p.parse_args()
    if not ns.fetch and ns.illustration is None:
        p.error("give one illustration or use --fetch")
    return ns


def fresh(parent, name):
    parent = parent.expanduser().resolve()
    parent.mkdir(parents=True, exist_ok=True)
    for n in range(1, 10001):
        path = parent / (name if n == 1 else f"{name}-{n:03}")
        try:
            path.mkdir()
            return path
        except FileExistsError:
            continue
    raise FileExistsError("Too many prior deliveries. Pick another --out parent.")


def write_new(path, data):
    with path.open("xb") as f:
        f.write(data)
    if path.read_bytes() != data:
        raise OSError("Readback failed: " + path.name)


def split(rgb, weights, requested):
    import torch
    from onepic.parsing import Parser

    cuda = torch.cuda.is_available()
    if requested == "cuda" and not cuda:
        raise ValueError("CUDA build/device not available. Use --device cpu.")
    gpu = requested == "cuda" or (
        requested == "auto" and cuda and torch.cuda.mem_get_info()[0] > 6 * 1024**3
    )
    checkpoint = weights.get("body")
    if gpu:
        try:
            return Parser(checkpoint, "cuda")(rgb), "cuda"
        except torch.cuda.OutOfMemoryError:
            if requested != "auto":
                raise
            print("Insufficient VRAM; switching to CPU.", flush=True)
        gc.collect()
        torch.cuda.empty_cache()
    return Parser(checkpoint, "cpu")(rgb), "cpu"


def build(args):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from onepic.inputs import Weights, MODELS, read_art, detect, flatten, sha256

    weights = Weights(args.cache, args.offline)
    if args.fetch:
        for name in MODELS:
            print("VERIFIED", weights.get(name).name, flush=True)
        if not args.illustration:
            return
    from onepic.core import locate_core
    from onepic.rigging import separate, author
    from onepic.qa import validate
    from onepic.package import archive, assets, digest, dumps, png
    import cv2
    import torch

    threads = min(6, os.cpu_count() or 2)
    cv2.setNumThreads(threads)
    torch.set_num_threads(threads)
    source = args.illustration.expanduser().resolve(strict=True)
    library = locate_core(args.core)
    print("[1/5] Local matte, face and 28 landmarks", flush=True)
    if not source.is_file() or source.stat().st_size > 96 * 1024**2:
        raise ValueError("Expected a single image file up to 96 MiB.")
    source_hash = sha256(source)
    rgba, meta = read_art(source, weights)
    rgb = flatten(rgba)
    face = detect(rgb, weights)
    print(f"[2/5] Part inference; eye spacing {face.span:.1f} px", flush=True)
    logits, device = split(rgb, weights, args.device)
    pieces, pages, profile, clean, ids = separate(rgba, face, logits)
    del logits, rgb
    print(
        f"[3/5] Restoring occlusions, binding {len(pieces)} meshes and {len(pages)} atlas(es)", flush=True
    )
    rig = author(rgba, face, pieces, profile)
    folder, files = assets(rig, rig.encode(), pages, rgba, face)
    del pages
    print("[4/5] Reload actual moc3/atlas bytes, stress joints and render", flush=True)
    result = fresh(args.out, folder)
    review = result / "review"
    review.mkdir()
    axes, metrics, pictures = validate(
        library, files, folder, rig, pieces, rgba, face, profile, None if args.no_movie else review
    )
    native = "not_run"
    if args.test_vts:
        from onepic.smoke import smoke

        print("[4/5] Opt-in: staging this model for an isolated VTube Studio load test", flush=True)
        native = smoke(library, args.out.expanduser().resolve(), folder, files, len(axes))
        print(native["status"], native["version"], flush=True)
    if sha256(source) != source_hash:
        raise ValueError("Source changed during generation.")
    print("[5/5] Verifying archive and writing a fresh delivery directory", flush=True)
    data = archive(folder, files)
    design = result / "design"
    layers = design / "layers"
    layers.mkdir(parents=True)
    for piece in pieces:
        write_new(layers / (piece.name + ".png"), png(piece.art))
    write_new(design / "underpaint.png", png(clean))
    write_new(design / "material-ids.png", png(ids))
    for name, image in pictures.items():
        write_new(review / name, png(image))
    mapping = dict(
        source=meta,
        canvas=list(map(int, rig.size)),
        eye_distance_px=face.span,
        keypoints=face.points.round(4).tolist(),
        profile=profile,
        layers=[p.details() for p in pieces],
        warps=[w.name for w in rig.warps],
        parameters=rig.params,
    )
    write_new(design / "parts.json", dumps(mapping))
    package = result / (folder + ".zip")
    proof = {
        f.relative_to(result).as_posix(): sha256(f)
        for root in (review, design)
        for f in sorted(root.rglob("*"))
        if f.is_file()
    }
    manifest = dict(
        schema="onepic-1",
        generator=VERSION,
        status="CORE_AND_PREVIEW_OK",
        evidence=proof,
        vts_session=native,
        camera="not_tested",
        source_sha256=source_hash,
        package=package.name,
        sha256=digest(data),
        device=device,
        weights={key: MODELS[key][-1] for key in weights.used},
        axes=axes,
        assets={k: digest(v) for k, v in files.items()},
        qa=metrics,
        matte=meta["matte"],
        face_confidence=face.confidence,
        detection_score=face.detection,
        meshes=len(pieces),
        warps=len(rig.warps),
        full_length=profile["long_body"],
        fill_pixels=sum(p.hidden for p in pieces) + sum(profile["feature_fill_px"].values()),
    )
    write_new(result / "report.json", dumps(manifest))
    # No ZIP is emitted until all validation and evidence writes succeed.
    temp = result / "validated.partial"
    write_new(temp, data)
    temp.rename(package)
    print(
        json.dumps(
            dict(
                status=manifest["status"],
                zip=str(package),
                report=str(result / "report.json"),
                sha256=manifest["sha256"],
                poses=metrics["geometry"]["poses"],
                vts=native if isinstance(native, str) else native["status"],
            ),
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    arguments = parse()
    try:
        build(arguments)
    except Exception as exc:
        print(f"ONEPIC_FAIL {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
