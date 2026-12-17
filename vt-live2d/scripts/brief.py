"""Read-only VT handoff and next-iteration planner. Python 3.8+, standard library."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PureWindowsPath

TAG = re.compile(r"v[0-9]{3,5}(?![0-9])")
AREAS = {
    "face": ("sighting cheek face features", "正面、照片角度、鏡向側轉；查眼高、唇線、下顎和遮擋。"),
    "hair": ("locks back scalp crown drape edge protect", "慢轉、急停、反向及低頭側傾；分開看髮根、髮尖和捲髮。"),
    "mouth": ("wires regress readback", "閉嘴、微張、連續說話、笑、眨眼；先分辨追蹤輸入與模型開合。"),
    "chest": ("fabric springs panel nativepoints overlap", "平移、點頭、側傾、急停；扣除上身，檢查領口、吊墜及負對照。"),
    "body": ("wires drives strides regress joins", "側移、原地轉、反向；以雙腳中點量膝、重心與裙襬。"),
    "hands": ("wires joins layers", "查手腕和袖口過渡。先辨認替換手掌是否真的有啟用。"),
}
BUILD = ("build editor seal publish accept", "另開版本，保留舊包與證據；必要時才打包。")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def local(parent, name):
    rel = PureWindowsPath(name)
    require(rel.parts and not rel.anchor and ".." not in rel.parts and ":" not in name,
            "不是預期的專案相對路徑：" + str(name))
    path = parent / name
    require(path.resolve() == path and parent in path.parents, "路徑不在預期目錄：" + str(path))
    return path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def pointer(root, file, marker):
    p = local(root, file)
    if p.is_file():
        with p.open(encoding="utf-8-sig") as f:
            for _ in range(8):
                line = f.readline()
                if marker in line:
                    match = TAG.search(line.split(marker, 1)[1])
                    return match.group(0) if match else None
    return None


def versions(root):
    seen = set()
    for folder in ("model", "tools", "evidence", "preview"):
        d = local(root, folder)
        if d.is_dir():
            for p in d.iterdir():
                m = re.match(r"^(?:VT-fullbody-|fullbody-rig-|runtime-fullbody-|fullbody-|Preview-|full-)?(v[0-9]{3,5})(?:[.-]|$)", p.name, re.I)
                if m:
                    seen.add(m.group(1).lower())
    return sorted(seen, key=lambda tag: int(tag[1:]))


def find_parent(model, target):
    """Find the actual parent by receipt and bytes, not version arithmetic."""
    if not isinstance(target, str) or not re.fullmatch("[0-9A-F]{64}", target):
        return None
    for path in sorted(model.glob("VT-fullbody-v*-vts.manifest.json"), reverse=True):
        if not re.fullmatch(r"VT-fullbody-v[0-9]{3,5}-vts\.manifest\.json", path.name):
            continue
        try:
            meta = read(local(model, path.name))
            if meta.get("archive_sha256") == target:
                name = path.name[:-len(".manifest.json")] + ".zip"
                archive = local(model, name)
                if meta.get("archive") == name and sha(archive) == target:
                    return str(archive)
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
            continue
    return None


def plan(root, version, focus):
    root = root.resolve(strict=True)
    pointers = {"STATUS.md": pointer(root, "STATUS.md", "最新"),
                "README.md": pointer(root, "README.md", "目前版")}
    tags = {s for s in pointers.values() if s}
    chosen = bool(version)
    if not version:
        require(len(tags) == 1, "目前版不明或指向衝突：" + str(pointers) + "；核對後用 --version vNNN 指定。")
        version = next(iter(tags))
    require(TAG.fullmatch(version), "版本格式應為 v035 這類標籤。")
    current = tags == {version} and all(pointers.values())
    if not current and not chosen:
        raise ValueError("版本入口不完整：" + str(pointers) + "；只能用 --version vNNN 指定歷史比對。")
    package = "VT-fullbody-" + version
    model = local(root, "model")
    folder = local(root, "evidence/full-" + version)
    tools = local(root, "tools/" + version)
    hand = read(local(folder, "handoff.json"))
    tracked = hand["artifacts"]
    count = 0

    def verify(p, expectation=None):
        nonlocal count
        rel = p.relative_to(root).as_posix()
        digest = sha(p)
        require(digest == tracked.get(rel), "與 handoff.json 不符：" + rel)
        if expectation is not None:
            require(digest == expectation, "發行雜湊不符：" + rel)
        count += 1
        return digest

    receipt = local(folder, "published.json")
    verify(receipt)
    pub = read(receipt)
    zip_name = package + "-vts.zip"
    cmo_name = "fullbody-rig-" + version + ".cmo3"
    manifest = package + "-vts.manifest.json"
    runtime = "runtime-fullbody-" + version + "/"
    require(pub["archive"] == hand["model"] and pub["cmo3"] == hand["cmo3"]
            and pub["moc3"] == hand["moc3"], "發行紀錄與交付紀錄不同版。")
    files = pub["files"]
    require(len(files) == pub["readback"] == hand["runtime_files"] + 3, "發行檔數不同。")
    for name, pin in files.items():
        require(isinstance(pin, str) and re.fullmatch("[A-F0-9]{64}", pin), "發行雜湊格式錯誤：" + name)
        verify(local(model, name), pin)
    require(files[zip_name] == hand["model"] and files[cmo_name] == hand["cmo3"] and
            files[runtime + package + ".moc3"] == hand["moc3"], "ZIP、CMO3 或 MOC3 列表不一致。")
    require(manifest in files, "缺少對應版本清單。")
    meta = read(model / manifest)
    require(meta["version"] == version and meta["archive_sha256"] == hand["model"]
            and meta["archive"] == zip_name and len(meta["profiles"]) == 1, "不是單一已發行角色。")
    names = {a["path"] for a in meta["files"]}
    require(len(names) == len(meta["files"]) == meta["file_count"] == hand["runtime_files"], "成員數錯誤。")
    for item in meta["files"]:
        require(item["path"].startswith(package + "/")
                and files[runtime + item["path"][len(package)+1:]] == item["sha256"], "成員清單不一致。")
    require((model / runtime).is_dir(), "缺少運行目錄。")
    actual = {runtime + p.relative_to(model / runtime).as_posix() for p in (model / runtime).rglob("*") if p.is_file()}
    require(actual == {name for name in files if name.startswith(runtime)}, "運行目錄有缺檔或多出檔案。")
    notes = []
    if not current:
        notes.append("指定版本不是唯一可辨認的目前版；僅供比對，不自動升版。")
    parent_archive = find_parent(model, pub.get("parent"))
    if not parent_archive:
        notes.append("找不到符合 parent 雜湊的對照包，不以版號減一取代。")
    navfile = local(folder, "navigation.json")
    if current and navfile.relative_to(root).as_posix() in tracked:
        verify(navfile)
        nav = read(navfile)["current"]
        links = [p for p in nav if PureWindowsPath(p["target"]).name == zip_name]
        require(len(links) == 1, "導覽清單沒有唯一的正式 ZIP。")
        require(PureWindowsPath(links[0]["target"]).parent.name == "model", "導覽 ZIP 不在 model 目錄。")
        link = local(root, "00-目前版本/" + links[0]["name"])
        if link.exists():
            verify(link, links[0]["sha256"])
        else:
            notes.append("本機 ZIP 捷徑未安裝，僅核對發行內容。")
    tool_pins = {name: pin for name, pin in tracked.items()
                 if name.startswith("tools/" + version + "/") and name.endswith((".py", ".ps1", ".cjs"))}
    require(tool_pins, "交付清單未列當版工具；請先確認建置來源。")
    for name, pin in tool_pins.items():
        verify(local(tools, name.split("/", 2)[2]), pin)
    selected = list(AREAS) if focus == "all" else [focus]
    selected.append("build")
    jobs = []
    for area in selected:
        names, test = BUILD if area == "build" else AREAS[area]
        paths = [tools / (name + str(int(version[1:])) + ".py") for name in names.split()]
        jobs.append({"area": area, "locate": [p.relative_to(root).as_posix() for p in paths if p.relative_to(root).as_posix() in tool_pins],
                     "test": test})
    later = [s for s in versions(root) if int(s[1:]) > int(version[1:])]
    if later:
        notes.append("已有較高版號的資料，先辨認是否在製中，不自動接續或覆蓋。")
    n = 1 + max([int(version[1:])] + [int(s[1:]) for s in later])
    offer = "v" + str(n).zfill(max(3, len(version) - 1)) if current else None
    pointers = {k: v for k, v in pointers.items() if v}
    context = [model / zip_name, model / cmo_name, model / ("fullbody-" + version + "-guide.md"),
               tools / "作業說明.md", folder / "審核報告.md", folder / "review.html", receipt, folder / "handoff.json"]
    return dict(status="BASELINE_BYTES_OK", root=str(root), version=version, current=current,
                title=meta["profiles"][0]["display"], pointers=pointers, checked_files=count,
                archive=str(model / zip_name), parent_archive=parent_archive,
                sha256=hand["model"], previous_sha256=pub.get("parent"), higher_tags=later,
                next_unused_hint=offer, codegraph=(root / ".codegraph").is_dir(), jobs=jobs,
                files=[str(p) for p in context if p.is_file()], notes=notes,
                limit="只做版本及檔案核對，沒有重測動態、啟動 VTS 或寫入模型。")


def show(d):
    print(d["status"], d["title"], "核對", d["checked_files"], "檔")
    print("ZIP SHA-256:", d["sha256"])
    print("上版對照（parent 雜湊）：", d["parent_archive"] or "未確認")
    print("較高版號：", d["higher_tags"], "可用新號提示（未建立）：", d["next_unused_hint"] or "無")
    for s in d["notes"]:
        print("注意：", s)
    print(*d["files"], sep="\n")
    for row in d["jobs"]:
        print(row["area"] + ":", row["test"])
        if row["locate"]:
            prefix = "CodeGraph 先查" if d["codegraph"] else "檔案"
            print(" ", prefix, " ".join(row["locate"]))
    print(d["limit"])


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--root", type=Path, default=Path.cwd(), help="VT 專案根目錄")
    a.add_argument("--version", help="明確指定已交付版本；預設先查 STATUS / README")
    a.add_argument("--focus", choices=["all", *AREAS], default="all")
    a.add_argument("--json", action="store_true")
    args = a.parse_args()
    try:
        d = plan(args.root, args.version, args.focus)
        print(json.dumps(d, ensure_ascii=False, indent=2)) if args.json else show(d)
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, IndexError, AttributeError) as e:
        err = f"{type(e).__name__}: {e}"
        print(json.dumps(dict(status="BASELINE_UNVERIFIED", error=err), ensure_ascii=False)
              if args.json else "BASELINE_UNVERIFIED " + err)
        return 2


if __name__ == "__main__":
    sys.exit(main())
