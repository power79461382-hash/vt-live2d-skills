"""Reproduce the public two-skill ZIP. No globbing, network access or automatic Git operations."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "VT-Live2D-Skills.zip"
MEMBERS = """vt-live2d-qa/SKILL.md
vt-live2d-qa/agents/openai.yaml
vt-live2d-qa/references/onepic.md
vt-live2d-qa/references/v035.md
vt-live2d-qa/references/validation.md
vt-live2d-qa/scripts/audit_onepic.py
vt-live2d-qa/scripts/audit_vts.py
vt-live2d-qa/scripts/motion_probe.py
vt-live2d/SKILL.md
vt-live2d/agents/openai.yaml
vt-live2d/references/onepic.md
vt-live2d/references/performance.md
vt-live2d/references/production.md
vt-live2d/scripts/brief.py
vt-live2d/scripts/make_vts.py
vt-live2d/scripts/onepic/__init__.py
vt-live2d/scripts/onepic/core.py
vt-live2d/scripts/onepic/features.py
vt-live2d/scripts/onepic/inputs.py
vt-live2d/scripts/onepic/layers.py
vt-live2d/scripts/onepic/moc.py
vt-live2d/scripts/onepic/motion.py
vt-live2d/scripts/onepic/package.py
vt-live2d/scripts/onepic/parsing.py
vt-live2d/scripts/onepic/qa.py
vt-live2d/scripts/onepic/render.py
vt-live2d/scripts/onepic/rigging.py
vt-live2d/scripts/onepic/smoke.py""".splitlines()


def payload():
    files = {}
    for name in MEMBERS:
        source = ROOT / name
        if source.resolve() != source or not source.is_file():
            raise ValueError("Missing or linked source: " + name)
        raw = source.read_bytes()
        if b"\0" in raw or not raw.decode("utf-8-sig").strip():
            raise ValueError("Expected a nonempty UTF-8 source: " + name)
        files[name] = raw
    return files


def build(files):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name in MEMBERS:
            slot = ZipInfo(name, (2025, 1, 1, 0, 0, 0))
            slot.create_system = 3
            slot.external_attr = 0o100644 << 16
            archive.writestr(slot, files[name], compress_type=ZIP_DEFLATED, compresslevel=9)
    return buffer.getvalue()


def verify(data, files):
    with ZipFile(BytesIO(data)) as archive:
        if archive.namelist() != MEMBERS or archive.testzip() is not None:
            raise ValueError("Archive has unexpected files, ordering or invalid CRCs")
        for name in MEMBERS:
            if archive.read(name) != files[name]:
                raise ValueError("Source/archive mismatch: " + name)
    return sha256(data).hexdigest().upper()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="replace only the release ZIP at repository root"
    )
    args = parser.parse_args()
    files = payload()
    if args.write:
        raw = build(files)
        verify(raw, files)
        if ARCHIVE.resolve() != ARCHIVE:
            raise ValueError("Refusing to replace a link")
        ARCHIVE.write_bytes(raw)
    digest = verify(ARCHIVE.read_bytes(), files)
    if not args.write and digest not in (ROOT / "README.md").read_text("utf-8"):
        raise ValueError("Update the SHA-256 in README.md")
    print("SKILLS_ZIP_OK", len(files), digest)


if __name__ == "__main__":
    main()
