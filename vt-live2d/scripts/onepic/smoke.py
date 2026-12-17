"""Opt-in Windows smoke test of this build, not a launcher for arbitrary ZIPs.

Only use a trusted local Steam install. No personal profiles, sensors, external
editor, plugin API, automated desktop input, screenshots or file links.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes as win
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

from .inputs import sha256
from .moc import require
from .package import digest, dumps, png

DATA = Path("VTube Studio_Data")
STREAM = DATA / "StreamingAssets"
EXE = "VTube Studio.exe"
TOP = {
    str(DATA),
    "D3D12",
    "Licenses",
    "MonoBleedingEdge",
    "UnityPlayer.dll",
    EXE,
    "steam_appid.txt",
    "UnityCrashHandler64.exe",
    "dstorage.dll",
    "dstoragecore.dll",
}
SHARED = {"Effects", "Language", "WorkshopCredits", "WorkshopPreviews"}
OFF = (
    "Webcam_Auto_Start",
    "Show_Startup_Webcam_List",
    "VirtualWebcamOn",
    "StartAPI",
    "UseMicrophone",
    "RecordMicrophone",
    "AutostartUDPiPhoneBlendshapeServer",
    "DiscordReactiveAutoStart",
    "Spout_On",
    "NDIOn",
    "Live2DAPI_On",
    "Live2DAPI_SendParameters",
    "Live2DAPI_UseRemoteIP",
)


def idle():
    tool = Path(os.environ["SYSTEMROOT"]) / "System32/tasklist.exe"
    result = subprocess.run(
        [str(tool), "/fi", "imagename eq " + EXE, "/fo", "csv", "/nh"],
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=12,
    )
    require(
        result.returncode == 0 and EXE.lower().encode() not in result.stdout.lower(),
        "Another VTS instance is open or could not be checked. No app was closed.",
    )


def seed(app, folder, files):
    stream = app / STREAM
    for subdir in ["Config", "Backgrounds", "Items", "Live2DModels"]:
        (stream / subdir).mkdir()
    selected = stream / "Live2DModels" / folder / (folder + ".vtube.json")
    for k, data in files.items():
        require(re.fullmatch("[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)?", k) and ".." not in k, "Nonlocal member")
        item = selected.parent / k
        require(item.resolve() == item and stream in item.parents, "Model path is not isolated")
        item.parent.mkdir(exist_ok=True, parents=True)
        with item.open("xb") as f:
            f.write(data)
        require(sha256(item) == digest(data), "Model staging mismatch")
    bg = np.full((720, 1280, 3), [35, 45, 63], np.uint8)
    (stream / "Backgrounds/OnePicQA.png").write_bytes(png(bg))
    settings = {
        "StringData": dict(
            LastModelPath=stream.as_posix() + "\\Live2DModels\\" + folder + "\\" + selected.name,
            LastBackgroundName="OnePicQA",
            LastBackgroundColor="#000000FF",
            LipsyncType="ULipSync",
            LastMicName="",
            Webcam_Name="",
            MediaPipe_Unity_CamName="",
        ),
        "IntData": dict(
            SetWindowResX=1280,
            SetWindowResY=720,
            FPSOption=0,
            DoubleTapOverlayShownCount=5,
            LastBackupWarningShownInMonth=datetime.now().month,
        ),
        "BoolData": dict.fromkeys(OFF, False) | dict(RememberLastBackgroundAndModel=True),
    }
    doc = {t: [dict(Key="Config_" + k, Value=v) for k, v in pairs.items()] for t, pairs in settings.items()}
    config = stream / "Config/vts_config.json"
    config.write_bytes(dumps(doc))
    (stream / "Config/items_in_scene.json").write_bytes(
        dumps(dict(SceneName="", SceneGroupName="", SceneModel="", SceneID="", Items=[]))
    )
    require(json.loads(config.read_bytes()) == doc and selected.is_file(), "Invalid isolated settings")
    return selected, config


def request_close(child):
    # No focus/window changes. Ask only the Unity window of our live child.
    u = ctypes.WinDLL("user32", use_last_error=True)
    callback = ctypes.WINFUNCTYPE(win.BOOL, win.HWND, win.LPARAM)
    u.GetWindowThreadProcessId.argtypes = [win.HWND, ctypes.POINTER(win.DWORD)]
    u.GetClassNameW.argtypes = [win.HWND, win.LPWSTR, ctypes.c_int]
    u.PostMessageW.argtypes = [win.HWND, win.UINT, win.WPARAM, win.LPARAM]
    u.EnumWindows.argtypes = [callback, win.LPARAM]

    @callback
    def visit(hwnd, unused):
        owner = win.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == child.pid and child.poll() is None:
            name = ctypes.create_unicode_buffer(128)
            u.GetClassNameW(hwnd, name, 128)
            if name.value == "UnityWndClass":
                u.PostMessageW(hwnd, 0x10, 0, 0)
        return True

    u.EnumWindows(visit, 0)


def run_viewer(app, log):
    idle()
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    child = subprocess.Popen(
        [
            str(app / EXE),
            "-nosteam",
            "-screen-fullscreen",
            "0",
            "-screen-width",
            "1280",
            "-screen-height",
            "720",
            "-logFile",
            str(log),
        ],
        cwd=app,
        startupinfo=info,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        limit = time.monotonic() + 55
        while time.monotonic() < limit:
            require(child.poll() is None, "Isolated viewer exited before loading")
            if log.exists() and "[ModelLoader] Finished loading model." in log.read_text(
                "utf-8", errors="replace"
            ):
                time.sleep(2.0)
                break
            time.sleep(0.25)
        else:
            raise TimeoutError("No native model load confirmation")
    finally:
        if child.poll() is None:
            try:
                request_close(child)
                child.wait(timeout=12)
            finally:
                if child.poll() is None:
                    # Popen holds our specific process handle, never a name/PID lookup.
                    child.terminate()
                    child.wait(timeout=8)
    require(child.returncode == 0, "Isolated viewer did not exit cleanly")
    return log.read_text("utf-8", errors="replace")


def smoke(core, parent, folder, files, count):
    require(sys.platform == "win32", "--test-vts requires a local Windows Steam installation.")
    require(core.name == "Live2DCubismCore.dll" and len(core.parents) >= 4, "Unexpected Core location")
    install = core.parents[3]
    require(
        core == install / DATA / "Plugins/x86_64/Live2DCubismCore.dll"
        and install.name == "VTube Studio"
        and (install / EXE).is_file(),
        "Not a VTS install",
    )
    require(install not in [parent, *parent.parents], "Use an output directory outside the VTS install.")
    require(
        not any(
            p.is_symlink() or p.is_junction()
            for p in [install, install / DATA, install / STREAM, install / EXE]
        ),
        "Linked install not supported",
    )
    idle()
    parent.mkdir(parents=True, exist_ok=True)

    def skip(current, names):
        root = Path(current)
        allow = TOP if root == install else SHARED if root == install / STREAM else set(names)
        return [
            name
            for name in names
            if name not in allow or (root / name).is_symlink() or (root / name).is_junction()
        ]

    with tempfile.TemporaryDirectory(prefix=".onepic-test-", dir=parent) as tmp:
        work = Path(tmp)
        require(
            work.resolve() == work and work.parent == parent and parent == parent.resolve(),
            "Unsafe test directory",
        )
        app = work / "app"
        shutil.copytree(install, app, ignore=skip)
        binaries = {}
        for path in [
            install / EXE,
            install / "UnityPlayer.dll",
            install / DATA / "Managed/Assembly-CSharp.dll",
            core,
        ]:
            key = path.relative_to(install).as_posix()
            binaries[key] = sha256(app / key)
            require(sha256(path) == binaries[key], "Application copy mismatch")
        selected, config = seed(app, folder, files)
        log = run_viewer(app, work / "load.log")
        post = json.loads(selected.read_text("utf-8-sig"))
        pre = json.loads(files[selected.name])
        flags = {e["Key"]: e["Value"] for e in json.loads(config.read_text("utf-8-sig"))["BoolData"]}
        require(all(flags.get("Config_" + k) is False for k in OFF), "Device/network settings changed")
        require(
            post["ModelID"] == pre["ModelID"]
            and not post["Hotkeys"]
            and post["PhysicsSettings"]["Use"] is True,
            "Model settings did not survive native load",
        )
        fields = list(pre["ParameterSettings"][0])
        for a, b in zip(pre["ParameterSettings"], post["ParameterSettings"], strict=True):
            for k in fields:
                same = abs(a[k] - b[k]) < 0.0001 if isinstance(a[k], float) else a[k] == b[k]
                require(same, "VTS changed tracking field: " + k)
        matches = re.search(r"Model has (\d+) Live2D parameters, (\d+) of them are physics parameters", log)
        version = re.search(r"VTube Studio version: (\d+(?:\.\d+)+)", log)
        require(
            matches
            and version
            and folder in log
            and "consistency check passed" in log
            and int(matches[1]) == count
            and int(matches[2]) == count - len(pre["ParameterSettings"])
            and "Exception:" not in log
            and "[Error]" not in log,
            "VTS log not verified",
        )
        return dict(
            status="NATIVE_LOAD_OK",
            version=version[1],
            model=folder,
            binaries=binaries,
            parameters=count,
            physics=int(matches[2]),
            direct=len(pre["ParameterSettings"]),
            files=len(files),
            exit_code=0,
            camera="not_tested",
            window_capture=False,
        )
