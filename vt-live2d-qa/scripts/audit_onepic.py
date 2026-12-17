"""Offline, read-only OnePic-1 audit. No extraction, DLL loading or app launch.

This intentionally recognizes the small writer subset, not general Cubism files.
A pass is not an endorsement of an untrusted binary, or a camera/visual test.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys

from audit_vts import ERRORS, need, package, parse, profile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    result = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def layout(raw, textures):
    need(1984 < len(raw) < 128 * 1024**2 and raw[:6] == b"MOC3\x03\0", "不是 OnePic 4.00 MOC3。")
    offsets = struct.unpack_from("<102I", raw, 64) + (len(raw) - 64,)
    need(
        offsets[0] == 1984
        and all(a <= b and not a % 64 for a, b in zip(offsets, offsets[1:]))
        and raw[-64:] == bytes(64),
        "MOC3 區段表或尾端錯誤。",
    )

    def table(n, count, typ="i"):
        size = struct.calcsize("<" + typ)
        need(
            0 <= count <= 4000000 and offsets[n + 1] - offsets[n] == (count * size + 63) // 64 * 64,
            f"MOC3 區段 {n} 大小錯誤。",
        )
        return struct.unpack_from(f"<{count}{typ}", raw, offsets[n])

    def ids(n, count):
        need(offsets[n + 1] - offsets[n] == count * 64, "MOC3 識別碼區大小不符。")
        result = []
        for index in range(count):
            start = offsets[n] + index * 64
            field = raw[start : start + 64]
            name = field.rstrip(b"\0").decode("ascii")
            need(
                re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,62}", name) and name not in result,
                "MOC3 識別碼不合法或重複。",
            )
            result.append(name)
        return result

    def partition(start, lengths):
        pointer = 0
        for where, length in zip(start, lengths):
            need(where == pointer and length >= 0, "MOC3 區段重疊或越界。")
            pointer += length
        return pointer

    count = table(0, 23, "I")
    parts, deformers, warps, rotations, meshes, params = count[:6]
    need(
        1 <= parts <= meshes <= 80
        and 0 < deformers == warps <= 32
        and rotations == 0
        and 12 <= params <= 64
        and count[6] == parts
        and count[8] == 0
        and count[18:20] == (1, meshes)
        and count[20:] == (0, 0, 0),
        "MOC3 計數器不符合輸出規格。",
    )
    canvas = struct.unpack_from("<5fB", raw, offsets[1])
    need(all(math.isfinite(n) and 0 < n <= 2048 for n in canvas[:5]) and canvas[5] == 0, "畫布資訊不符。")
    part_names, warp_names, names, axes = ids(3, parts), ids(11, warps), ids(33, meshes), ids(50, params)
    need(
        len(set(part_names + warp_names + names + axes)) == parts + warps + meshes + params,
        "MOC3 識別碼衝突。",
    )
    required = [
        "Complexion",
        "Torso",
        "EyeR",
        "EyeL",
        "LashR",
        "LashL",
        "ApertureR",
        "ApertureL",
        "IrisR",
        "IrisL",
        "LipRest",
        "LipInside",
        "LipTeeth",
    ]
    need(set(required) <= set(names) and "Fringe" in names, "缺必要的獨立臉部、軀幹或頭髮網格。")
    need(all(0 <= p < parts for p in table(39, meshes)), "Part 索引錯誤。")
    pages = table(41, meshes)
    need(set(pages) == set(range(textures)), "MOC3 貼圖頁與 ZIP 不同。")
    kn = table(76, params)
    need(
        all(2 <= size <= 16 for size in kn) and partition(table(75, params), kn) == count[14],
        "參數節點數錯誤。",
    )
    knots = table(77, count[14], "f")
    limits = dict(zip(axes, zip(table(52, params, "f"), table(51, params, "f"), table(53, params, "f"))))
    start = 0
    for name, n in zip(axes, kn):
        low, high, default = limits[name]
        seq = knots[start : start + n]
        need(
            -60 <= low < high <= 60
            and default in seq
            and seq[0] == low
            and seq[-1] == high
            and all(a < b for a, b in zip(seq, seq[1:])),
            "失效參數：" + name,
        )
        start += n

    bands = count[12]
    need(1 <= bands <= 120, "參數組數錯誤。")
    lengths = table(74, bands)
    begin = table(73, bands)
    need(partition(begin, lengths) == count[11] and max(lengths) <= 4, "參數組區間錯誤。")
    refs = table(72, count[11])
    need(set(refs) == set(range(params)), "未綁定或越界的參數。")
    blocks = [refs[k : k + n] for k, n in zip(begin, lengths)]
    wb, mb = table(19, warps), table(34, meshes)
    need(table(12, warps) == wb and set(wb + mb) <= set(range(bands)), "變形器參數索引錯誤。")
    key_counts = table(21, warps) + table(36, meshes)
    for index, n in zip(wb + mb, key_counts):
        need(n == math.prod(kn[k] for k in blocks[index]), "關鍵形數量不符。")
    wkeys, mkeys = count[7], count[9]
    need(
        partition(table(20, warps), key_counts[:warps]) == wkeys
        and partition(table(35, meshes), key_counts[warps:]) == mkeys
        and all(0 <= a <= 1 for a in table(59, wkeys, "f") + table(68, mkeys, "f")),
        "關鍵形範圍錯誤。",
    )
    wp = table(16, warps)
    need(all(-1 <= p < j for j, p in enumerate(wp)), "變形器父節點循環或越界。")
    reached = set()
    for p in table(40, meshes):
        need(0 <= p < warps, "網格父節點錯誤。")
        while p >= 0:
            reached.add(p)
            p = wp[p]
    need(reached == set(range(warps)), "存在孤立變形器。")
    driven = {name: {axes[n] for n in blocks[b]} for name, b in zip(names, mb)}
    for side in "RL":
        need(
            "ParamEye" + side + "Open" in driven["Eye" + side]
            and {"ParamEyeBallX", "ParamEyeBallY"} <= driven["Iris" + side],
            "眼皮或視線未綁定。",
        )
    need({"ParamMouthOpenY", "ParamMouthForm"} <= driven["LipInside"], "口型未綁定。")
    nv, ni = table(43, meshes), table(46, meshes)
    need(
        all(3 <= n <= 32767 for n in nv)
        and all(3 <= n <= 220000 and n % 3 == 0 for n in ni)
        and partition(table(44, meshes), [2 * n for n in nv]) == count[15]
        and partition(table(45, meshes), ni) == count[16],
        "網格頂點數或索引數失配。",
    )
    need(all(0 <= x <= 1 for x in table(78, count[15], "f")), "UV 越界。")
    indices = table(79, count[16], "H")
    for pos, n, points in zip(table(45, meshes), ni, nv):
        need(max(indices[pos : pos + n]) < points, "三角形索引越界。")
    grid = table(22, warps)
    need(
        all(
            g == (c + 1) * (r + 1) and 1 <= r <= 106 and 1 <= c <= 106
            for g, c, r in zip(grid, table(24, warps), table(23, warps))
        ),
        "變形網格錯誤。",
    )
    sizes = [2 * v for v, n in zip(grid + nv, key_counts) for _ in range(n)]
    need(
        partition(table(60, wkeys) + table(70, mkeys), sizes) == count[10]
        and all(math.isfinite(x) and abs(x) <= 20 for x in table(71, count[10], "f")),
        "頂點數據異常。",
    )
    clip = table(80, count[17])
    lengths = table(48, meshes)
    starts = table(47, meshes)
    need(
        sum(lengths) == len(clip) == 2
        and min(lengths) == 0
        and max(lengths) == 1
        and all(k == (sum(lengths[:i]) if lengths[i] else 0) for i, k in enumerate(starts)),
        "遮罩數異常。",
    )
    for i, (name, pos, size) in enumerate(zip(names, starts, lengths)):
        if name in ("IrisR", "IrisL"):
            need(
                size == 1 and 0 <= clip[pos] < i and names[clip[pos]] == "Aperture" + name[-1],
                "虹膜使用錯誤遮罩。",
            )
        else:
            need(size == 0, "多餘遮罩。")
    return dict(
        params=limits, meshes=meshes, names=names, warps=warps, parts=part_names, triangles=sum(ni) // 3
    )


INPUTS = {
    "MouthOpenY": "MouthOpen",
    "MouthForm": "MouthSmile",
    "EyeROpen": "EyeOpenRight",
    "EyeLOpen": "EyeOpenLeft",
    "EyeBallX": "EyeRightX",
    "EyeBallY": "EyeRightY",
    "BrowRY": "BrowRightY",
    "BrowLY": "BrowLeftY",
    "AngleX": "FaceAngleX",
    "AngleY": "FaceAngleY",
    "AngleZ": "FaceAngleZ",
    "TrackShiftX": "FacePositionX",
    "TrackShiftY": "FacePositionY",
    "BodyAngleX": "FaceAngleX",
    "BodyAngleY": "FaceAngleY",
    "BodyAngleZ": "FaceAngleZ",
}
SPRINGS = {"WeightX", "FabricX", "FabricY", "HairWave", "HairFloat", "FringeX", "HemX", "HemY", "SleeveX"}


def wiring(cfg, phys, limits):
    direct = set()
    for rule in cfg["ParameterSettings"]:
        k = rule["OutputLive2D"]
        need(
            k in limits and k.startswith("Param") and k not in direct and INPUTS[k[5:]] == rule["Input"],
            "輸入來源錯誤或重複：" + k,
        )
        a, b = rule["InputRangeLower"], rule["InputRangeUpper"]
        lo, hi = rule["OutputRangeLower"], rule["OutputRangeUpper"]
        x, y, _ = limits[k]
        need(
            -60 <= a < b <= 60
            and x <= min(lo, hi) < max(lo, hi) <= y
            and 0 <= rule["Smoothing"] <= 40
            and rule["ClampInput"] is True
            and rule["ClampOutput"] is True
            and rule["UseBlinking"] is False
            and rule["UseBreathing"] is False,
            "輸入範圍或覆寫異常：" + k,
        )
        if k in ("ParamMouthOpenY", "ParamEyeLOpen", "ParamEyeROpen"):
            need(0 <= a < 0.2 and 0.35 < b <= 1 and (lo, hi) == (0, 1), "眼口校正值異常：" + k)
        direct.add(k)
    need({"Param" + n for n in INPUTS if not n.startswith("Brow")} <= direct, "缺必要面捕參數。")
    body = {k for k in direct if INPUTS[k[5:]].startswith("Face")}
    springs, n_in, n_pts = set(), 0, 0
    groups, meta = phys["PhysicsSettings"], phys["Meta"]
    need(
        phys["Version"] == 3
        and [g["Id"] for g in groups] == [g["Id"] for g in meta["PhysicsDictionary"]]
        and len({g["Id"] for g in groups}) == len(groups) == meta["PhysicsSettingCount"]
        and meta["Fps"] == 60,
        "物理群組或取樣率異常。",
    )
    for g in groups:
        n_in += len(g["Input"])
        n_pts += len(g["Vertices"])
        need(g["Input"] and len(g["Output"]) == 1 and len(g["Vertices"]) == 2, "非單擺群組。")
        for item in g["Input"]:
            need(
                item["Source"]["Target"] == "Parameter"
                and item["Source"]["Id"] in body
                and item["Type"] in ("X", "Angle")
                and 0 < item["Weight"] <= 100,
                "物理來源不正確。",
            )
        item = g["Output"][0]
        k = item["Destination"]["Id"]
        need(
            item["Destination"]["Target"] == "Parameter"
            and k in limits
            and k.startswith("Param")
            and k[5:] in SPRINGS
            and k not in springs
            and item["VertexIndex"] == 1
            and item["Type"] == "Angle"
            and item["Weight"] == 100
            and 0 < item["Scale"] < 4,
            "物理輸出異常：" + k,
        )
        bob = g["Vertices"][1]
        need(
            0 < bob["Delay"] <= 1
            and 0 < bob["Mobility"] < 1
            and 0 < bob["Radius"] < 100
            and 0 < bob["Acceleration"] < 8,
            "無效擺錘。",
        )
        springs.add(k)
    need(
        (n_in, len(springs), n_pts)
        == (meta["TotalInputCount"], meta["TotalOutputCount"], meta["VertexCount"])
        and direct | springs == set(limits)
        and direct.isdisjoint(springs)
        and {"ParamWeightX", "ParamFabricX", "ParamFabricY", "ParamHairWave", "ParamHairFloat"} <= springs,
        "未接線參數、重複輸出或物理統計不符。",
    )
    return len(direct), len(springs)


def verify_evidence(report, record, shape):
    expected = {
        "design/parts.json",
        "design/underpaint.png",
        "design/material-ids.png",
        "review/edges.png",
        "review/body.png",
        "review/expressions.png",
    }
    expected.update("design/layers/" + name + ".png" for name in shape["names"])
    hashes = record["evidence"]
    motion = record["qa"]["motion"]
    if motion is not None:
        expected.update(("review/motion.mp4", "review/motion.json"))
        need(
            motion["frames"] == 192
            and motion["fps"] == 30
            and hashes["review/motion.mp4"] == motion["sha256"]
            and hashes["review/motion.json"] == motion["timeline_sha256"],
            "預覽影片記錄不符。",
        )
    need(set(hashes) == expected, "拆件或預覽清單不符。")
    parent = report.resolve().parent
    for name in sorted(expected):
        item = parent / name
        need(
            item.resolve() == item
            and item.is_file()
            and item.stat().st_size <= 512 * 1024**2
            and file_hash(item) == hashes[name],
            "證據雜湊錯誤：" + name,
        )


def audit(path, report=None, original=None, evidence=False):
    contents = package(path)
    cfg, phys, display, info = profile(contents, False)
    folder = info["folder"]
    need(
        re.fullmatch("OnePic-[0-9a-f]{12}", folder)
        and cfg["Version"] == 1
        and cfg["ModelFolder"] == folder == cfg["Name"]
        and cfg["ModelID"].startswith(folder[7:])
        and re.fullmatch("[0-9a-f]{32}", cfg["ModelID"]),
        "目錄、設定與識別碼不同。",
    )
    files = {k[len(folder) + 1 :]: data for k, data in contents.items() if k.startswith(folder + "/")}
    n = len(info["textures"])
    need(1 <= n <= 8, "圖集數異常。")
    tex = [f"{folder}.2048/texture_{i:02}.png" for i in range(n)]
    expected = {
        "icon.png",
        *(folder + s for s in (".moc3", ".model3.json", ".vtube.json", ".physics3.json", ".cdi3.json")),
        *tex,
    }
    need(set(files) == expected and len(contents) == len(files), "缺檔或多餘內容。")
    for k in ["icon.png"] + tex:
        side = 512 if k == "icon.png" else 2048
        need(
            struct.unpack_from(">IIBB", files[k], 16) == (side, side, 8, 6), "PNG 必須是預期尺寸的 RGBA8。"
        )
    model = parse(files[folder + ".model3.json"])
    need(
        model["Version"] == 3
        and model["FileReferences"]
        == dict(
            Moc=folder + ".moc3",
            Physics=folder + ".physics3.json",
            DisplayInfo=folder + ".cdi3.json",
            Textures=tex,
        ),
        "資產參照錯誤或有動作覆寫。",
    )
    need(
        cfg["FileReferences"]
        == dict(
            Model=folder + ".model3.json",
            Icon="icon.png",
            IdleAnimation="",
            IdleAnimationWhenTrackingLost="",
        )
        and not cfg["Hotkeys"]
        and not cfg["SavedActiveExpressions"]
        and not cfg["ParameterCustomization"]["SoundTriggers"]
        and not cfg["ModelPositionMovement"]["Use"]
        and cfg["PhysicsSettings"]["Use"]
        and cfg["PhysicsSettings"]["PhysicsStrength"] == 50
        and not cfg["PhysicsSettings"]["WindStrength"]
        and not any(cfg["PhysicsCustomizationSettings"].values()),
        "不應啟用待機、熱鍵、整體平移或物理覆寫。",
    )
    need(
        model["Groups"]
        == [
            dict(Target="Parameter", Name="EyeBlink", Ids=["ParamEyeLOpen", "ParamEyeROpen"]),
            dict(Target="Parameter", Name="LipSync", Ids=["ParamMouthOpenY"]),
        ],
        "眼口群組錯誤。",
    )
    shape = layout(files[folder + ".moc3"], n)
    limits = shape["params"]
    need(
        display["Version"] == 3
        and [p["Id"] for p in display["Parameters"]] == list(limits)
        and [p["Id"] for p in display["Parts"]] == shape["parts"],
        "顯示參數表與 MOC3 不符。",
    )
    direct, physics = wiring(cfg, phys, limits)
    # Check the reproducible model identity even without the local report.
    # This binds geometry, artwork, tracking settings and physics, not authorship.
    clean = dict(
        cfg,
        Name="",
        ModelID="",
        ModelFolder="",
        FileReferences=dict(cfg["FileReferences"], Model=".model3.json"),
    )
    record = ["1.0", sha(files[folder + ".moc3"]), [sha(files[k]) for k in tex], clean, phys]
    canonical = (json.dumps(record, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
    need(sha(canonical)[:32] == cfg["ModelID"], "模型內容與 OnePic 識別碼不符。")
    sha_zip = file_hash(path)
    if report:
        record = parse(report.read_bytes())
        need(
            record["schema"] == "onepic-1"
            and record["status"] == "CORE_AND_PREVIEW_OK"
            and record["package"] == path.name
            and record["sha256"] == sha_zip
            and record["assets"] == {k: sha(data) for k, data in files.items()}
            and record["axes"] == {k: list(v) for k, v in limits.items()}
            and record["warps"] == shape["warps"]
            and record["meshes"] == shape["meshes"],
            "報告與模型或 ZIP 雜湊不同。",
        )
        geo, im = record["qa"]["geometry"], record["qa"]["image"]
        need(
            geo["poses"] >= 200
            and geo["min_area_ratio"] > 0
            and geo["triangles"] == shape["triangles"]
            and im["rest_fg_mae"] < 0.55
            and im["rest_iou"] > 0.997
            and record["fill_pixels"] > 0
            and im["seams"]["tests"] == 24
            and im["seams"]["inner_holes_px"] == 0,
            "報告未通過動作或重合度要求。",
        )
        session = record["vts_session"]
        if session != "not_run":
            need(
                session["status"] == "NATIVE_LOAD_OK"
                and session["exit_code"] == 0
                and session["model"] == folder
                and session["parameters"] == len(limits)
                and session["physics"] == physics
                and session["direct"] == direct
                and session["files"] == len(files)
                and session["camera"] == "not_tested",
                "實機測試記錄不符。",
            )
        if evidence:
            verify_evidence(report, record, shape)
        if original:
            need(file_hash(original) == record["source_sha256"], "來源立繪 SHA-256 不同。")
    else:
        need(not original and not evidence, "比對來源或預覽需加 --report。")
    return dict(
        status="ONEPIC_STATIC_OK",
        model=folder,
        sha256=sha_zip,
        meshes=shape["meshes"],
        warps=shape["warps"],
        textures=n,
        triangles=shape["triangles"],
        direct=direct,
        physics=physics,
        report_matched=bool(report),
        source_matched=bool(original),
        evidence_matched=evidence,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("zip", type=Path)
    p.add_argument("--report", type=Path)
    p.add_argument("--source", type=Path)
    p.add_argument(
        "--evidence", action="store_true", help="also match all layer and review files beside report"
    )
    a = p.parse_args()
    try:
        print(json.dumps(audit(a.zip, a.report, a.source, a.evidence), ensure_ascii=False))
    except ERRORS + (struct.error, RecursionError) as e:
        print("ONEPIC_STATIC_FAIL:", str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
