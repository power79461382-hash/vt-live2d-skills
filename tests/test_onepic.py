# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["numpy==2.2.6", "pillow==12.3.0", "opencv-python-headless==4.12.0.88"]
# ///
"""Public offline tests. A geometric fixture is not evidence of finished artwork.

Optional ONEPIC_TEST_ROOT points at a local batch of real OnePic deliveries.
No fixture image, runtime library, weight, telemetry or network is needed here.
"""

import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for item in [ROOT / "vt-live2d/scripts", ROOT / "vt-live2d-qa/scripts", ROOT / "tools"]:
    sys.path.insert(0, str(item))

import audit_onepic as qa  # noqa: E402
import package_skills as release  # noqa: E402
from make_vts import fresh, write_new  # noqa: E402
from onepic.inputs import Face, MODELS, Weights  # noqa: E402
from onepic.layers import Piece, extend, pack  # noqa: E402
from onepic.moc import Rig, grid, triangles  # noqa: E402
from onepic.package import archive, assets, dumps  # noqa: E402
from onepic.rigging import author  # noqa: E402


def landmarks(angle=0.0):
    p = np.zeros((28, 2))
    p[2] = [0, 1.03]
    for start, dx in ((11, -0.5), (17, 0.5)):
        p[start : start + 6] = np.array(
            [[-0.24, -0.03], [0, -0.16], [0.24, -0.03], [-0.17, 0.055], [0, 0.11], [0.17, 0.055]]
        ) + [dx, 0.0]
    p[24:] = [[-0.20, 0.57], [0, 0.60], [0.20, 0.57], [0, 0.62]]
    co, si = np.cos(angle), np.sin(angle)
    return (p @ np.array([[co, si], [-si, co]])) * 60 + [146, 124]


def fixture():
    # Synthetic solid tiles test serialization, not AI segmentation, visual
    # fidelity or native tracking. Real-input runs are a different check.
    face = Face(landmarks(), 0.95, 0.9)
    source = np.full((529, 302, 4), 255, np.uint8)
    tiles = []

    def add(name, part, bounds):
        x0, y0, x1, y1 = bounds
        art = np.full((y1 - y0, x1 - x0, 4), 255, np.uint8)
        tiles.append(Piece(name, art, bounds, part))

    add("Torso", "Body", (25, 186, 281, 517))
    add("Complexion", "Head", (73, 60, 214, 187))
    add("Fringe", "Hair", (54, 9, 240, 119))
    for side, x in (("R", 116), ("L", 176)):
        for prefix in ("Eye", "Aperture", "Iris", "Lash"):
            add(prefix + side, "Eyes", (x - 19, 109, x + 19, 136))
    for name in ("LipRest", "LipInside", "LipTeeth"):
        add(name, "Mouth", (129, 150, 163, 175))
    pages = pack(tiles)
    rig = author(source, face, tiles, {"center": 147.0, "long_body": False})
    moc = rig.encode()
    folder, files = assets(rig, moc, pages, source, face)
    return folder, files, rig


class Construction(unittest.TestCase):
    def test_projection_inverse_and_tilt(self):
        for tilt in (-0.26, 0.0, 0.37):
            f = Face(landmarks(tilt), 0.92, 0.88)
            np.testing.assert_allclose(f.points, f.lift(f.local), atol=1e-6)
            self.assertAlmostEqual(f.span, 60)
        with self.assertRaises(ValueError):
            Face(landmarks(0.89), 0.95, 0.9)

    def test_tiny_face(self):
        with self.assertRaises(ValueError):
            Face(landmarks() * 0.4, 0.95, 0.9)

    def test_animation_and_offline_cache(self):
        from PIL import Image
        from onepic.inputs import read_art

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            weights = Weights(folder, offline=True)
            with self.assertRaises(FileNotFoundError):
                weights.get("body")
            repo, _, path, _, _ = MODELS["face"]
            bogus = folder / (repo.split("/")[-1] + "-" + path.split("/")[-1])
            bogus.write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                weights.get("face")
            self.assertEqual(bogus.read_bytes(), b"wrong")
            a = Image.new("RGBA", (321, 452), (0, 0, 0, 0))
            a.save(folder / "transparent.png")
            with self.assertRaises(ValueError):
                read_art(folder / "transparent.png", weights)
            a.save(
                folder / "timeline.png", save_all=True, append_images=[Image.new("RGBA", a.size, "white")]
            )
            with self.assertRaisesRegex(ValueError, "still"):
                read_art(folder / "timeline.png", weights)

    def test_preserve_old_deliveries(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = fresh(Path(tmp), "one")
            write_new(first / "old", b"original")
            with self.assertRaises(FileExistsError):
                write_new(first / "old", b"replacement")
            self.assertNotEqual(first, fresh(Path(tmp), "one"))
            self.assertEqual((first / "old").read_bytes(), b"original")

    def test_underpaint_only_below_an_occluder(self):
        ids = np.zeros((48, 48), np.uint8)
        ids[4:44, 4:24] = 1
        ids[4:44, 24:44] = 2
        rgba = np.zeros((*ids.shape, 4), np.uint8)
        rgba[ids == 1] = [60, 110, 128, 255]
        rgba[ids == 2] = [199, 104, 137, 255]
        layer = extend(rgba, ids, 1, 6, "Torso", "Body")
        x, y, r, b = layer.box
        patch = np.zeros_like(rgba)
        patch[y:b, x:r] = layer.art
        self.assertTrue(180 <= layer.hidden <= 240)
        self.assertTrue((patch[ids == 0, 3] == 0).all())
        self.assertTrue((patch[ids == 1] == rgba[ids == 1]).all())
        self.assertEqual(patch[20, 26, 3], 255)
        self.assertNotEqual(patch[20, 26, 0], 199)

    def test_packing_and_gutters(self):
        tile = np.full((20, 20, 4), 255, np.uint8)
        parts = [Piece("A" + str(n), tile.copy(), (0, 0, 20, 20), "Test") for n in range(3)]
        self.assertEqual(len(pack(parts, side=32, gutter=4)), 3)
        self.assertEqual([p.atlas[0] for p in parts], [0, 1, 2])
        with self.assertRaises(ValueError):
            pack(parts, side=24, gutter=4)

    def test_prevents_folded_geometry(self):
        def flip(p, ParamX):
            p[:, 0] *= -1

        r = Rig(100, 100)
        r.param("ParamX")
        pts = grid((0, 0, 20, 20), 2, 2)
        with self.assertRaisesRegex(ValueError, "Folded"):
            r.mesh("Bad", None, ["ParamX"], pts, pts / 32, triangles(2, 2), 0, "Bad", flip)

    def test_release_is_only_source_files(self):
        files = release.payload()
        data = release.ARCHIVE.read_bytes()
        self.assertIn(release.verify(data, files), (ROOT / "README.md").read_text("utf-8"))
        self.assertEqual(set(files), set(release.MEMBERS))
        self.assertEqual(release.build(files), release.build(files))
        self.assertTrue(all(name.endswith((".md", ".yaml", ".py")) for name in files))


class RoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder, cls.files, cls.rig = fixture()
        cls.config = cls.folder + ".vtube.json"
        cls.moc = cls.folder + ".moc3"

    def trial(self, patch):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / (self.folder + ".zip")
            out.write_bytes(archive(self.folder, self.files | patch))
            return qa.audit(out)

    def test_reproducible(self):
        self.assertEqual(self.files[self.moc], self.rig.encode())
        self.assertEqual(archive(self.folder, self.files), archive(self.folder, self.files))
        info = self.trial({})
        self.assertEqual(info["status"], "ONEPIC_STATIC_OK")
        self.assertEqual(info["direct"] + info["physics"], len(self.rig.params))
        self.assertFalse(info["report_matched"])

    def test_forbid_idle_clip(self):
        with self.assertRaises(ValueError):
            self.trial({"playback.motion3.json": b"{}"})

    def test_no_wrong_sensor_or_double_driver(self):
        for problem in ("audio", "duplicate", "blink", "inactive"):
            c = json.loads(self.files[self.config])
            rule = c["ParameterSettings"][0]
            if problem == "audio":
                rule["Input"] = "VoiceVolume"
            elif problem == "duplicate":
                c["ParameterSettings"].append(dict(rule))
            elif problem == "blink":
                rule["UseBlinking"] = True
            else:
                rule["OutputRangeUpper"] = rule["OutputRangeLower"]
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                self.trial({self.config: dumps(c)})

    def test_physics_does_not_listen_to_speech(self):
        name = self.folder + ".physics3.json"
        phys = json.loads(self.files[name])
        phys["PhysicsSettings"][0]["Input"][0]["Source"]["Id"] = "ParamMouthOpenY"
        with self.assertRaisesRegex(ValueError, "物理來源"):
            self.trial({name: dumps(phys)})

    def test_missing_or_damaged_texture(self):
        texture = next(p for p in self.files if "texture_00" in p)
        with self.assertRaises(ValueError):
            self.trial({texture: self.files[texture][:-3]})

    def test_changed_moc_directory(self):
        raw = bytearray(self.files[self.moc])
        struct.pack_into("<I", raw, 64 + 48 * 4, 0xFFFFFF00)
        with self.assertRaisesRegex(ValueError, "區段"):
            self.trial({self.moc: bytes(raw)})

    def test_wrong_mask(self):
        raw = bytearray(self.files[self.moc])
        first = struct.unpack_from("<I", raw, 64 + 80 * 4)[0]
        struct.pack_into("<i", raw, first, 0)
        with self.assertRaisesRegex(ValueError, "虹膜"):
            self.trial({self.moc: bytes(raw)})

    def test_changed_model_identity(self):
        c = json.loads(self.files[self.config])
        c["ParameterSettings"][0]["Smoothing"] += 1
        with self.assertRaisesRegex(ValueError, "識別碼"):
            self.trial({self.config: dumps(c)})

    def test_unsafe_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bad.zip"
            with zipfile.ZipFile(out, "w") as z:
                z.writestr("../x.png", b"not an image")
            with self.assertRaises(ValueError):
                qa.audit(out)


@unittest.skipUnless(os.environ.get("ONEPIC_TEST_ROOT"), "no private delivery batch supplied")
class LiveDeliveries(unittest.TestCase):
    def test_real_exports(self):
        reports = list(Path(os.environ["ONEPIC_TEST_ROOT"]).rglob("report.json"))
        self.assertTrue(reports)
        for path in reports:
            with self.subTest(path=path):
                doc = json.loads(path.read_bytes())
                self.assertRegex(doc["package"], r"^OnePic-[0-9a-f]{12}\.zip$")
                result = qa.audit(path.parent / doc["package"], path, evidence=True)
                self.assertTrue(result["report_matched"] and result["evidence_matched"])
                if os.environ.get("ONEPIC_REQUIRE_VTS"):
                    self.assertEqual(doc["vts_session"]["status"], "NATIVE_LOAD_OK")


if __name__ == "__main__":
    unittest.main(verbosity=2)
