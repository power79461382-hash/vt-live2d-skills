"""Inspect a VTS ZIP without extracting it or executing model code (Python 3.8+).
Default: the VT face-only family. --layout-only: one VTS profile, asset links only.
No claim about live tracking, deformation, motion quality or CMO/MOC equivalence.
"""
import argparse
import binascii
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import zipfile
import zlib

LIMIT = 512 * 1024 * 1024
# Regression contract for the v033–035 family; not a generic VTS schema.
DIRECT = {
    "MouthOpen": "MouthOpenY JawOpen MouthFunnel",
    "MouthSmile": "MouthForm MouthPuckerWiden EyeLSmile EyeRSmile BrowLX BrowRX Cheek",
    "FacePositionX": "TrackShiftX", "FacePositionY": "TrackShiftY",
    "FaceAngleX": "AngleX", "FaceAngleY": "AngleY", "FaceAngleZ": "AngleZ",
    "EyeOpenLeft": "EyeLOpen EyeLWide", "EyeOpenRight": "EyeROpen EyeRWide",
    "EyeRightX": "EyeBallX", "EyeRightY": "EyeBallY",
    "BrowLeftY": "BrowLY BrowLForm", "BrowRightY": "BrowRY BrowRForm",
    "Brows": "BrowLAngle BrowRAngle",
}
INPUTS = {"Param" + out: src for src, names in DIRECT.items() for out in names.split()}
H = {"FacePositionX", "FaceAngleX", "FaceAngleZ"}
V = {"FacePositionY", "FaceAngleY"}
SECONDARY = [
    (H, "FullBodyWeight BodyAngleX BodyAngleZ BodySwayX HipSwayX ShoulderZ ArmRSway ForearmRSway "
        "ArmLSway ForearmLSway PendantArcV013 PendantSwing2 SkirtFrontLag SkirtBackLag HairFringe "
        "HairFringe2 HeadBowX SkirtHemX1 SkirtHemX2 SkirtHemX3 SleeveLX1 SleeveLX2 SleeveRX1 "
        "SleeveRX2 ChestX ChestBowX WaistBowX SkirtFrontSway SkirtBackSway ChestPendant"),
    (V, "BodyAngleY ShoulderY HairBackY HairFrontY HairFringeY HeadBowY HeadRibbonY PendantY "
        "SkirtHemY SleeveLY SleeveRY ChestY ChestBowY WaistBowY HairFrontY2 HairBackY2"),
    (H | V, "ArmRHang ArmLHang WristRightRoll WristLeftRoll FingerLagR FingerLagL"),
    (H | {"FaceAngleY"}, "HairFront HairSide HairSide2 HairSide3 HairBack HeadChain1 HeadChain2 "
                         "HeadChain3 HairFront2 HairFront3 HairFront4 HairBack2 HairBack3 HairBack4"),
    ({"FaceAngleZ"}, "HairBackZ"),
    ({"EyeOpenLeft","EyeRightX"}, "CatchlightL"), ({"EyeOpenRight","EyeRightX"}, "CatchlightR"),
    ({"EyeOpenLeft"}, "IrisPulseL"), ({"EyeOpenRight"}, "IrisPulseR"),
    ({"EyeOpenLeft","MouthSmile"}, "LashL"), ({"EyeOpenRight","MouthSmile"}, "LashR"),
    ({"BrowLeftY"}, "BrowLY2 BrowLY3"), ({"BrowRightY"}, "BrowRY2 BrowRY3"),
    ({"MouthOpen","MouthSmile"}, "MouthWiggleY"), ({"MouthSmile"}, "MouthWiggleX"),
]
MUTED = {"Param"+k for k in ("ArmLeftLift ArmLeftReach ArmRightLift ArmRightReach ArmRightThank "
         "Breath CheekPuffC HandLeftOpen HandRightOpen MouthVowelA MouthVowelE MouthVowelI MouthX PresentPalm").split()}
ERRORS = (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError,
          zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, EOFError)


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest().upper()


def safe(name):
    need(isinstance(name, str) and name and "\\" not in name and ":" not in name
         and not any(ord(c) < 32 for c in name), f"不安全的 ZIP 路徑：{name!r}")
    need(all(p and p not in (".", "..") and p == p.rstrip(". ") for p in name.split("/")),
         "非正規 ZIP 路徑：" + name)
    need(not any(c in name for c in '<>"|?*') and not any(
        re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", p.split(".")[0], re.I)
        for p in name.split("/")), "Windows 無法正常載入此成員：" + name)
    return name


def parse(raw):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            need(k not in out, "JSON 鍵重複：" + k)
            out[k] = v
        return out
    def reject(word):
        raise ValueError("JSON 非有限數值：" + word)
    def number(word):
        x = float(word)
        return x if math.isfinite(x) else reject(word)
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=reject, parse_float=number)


def package(path):
    need(path.is_file() and 0 < path.stat().st_size <= LIMIT, "ZIP 不存在或超過 512 MiB：" + str(path))
    files = {}
    names = set()
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        need(len(infos) <= 4096 and sum(i.file_size for i in infos) <= LIMIT,
             "超出此輕量檢查器的成員數量或解壓大小上限。")
        for i in infos:
            name = safe(i.filename[:-1] if i.is_dir() else i.filename)
            need(i.orig_filename == i.filename and not i.flag_bits & 1 and (i.external_attr >> 28) != 10,
                 "非一般 ZIP 成員：" + name)
            need(name.casefold() not in names, "ZIP 成員同名或大小寫衝突：" + name)
            names.add(name.casefold())
            if not i.is_dir():
                files[name] = z.read(i)  # CRC verification by zipfile
    paths = {n.casefold() for n in files}
    for n in names:
        parts = n.split("/")
        need(not any("/".join(parts[:i]) in paths for i in range(1,len(parts))), "檔案與目錄衝突：" + n)
    return files


def png(data, name):
    """Check container and chunk CRCs; no image is decoded or edited."""
    need(data.startswith(b"\x89PNG\r\n\x1a\n"), "非 PNG：" + name)
    have_pixels = False
    pos = 8
    while pos + 12 <= len(data):
        size = int.from_bytes(data[pos:pos+4], "big")
        kind = data[pos+4:pos+8]
        end = pos+8+size
        need(end + 4 <= len(data) and binascii.crc32(memoryview(data)[pos+4:end])
             == int.from_bytes(data[end:end+4], "big"), "PNG 損壞：" + name)
        if pos == 8:
            need(kind == b"IHDR" and size == 13 and int.from_bytes(data[pos+8:pos+12],"big")
                 and int.from_bytes(data[pos+12:pos+16],"big"), "PNG 尺寸標頭錯誤：" + name)
        if kind == b"IDAT" and size:
            have_pixels = True
        if kind == b"IEND":
            need(have_pixels and not size and end+4 == len(data), "PNG 內容或結尾錯誤：" + name)
            return
        pos = end+4
    raise ValueError("PNG 未完整結束：" + name)


def profile(files, strict):
    names = [n for n in files if n.endswith(".vtube.json")]
    need(len(names) == 1, "只處理單一 .vtube.json；多設定包要分別查證。")
    name = names[0]
    folder = name.rpartition("/")[0]
    prefix = folder + "/" if folder else ""
    paths = {name}
    def ref(leaf, suffix):
        key = prefix + safe(leaf)
        need(key in files and key.endswith(suffix), "參照缺失或副檔名不符：" + key)
        paths.add(key)
        if suffix == ".png":
            png(files[key], key)
        return files[key]
    cfg = parse(files[name])
    refs = cfg["FileReferences"]
    model = parse(ref(refs["Model"], ".model3.json"))
    if refs.get("Icon"):
        ref(refs["Icon"], ".png")
    prefix += refs["Model"].rpartition("/")[0] + "/" if "/" in refs["Model"] else ""
    assets = model["FileReferences"]
    moc = ref(assets["Moc"], ".moc3")
    need(moc.startswith(b"MOC3"), "MOC3 標頭錯誤。")
    tex = [ref(n, ".png") for n in assets["Textures"]]
    need(tex, "沒有貼圖。")
    physics = parse(ref(assets["Physics"], ".physics3.json")) if assets.get("Physics") else None
    display = parse(ref(assets["DisplayInfo"], ".cdi3.json")) if assets.get("DisplayInfo") else None
    if strict:
        need(re.fullmatch(r"VT-fullbody-v[0-9]{3,5}", folder) and name == prefix + folder + ".vtube.json"
             and cfg["ModelFolder"] == folder, "VT 家族包應僅有一層同版模型目錄與設定；其他角色用 --layout-only。")
        need(physics and display and refs.get("Icon"), "缺物理、參數表或圖示。")
        for key, suffix in (("Moc", ".moc3"), ("Physics", ".physics3.json"), ("DisplayInfo", ".cdi3.json")):
            need(assets[key] == folder + suffix, "跨版參照：" + key)
        need(refs["Model"] == folder + ".model3.json" and cfg["Name"].startswith(folder.rsplit("-", 1)[-1] + " "),
             "顯示名稱或 model3 指向不同版。")
        need(re.fullmatch("[a-fA-F0-9]{32}", cfg["ModelID"]), "ModelID 異常。")
        need(not cfg.get("ParameterCustomization", {}).get("SoundTriggers")
             and not any(cfg.get("PhysicsCustomizationSettings", {}).values()), "音訊或各組物理倍率覆寫。")
        need(not cfg["Hotkeys"] and not cfg.get("SavedActiveExpressions") and not assets.get("Motions")
             and not assets.get("Expressions") and not refs.get("IdleAnimation")
             and not refs.get("IdleAnimationWhenTrackingLost"), "含熱鍵、待機、動作或表情覆寫。")
        need(assets["Textures"] == [f"{folder}.2048/texture_{i:02}.png" for i in range(3)]
             and refs["Icon"] == "icon.png" and len(files) == 9 and paths == set(files),
             "非標準九檔：確認貼圖數、未被引用的動作或多餘檔案。")
        need(not cfg["ModelPositionMovement"]["Use"], "開啟整體畫面平移，不能當作全身連動。")
        need([g["Ids"] for g in model["Groups"] if g["Name"] == "LipSync"] == [["ParamMouthOpenY"]],
             "LipSync 參照和模型不同。")
    return cfg, physics, display, dict(folder=folder, name=cfg.get("Name"), model_id=cfg.get("ModelID"),
                                      moc_sha256=digest(moc), textures=[digest(b) for b in tex])


def signal_graph(cfg, physics, display):
    enabled = cfg["PhysicsSettings"]
    need(enabled["Use"] and enabled["PhysicsStrength"] > 0 and not enabled["UseLegacyPhysics"],
         "物理關閉、強度為零或沿用舊引擎。")
    need(enabled["WindStrength"] == 0 and enabled["DraggingPhysicsStrength"] == 0,
         "風力或拖曳會干預純面捕檢查。")
    known = {q["Id"] for q in display["Parameters"]}
    need(len(known) == len(display["Parameters"]), "CDI 參數 ID 重複。")
    graph = {}
    settings = cfg["ParameterSettings"]
    for q in settings:
        src, out = q["Input"], q["OutputLive2D"]
        need(src in DIRECT, f"{out} 不是普通面捕輸入：{src}")
        need(out in known and out not in graph, "直接輸出重複或未在 CDI 宣告：" + out)
        need(not q["UseBlinking"] and not q["UseBreathing"] and q["ClampInput"] and q["ClampOutput"],
             "包含自動驅動或缺少輸入輸出限制：" + out)
        need(0 < q["Smoothing"] <= 16, "超出此模型的平滑範圍：" + out)
        bounds = [q[k] for k in ("InputRangeLower","InputRangeUpper","OutputRangeLower","OutputRangeUpper")]
        need(all(math.isfinite(x) for x in bounds) and bounds[0] < bounds[1] and bounds[2] != bounds[3],
             "輸入輸出範圍無效：" + out)
        graph[out] = {src}
    for target, src in INPUTS.items():
        need(graph.get(target) == {src}, f"缺少或錯配：{src} → {target}")
    sources = set.union(*graph.values())
    need(set(graph) == set(INPUTS), "此模型的直接映射清單已改動，請改用新版規格驗證。")
    meta = physics["Meta"]
    groups = physics["PhysicsSettings"]
    need(meta["Fps"] == 60 and meta["EffectiveForces"]["Wind"] == {"X": 0, "Y": 0},
         "請核對 physics3 的幀率和風力。")
    need(len(groups) == meta["PhysicsSettingCount"] and len({g["Id"] for g in groups}) == len(groups),
         "物理組數或 ID 不一致。")
    for key, col in (("TotalInputCount", "Input"), ("TotalOutputCount", "Output"), ("VertexCount", "Vertices")):
        need(meta[key] == sum(len(g[col]) for g in groups), "物理計數不符：" + key)
    need([x["Id"] for x in meta["PhysicsDictionary"]] == [g["Id"] for g in groups], "物理群組順序不符。")
    for g in groups:
        active = set()
        for q in g["Input"]:
            key = q["Source"]["Id"]
            need(q["Source"]["Target"] == "Parameter" and key in graph, f"{g['Id']} 來源未驅動或順序有誤：{key}")
            need(0 < q["Weight"] <= 100 and q["Type"] in ("Angle","X","Y"), f"{g['Id']} 無效來源：{key}")
            active.update(graph[key])
        need(active and g["Output"], "空物理鏈：" + g["Id"])
        for q in g["Output"]:
            out = q["Destination"]["Id"]
            need(q["Destination"]["Target"] == "Parameter" and out in known and out not in graph,
                 "物理輸出衝突或未宣告：" + out)
            need(q["Type"] == "Angle" and 0 < q["Weight"] <= 100 and math.isfinite(q["Scale"]) and q["Scale"] > 0
                 and type(q["VertexIndex"]) is int and 0 < q["VertexIndex"] < len(g["Vertices"]), "無效的物理輸出：" + out)
            graph[out] = set(active)
    for expected, names in SECONDARY:
        for name in names.split():
            target = "Param" + name
            found = graph.get(target, set())
            need(found == expected, f"次級來源有改動：{target} ← {sorted(found)}，預期 {sorted(expected)}")
    need(len(graph) == len(INPUTS) + sum(len(names.split()) for _, names in SECONDARY)
         and known - set(graph) == MUTED, "此版本的活動或停用通道清單已經改變。")
    return dict(inputs=len(sources), mappings=len(settings), physics_groups=len(groups),
                secondary=meta["TotalOutputCount"], reachable=len(graph), declared=len(known),
                strength=enabled["PhysicsStrength"], muted=sorted(known - set(graph)), graph={k: sorted(v) for k,v in graph.items()})


def inspect(path, layout=False, delivery=False):
    path = path.resolve(strict=True)
    files = package(path)
    cfg, physics, display, info = profile(files, not layout)
    info.update(zip=str(path), sha256=digest(path.read_bytes()), members=len(files),
                manifest=False, runtime=False, physics_sha256=None)
    if not layout:
        info.update(signal_graph(cfg, physics, display))
        info["physics_sha256"] = digest(files[info["folder"] + "/" + info["folder"] + ".physics3.json"])
        man = path.with_suffix(".manifest.json")
        if delivery:
            need(man.is_file(), "缺同名 .manifest.json。")
        if man.is_file():
            d = parse(man.read_bytes())
            need(d["archive"] == path.name and d["archive_sha256"] == info["sha256"]
                 and d["moc3_sha256"] == info["moc_sha256"] and d["file_count"] == len(files)
                 and d["version"] == info["folder"].rsplit("-", 1)[-1], "發行清單的檔名、版本或雜湊不一致。")
            need(len(d["profiles"]) == 1, "清單的角色設定數目不符。")
            profile_row = d["profiles"][0]
            need(all(profile_row[k] == v for k, v in {
                "model_id": info["model_id"], "display": info["name"], "name": info["folder"],
                "hotkeys": 0, "inputs": info["mappings"], "animations": 0, "expressions": 0
            }.items()), "清單中的 ModelID、名稱或映射數不符。")
            pins = {v["path"]: v for v in d["files"]}
            need(len(pins) == len(d["files"]) and set(pins) == set(files), "清單成員不同。")
            for name, data in files.items():
                m = pins[name]
                need(m["size"] == len(data) and m["sha256"] == digest(data)
                     and m["crc32"] == f"{binascii.crc32(data):08X}", "成員清單不符：" + name)
            info["manifest"] = True
        if delivery:
            folder = info["folder"]
            runtime = path.parent / folder.replace("VT-", "runtime-", 1)
            need(runtime.is_dir() and runtime.resolve() == runtime, "缺少同版運行目錄或目錄被重導。")
            loose = {n[len(folder)+1:]: data for n, data in files.items()}
            entries = list(runtime.rglob("*"))
            need(all(p.resolve() == p for p in entries), "運行目錄存在重導檔案。")
            need({p.relative_to(runtime).as_posix() for p in entries if p.is_file()} == set(loose),
                 "運行目錄中有缺檔或額外檔案。")
            for name, data in loose.items():
                need((runtime / name).read_bytes() == data, "ZIP 與運行檔不同：" + name)
            info["runtime"] = True
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--against", type=Path, help="用作對照的另一份包")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--delivery", action="store_true", help="另要求同名清單和同版 runtime")
    mode.add_argument("--layout-only", action="store_true", help="其他角色，只查單一 VTS 設定及主要資產參照")
    parser.add_argument("--json", action="store_true")
    a = parser.parse_args()
    try:
        current = inspect(a.zip, a.layout_only, a.delivery)
        data = dict(status="LAYOUT_ONLY_OK" if a.layout_only else "STATIC_OK", current=current,
                    limit="僅靜態檢查；未載入 Core、未執行 VTS、未測本人鏡頭。")
        if a.against:
            old = inspect(a.against, a.layout_only, a.delivery)
            if not a.layout_only and old["folder"] != current["folder"]:
                need(old["model_id"].casefold() != current["model_id"].casefold(), "跨版本重用了 ModelID。")
            data["comparison"] = dict(previous_sha256=old["sha256"], previous=old["name"],
                                      same_art=old["textures"] == current["textures"],
                                      moc_changed=old["moc_sha256"] != current["moc_sha256"],
                                      physics_changed=old["physics_sha256"] != current["physics_sha256"] if not a.layout_only else None)
        if a.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print(data["status"], current["name"], "ZIP", current["sha256"], "成員", current["members"])
            if not a.layout_only:
                print("面捕、映射、物理組、次級、可達：", *(current[k] for k in ("inputs","mappings","physics_groups","secondary","reachable")))
                print("清單核對：", current["manifest"], "運行檔核對：", current["runtime"])
            if a.against:
                print(json.dumps(data["comparison"], ensure_ascii=False))
            print(data["limit"])
        return 0
    except ERRORS as exc:
        msg = f"{type(exc).__name__}: {exc}"
        print(json.dumps(dict(status="CHECK_FAILED", error=msg), ensure_ascii=False) if a.json else "CHECK_FAILED " + msg)
        return 2


if __name__ == "__main__":
    sys.exit(main())
