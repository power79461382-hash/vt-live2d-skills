"""One folder, one VTube Studio profile, no personal settings or playback tracks."""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile

import numpy as np
from PIL import Image

from . import VERSION
from .moc import require


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dumps(obj):
    return (json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")


def png(array):
    target = io.BytesIO()
    Image.fromarray(array).save(target, format="PNG", compress_level=6)
    return target.getvalue()


def settings(axes):
    # Source, destination, input limits, output limits, VTS smoothing.
    rules = [
        ("MouthOpen", "MouthOpenY", 0.014, 0.70, 0.0, 1.0, 2),
        ("MouthSmile", "MouthForm", 0.182, 0.882, -0.62, 0.93, 5),
        ("EyeOpenLeft", "EyeLOpen", 0.083, 0.562, 0.0, 1.0, 3),
        ("EyeOpenRight", "EyeROpen", 0.083, 0.562, 0.0, 1.0, 3),
        ("EyeRightX", "EyeBallX", -0.745, 0.745, 0.81, -0.81, 8),
        ("EyeRightY", "EyeBallY", -0.56, 0.756, -0.48, 0.648, 9),
        ("BrowLeftY", "BrowLY", 0.264, 0.736, -0.78, 0.78, 8),
        ("BrowRightY", "BrowRY", 0.264, 0.736, -0.78, 0.78, 8),
        ("FaceAngleX", "AngleX", -26.0, 26.0, -28.0, 28.0, 9),
        ("FaceAngleY", "AngleY", -22.0, 22.0, -25.0, 25.0, 10),
        ("FaceAngleZ", "AngleZ", -29.0, 29.0, -26.0, 26.0, 11),
        ("FacePositionX", "TrackShiftX", -2.37, 2.37, -1.0, 1.0, 14),
        ("FacePositionY", "TrackShiftY", -2.69, 2.69, -1.0, 1.0, 13),
        ("FaceAngleX", "BodyAngleX", -26.0, 26.0, -21.0, 21.0, 22),
        ("FaceAngleY", "BodyAngleY", -22.0, 22.0, -17.0, 17.0, 19),
        ("FaceAngleZ", "BodyAngleZ", -29.0, 29.0, -18.0, 18.0, 23),
    ]
    return [
        dict(
            Folder="",
            Name=name,
            Input=src,
            InputRangeLower=a,
            InputRangeUpper=b,
            OutputRangeLower=c,
            OutputRangeUpper=d,
            ClampInput=True,
            ClampOutput=True,
            UseBlinking=False,
            UseBreathing=False,
            OutputLive2D="Param" + name,
            Smoothing=smoothing,
            Minimized=False,
        )
        for src, name, a, b, c, d, smoothing in rules
        if "Param" + name in axes
    ]


def physics(axes):
    """Each damped pendulum has one writer and only reads tracked channels.

    Angle normalization is +/- one radian. X adds inertial lag; the sign of
    the angular source selects following motion versus counterbalance.
    """
    groups = []
    dictionary = []

    def spring(name, sources, scale, radius, delay, mobility, accel):
        if "Param" + name not in axes:
            return

        def param(pid):
            require("Param" + pid in axes, "Unknown physics parameter: " + pid)
            return dict(Target="Parameter", Id="Param" + pid)

        def norm(bound):
            return dict(Minimum=-bound, Default=0.0, Maximum=bound)

        pid = f"PhysicsSetting{len(groups) + 1}"
        inputs = [
            dict(Source=param(src), Weight=abs(weight), Type=kind, Reflect=weight < 0)
            for src, weight, kind in sources
        ]
        output = dict(
            Destination=param(name), VertexIndex=1, Scale=scale, Weight=100, Type="Angle", Reflect=False
        )
        pivot = dict(Position=dict(X=0.0, Y=0.0), Mobility=1.0, Delay=1.0, Acceleration=1.0, Radius=0.0)
        bob = dict(
            Position=dict(X=0.0, Y=radius),
            Mobility=mobility,
            Delay=delay,
            Acceleration=accel,
            Radius=radius,
        )
        groups.append(
            dict(
                Id=pid,
                Input=inputs,
                Output=[output],
                Vertices=[pivot, bob],
                Normalization=dict(Position=norm(2.16), Angle=norm(57.29578)),
            )
        )
        dictionary.append(dict(Id=pid, Name=name))

    spring(
        "WeightX",
        [
            ("TrackShiftX", 46, "Angle"),
            ("BodyAngleX", 29, "Angle"),
            ("BodyAngleZ", 25, "Angle"),
            ("TrackShiftX", 40, "X"),
        ],
        0.99,
        15.0,
        0.76,
        0.72,
        1.23,
    )
    spring(
        "FabricX",
        [
            ("BodyAngleX", -47, "Angle"),
            ("BodyAngleZ", -33, "Angle"),
            ("TrackShiftX", -20, "Angle"),
            ("TrackShiftX", 65, "X"),
        ],
        1.09,
        11.0,
        0.79,
        0.72,
        1.57,
    )
    spring(
        "FabricY",
        [("AngleY", -58, "Angle"), ("TrackShiftY", -42, "Angle"), ("TrackShiftY", 72, "X")],
        0.91,
        10.0,
        0.83,
        0.74,
        1.73,
    )
    spring(
        "HairWave",
        [
            ("AngleZ", -49, "Angle"),
            ("AngleX", -31, "Angle"),
            ("TrackShiftX", -20, "Angle"),
            ("TrackShiftX", 74, "X"),
        ],
        1.12,
        17.0,
        0.71,
        0.81,
        1.24,
    )
    spring(
        "HairFloat",
        [
            ("AngleY", 41, "Angle"),
            ("BodyAngleY", 23, "Angle"),
            ("TrackShiftY", 36, "Angle"),
            ("TrackShiftY", -55, "X"),
        ],
        0.89,
        13.0,
        0.77,
        0.77,
        1.21,
    )
    spring(
        "FringeX",
        [("AngleZ", -55, "Angle"), ("AngleX", -45, "Angle"), ("TrackShiftX", 43, "X")],
        0.78,
        9.0,
        0.89,
        0.72,
        1.55,
    )
    spring(
        "HemX",
        [
            ("TrackShiftX", -45, "Angle"),
            ("BodyAngleZ", -32, "Angle"),
            ("BodyAngleX", -23, "Angle"),
            ("TrackShiftX", 69, "X"),
        ],
        1.06,
        19.0,
        0.69,
        0.78,
        1.08,
    )
    spring(
        "HemY",
        [("BodyAngleY", 58, "Angle"), ("TrackShiftY", 42, "Angle"), ("TrackShiftY", -59, "X")],
        0.89,
        17.0,
        0.71,
        0.72,
        1.06,
    )
    spring(
        "SleeveX",
        [
            ("BodyAngleZ", -42, "Angle"),
            ("BodyAngleX", -31, "Angle"),
            ("TrackShiftX", -27, "Angle"),
            ("TrackShiftX", 70, "X"),
        ],
        1.04,
        14.0,
        0.79,
        0.71,
        1.29,
    )
    count = len(groups)
    meta = dict(
        PhysicsSettingCount=count,
        TotalInputCount=sum(len(g["Input"]) for g in groups),
        TotalOutputCount=count,
        VertexCount=2 * count,
        Fps=60,
        EffectiveForces=dict(Gravity=dict(X=0, Y=-1), Wind=dict(X=0, Y=0)),
        PhysicsDictionary=dictionary,
    )
    return dict(Version=3, Meta=meta, PhysicsSettings=groups)


def profile(folder, uid, direct):
    return dict(
        Version=1,
        Name=folder,
        ModelID=uid,
        ModelFolder=folder,
        FileReferences=dict(
            Icon="icon.png",
            Model=folder + ".model3.json",
            IdleAnimation="",
            IdleAnimationWhenTrackingLost="",
        ),
        SavedModelPosition=dict(
            Position=dict(x=0.0, y=0.0, z=0.0),
            Rotation=dict(x=0.0, y=0.0, z=0.0, w=1.0),
            Scale=dict(x=0.41, y=0.41, z=1.0),
        ),
        ModelPositionMovement=dict(Use=False, X=0, Y=0, Z=0, SmoothingX=20, SmoothingY=20, SmoothingZ=20),
        PhysicsSettings=dict(
            Use=True,
            UseLegacyPhysics=False,
            Live2DPhysicsFPS=3,
            PhysicsStrength=50,
            WindStrength=0,
            DraggingPhysicsStrength=0,
        ),
        GeneralSettings=dict(
            ModelVolume=90,
            TimeUntilTrackingLostIdleAnimation=0.0,
            WorkshopSharingForbidden=True,
            EnableExpressionSaving=False,
        ),
        ParameterSettings=direct,
        Hotkeys=[],
        SavedActiveExpressions=[],
        HotkeySettings=dict(
            UseOnScreenHotkeys=False,
            UseKeyboardHotkeys=False,
            SendOnScreenHotkeysToPC=False,
            OnScreenHotkeyAlpha=75,
        ),
        ParameterCustomization=dict(ParametersExcludedFromVNetSmoothing=[], SoundTriggers=[]),
        PhysicsCustomizationSettings=dict(
            PhysicsMultipliersPerPhysicsGroup=[],
            WindMultipliersPerPhysicsGroup=[],
            DraggingPhysicsMultipliersPerPhysicsGroup=[],
        ),
    )


def icon(rgba, face):
    center = face.center - face.v * (0.119 * face.span)
    size = max(88, int(round(3.8 * face.span)))
    left, t = np.rint(center - size / 2).astype(int)
    img = Image.fromarray(rgba).crop((left, t, left + size, t + size))
    return png(np.asarray(img.resize((512, 512), Image.Resampling.LANCZOS)))


def assets(rig, moc, pages, rgba, face):
    direct = settings(rig.params)
    phys = physics(rig.params)
    writers = [item["OutputLive2D"] for item in direct]
    writers += [item["Output"][0]["Destination"]["Id"] for item in phys["PhysicsSettings"]]
    require(sorted(writers) == sorted(rig.params), "Unwired or multiply driven parameter")
    images = [png(page) for page in pages]
    identity = dumps([VERSION, digest(moc), [digest(p) for p in images], profile("", "", direct), phys])
    uid = digest(identity)[:32]
    folder = "OnePic-" + uid[:12]
    vt = profile(folder, uid, direct)
    refs = dict(
        Moc=folder + ".moc3",
        Textures=[f"{folder}.2048/texture_{i:02}.png" for i in range(len(images))],
        Physics=folder + ".physics3.json",
        DisplayInfo=folder + ".cdi3.json",
    )
    groups = [
        dict(Target="Parameter", Name="EyeBlink", Ids=["ParamEyeLOpen", "ParamEyeROpen"]),
        dict(Target="Parameter", Name="LipSync", Ids=["ParamMouthOpenY"]),
    ]
    display = dict(
        Version=3,
        ParameterGroups=[],
        Parameters=[
            dict(Id=n, GroupId="", Name=re.sub(r"([a-z])([A-Z])", r"\1 \2", n[5:])) for n in rig.params
        ],
        Parts=[dict(Id="Part" + name, Name=name) for name in dict.fromkeys(s.part for s in rig.meshes)],
    )
    files = {
        "icon.png": icon(rgba, face),
        refs["Moc"]: moc,
        refs["Physics"]: dumps(phys),
        refs["DisplayInfo"]: dumps(display),
        folder + ".vtube.json": dumps(vt),
        folder + ".model3.json": dumps(dict(Version=3, FileReferences=refs, Groups=groups)),
    }
    files.update(zip(refs["Textures"], images, strict=True))
    return folder, files


def archive(folder, files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            slot = zipfile.ZipInfo(folder + "/" + name, date_time=(2025, 1, 1, 0, 0, 0))
            slot.create_system = 3
            slot.external_attr = 0o100644 << 16
            z.writestr(
                slot,
                data,
                compress_type=zipfile.ZIP_STORED if name.endswith(".png") else zipfile.ZIP_DEFLATED,
            )
    raw = buffer.getvalue()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(
            len(z.namelist()) == len(files)
            and all(z.read(folder + "/" + name) == value for name, value in files.items()),
            "Archive mismatch",
        )
    return raw
