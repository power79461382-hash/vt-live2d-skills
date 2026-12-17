"""Compare face-only VTS releases by replaying the same numeric stimuli.
Uses the local v035 test rig (not VTS). Only for trusted, compatible VT builds.
Does not write project files. Python 3.8+ and the project's own dependencies.
"""
import argparse
import contextlib
import json
import re
import sys
from pathlib import Path
sys.dont_write_bytecode = True
from audit_vts import inspect, need, digest, ERRORS

ENGINE_HANDOFF = {
    "v033": "FB5FF3C442083112CC59642AAC4FC5860AD310C6A55FC38F9B84C9BD88550F11",
    "v034": "5DA6BC6717E8DA3BF27B22CF8992B59806AC164E49C2EF8B31271B1625A032A7",
    "v035": "96505A944F70087A34D4F9DDD6A1B60F18618B7FB1CA9C549AA54C0736B1C4BB",
}
BASE_ART = "878AD53EFF4A261533BD6BBDCC0F0835ABD3B7A2A8CC9FB70BBC2EA3F86CA69E"
AXES = ("still", "small", "side", "yaw", "roll", "nod", "opposed", "noise")


def select(root, value):
    p = (root / "model" / ("VT-fullbody-" + value + "-vts.zip")
         if re.fullmatch("v[0-9]{3,5}", value) else Path(value))
    p = p.resolve(strict=True)
    need(root in p.parents, "只載入可信專案內的本地建置。")
    info = inspect(p, delivery=True)
    need(p.name == info["folder"] + "-vts.zip", "模型檔名和版本不一致。")
    return p, info


def engine(root):
    need(__debug__, "請關閉 python -O / PYTHONOPTIMIZE。")
    tools = root / "tools/v035"
    for tag, expected in ENGINE_HANDOFF.items():
        led = (root / "evidence" / ("full-" + tag) / "handoff.json").read_bytes()
        need(digest(led) == expected, tag + " 測試工具基準已變，先重審相容性，不要跳過。")
        records = json.loads(led.decode("utf-8-sig"))["artifacts"]
        for key, pin in records.items():
            if key.startswith("tools/"+tag+"/") and key.endswith(".py"):
                p = root / key
                need(p.resolve() == p and digest(p.read_bytes()) == pin, "測試源不符：" + key)
    sys.path.insert(0, str(tools))
    import common35 as base
    need(base.ROOT.resolve() == root, "舊版測試程式所用根目錄不同，請勿混用。")
    anchor = root / "model/VT-fullbody-v034-vts.zip"
    need(digest(anchor.read_bytes()) == BASE_ART, "v034 材質基準已變。")
    base.source()  # recheck all v034 runtime files and editable source too
    return base, base.load()


def load_rig(api, base, path, info):
    import numpy as np
    data = path.read_bytes()
    need(digest(data) == info["sha256"], "測試前 ZIP 已變。")
    files, _ = api.archive(data)
    tex = lambda bundle: sorted(digest(v) for k,v in bundle.items() if k.endswith(".png") and not k.endswith("/icon.png"))
    need(tex(files) == tex(base.files), "貼圖不同，請先為新角色重標材質點。")
    r = api.loaded(files, info["folder"], info["sha256"], path.parent)
    need(list(r.pids) == list(base.pids) and list(r.names) == list(base.names), "參數或網格順序已變。")
    for label in ("uv", "tri"):
        need(all(np.array_equal(x, y) for x,y in zip(getattr(r,label),getattr(base,label))),
             "網格或 UV 已變，不能套用舊座標：" + label)
    return r


def stimulus():
    import numpy as np
    from bench33 import stim
    from inputs33 import NEUTRAL
    for case in AXES:
        yield case, stim(case)
    # Deliberately no body input. A change in garment or knee travel is cross-talk.
    for case in ("talk", "blink"):
        t = np.arange(240) / 60
        wave = np.where((t >= .5) & (t < 2.5), np.sin(2 * np.pi * t * 1.5)**2, 0.)
        if case == "talk":
            yield case, {"MouthOpen": .48*wave, "MouthSmile": .462+.26*wave}
        else:
            yield case, {n: NEUTRAL[n]*(1.-wave) for n in ("EyeOpenLeft","EyeOpenRight")}


def face_marks(r):
    # No screenshot, fitting, geometry changes or saved design cache.
    from sighting35 import measure
    m = measure(r)
    p = m["rest"]
    d = p["tip_to_axis"]
    return dict(tips_from_chin_px=d, tip_imbalance_px=abs(d[0]-d[1]),
                cheek_difference_px=p["longcheek"] - p["shortcheek"],
                eye_height_difference_px=p["iris_delta"][1],
                mouth_corner_height_difference_px=p["lipslope"],
                mirror_pairs=m["mirror_pairs"], mirrored_jaw_mean_px=m["average_jaw"],
                mirrored_tip_max_px=m["worst_tip"], worst_turn=m["worst_turn"][:2])


def visibility(r, poses):
    import numpy as np
    from common35 import Window
    from gaze33 import test_gaze
    from ocular33 import rows
    from protect35 import material, check, Snapshot
    from overlap35 import measure, joint_points, Recorder, Snapshot as ArmSnapshot
    rec, snap = material(r), Snapshot(r)
    with Window(410,316,2) as cam:
        h = np.asarray([check(r,rec,snap,cam,p) for p in poses])
    rec, snap = Recorder(r,joint_points(r)), ArmSnapshot(r)
    with Window(128,152,3) as cam:
        a = np.asarray([measure(snap,rec,cam,p)[0] for p in poses])
    with Window(192,152,2) as cam:
        eyes = [test_gaze(cam,r,p,side) for _,p in rows(r) for side in "LR"]
    iris = [eye[0] for eye in eyes if eye]
    return dict(visible_poses=len(poses), hair_iris_min_px=float(h[:,:2].min()),
                hair_mouth_min_px=float(h[:,2].min()), hair_mouth_overlap=int(h[:,3].sum()),
                shoulder_min_alpha=int(a[:,[1,5]].min()), shoulder_faint=int(a[:,[2,6]].sum()),
                eye_samples=len(eyes), eye_hidden=len(eyes)-len(iris), iris_pixels_min=min(iris,default=0),
                eye_gaps_gt_2=sum(bool(eye) and eye[1] > 2.01 for eye in eyes))


def pixels(r, base, sampled, corners, talking):
    import numpy as np
    from common35 import Window
    from edge35 import sample_edges
    from lips33 import sample_profile
    poses = [dict(ParamAngleX=x,ParamAngleY=y,ParamAngleZ=z) for x in (-30.,-15.,0.,15.,30.)
             for y in (-30.,0.,30.) for z in (-25.,0.,25.)] + sampled
    with Window(226,234,2) as cam:
        gap = np.asarray(list(sample_edges(r,poses,cam,cam,base)))
        # v035 first trial passed the ordinary test yet failed on simultaneous
        # reversals. Repeat those complete traces, not just the end poses.
        from bench33 import evaluate
        rows = {}
        for case, inputs in corners:
            seq = evaluate(r, inputs)
            edges = np.asarray(list(sample_edges(r,seq,cam,cam,base)))
            fail = np.where((edges[:,:2] < 0).any(1))[0]
            rows[case] = dict(frames=len(seq), incursions=len(fail), bad_frames=fail.tolist(),
                              minima=edges[:,:2].min(0).tolist(), inner_holes=int(edges[:,3].sum()))
    lips = sample_profile(r)
    need(len(poses) == 405 and len(talking) == 60 and lips["frames"] == 4494
         and all(a["frames"] == 240 for a in rows.values()), "本版抽測序列長度不同，請核對測試源。")
    return dict(**visibility(r, poses + talking), corners=rows, reversal_frames=sum(a["frames"] for a in rows.values()),
                reversal_intrusions=sum(a["incursions"] for a in rows.values()),
                reversal_holes=sum(a["inner_holes"] for a in rows.values()),
                jaw_poses=len(poses), intrusion_poses=int((gap[:,:2]<0).any(1).sum()),
                min_gap_px=gap[:,:2].min(0).tolist(), inner_holes=int(gap[:,3].sum()),
                mouth_frames=lips["frames"], min_gap_at_006_px=lips["landmarks"]["0.06"]["min_height"],
                closed_area=lips["landmarks"]["0.014"]["max_area"], min_mouth_growth=lips["minimum_step"],
                open_area_at_006=lips["landmarks"]["0.06"]["min_area"],
                open_area_at_070=lips["landmarks"]["0.7"]["min_area"])


def measure(r, base, cases, corners):
    import numpy as np
    from panel35 import Recorder, SURVEY, survey, temporal
    from bench33 import Board, evaluate
    b, rec = Board(r), Recorder(r, SURVEY)
    samples, talking, warnings, rows = [], [], [], {}
    for name, signal in cases:
        seq = evaluate(r,signal)
        coords = b.data(seq)
        layers = rec.roll(seq)
        cloth = survey(layers)
        def span(key):
            return np.ptp(coords[key],axis=0).round(6).tolist()
        def channel(key):
            return round(float(np.ptp([p[key] for p in seq])),6)
        xyz = dict(frames=len(seq), upper=cloth["carrier"], chest=cloth["extra"], pin=cloth["pin"],
                   waist=span("waist"), knee=span("knee"), skirt=span("skirt"), hair=span("Hair_Back2Diff"),
                   arm_l=span("armL"), arm_r=span("armR"), fringe=span("Fringe_CDiff"),
                   lip=channel("ParamMouthOpenY"), jaw=channel("ParamJawOpen"),
                   eyelid=channel("ParamEyeLOpen"), eyelid_right=channel("ParamEyeROpen"))
        need(all(np.isfinite(v).all() for v in xyz.values()), "非有限量測：" + name)
        if name in ("side","small","yaw","roll","nod","opposed"):
            axis = int(name == "nod")
            response = temporal(layers,axis)
            xyz["return_seconds"] = response["return_s"]
            xyz["end_residual"] = response["at_rest"]
            if xyz["chest"][axis] < .01:
                warnings.append(name+" 胸前沒有明顯的局部反應。")
            if name == "side" and min(max(xyz[k]) for k in ("knee","skirt","hair")) < .01:
                warnings.append("側移時膝、裙或後髮有一項沒有跟隨。")
            if corners:
                samples.extend(seq[::8])
        if corners and name in ("talk","blink"):
            talking.extend(seq[::8])
        quiet = ("chest","upper","knee","skirt","arm_l","arm_r","hair","waist")
        if name in ("talk", "blink", "still") and max(max(xyz[k]) for k in quiet) > .01:
            warnings.append(name+" 應保持靜止的部位意外移動。")
        if name == "talk" and min(xyz["lip"],xyz["jaw"]) < .01:
            warnings.append("開口或下顎沒有反應。")
        if name == "blink" and min(xyz["eyelid"],xyz["eyelid_right"]) < .1:
            warnings.append("眼瞼沒有反應。")
        rows[name] = xyz
    res = dict(model=r.tag, archive=r.zip, neutral=face_marks(r), rows=rows,
               frames=sum(x["frames"] for x in rows.values()), findings=warnings)
    need(res["frames"] == 4320 and res["neutral"]["mirror_pairs"] == 651, "動作或鏡向量測不完整。")
    if corners:
        p = res["pixels"] = pixels(r,base,samples,corners,talking)
        need(p["eye_samples"] == 1944, "眼球測試數不足。")
        if p["intrusion_poses"] or p["inner_holes"] or p["reversal_intrusions"] or p["reversal_holes"]:
            warnings.append("抽樣看到捲髮進入下顎或內髮際破洞。")
        if p["shoulder_faint"]:
            warnings.append("肩帶與手臂交界出現透明度不足的取樣。")
        if p["hair_mouth_overlap"] or min(p["hair_iris_min_px"],p["hair_mouth_min_px"]) < 6:
            warnings.append("髮絲與瞳心或嘴巴的餘量不足。")
        if p["eye_hidden"] or p["iris_pixels_min"] <= 580 or p["eye_gaps_gt_2"]:
            warnings.append("眼睛開啟時，虹膜可見面積或與睫毛間隙須複查。")
        if (p["min_gap_at_006_px"] <= 0 or p["closed_area"] > 0 or p["min_mouth_growth"] < -1
                or p["open_area_at_006"] <= 8 or p["open_area_at_070"] <= 240):
            warnings.append("微張、閉嘴、開合連續性須目視複查。")
    return res


def run(args):
    root = args.root.resolve(strict=True)
    docs = [select(root,args.model)]
    if args.against:
        docs.append(select(root,args.against))
    api,base = engine(root)
    cases = list(stimulus())
    corners = []
    if args.pixels or args.stress:
        from strides33 import directions
        from drives33 import sampled
        corners = [(k, sampled(d,30,60)) for k,d in directions()
                   if args.stress or k in ("pppnn","pnpnn","nnnnp")]
        need(len(corners) == (32 if args.stress else 3), "反向壓力案例不完整。")
    # Both builds receive the same arrays. Store their fingerprint, not face video.
    def identity():
        return digest(b"".join((k+":"+n).encode()+v.tobytes() for k,case in cases + corners for n,v in sorted(case.items())))
    token = identity()
    series = []
    for path, info in docs:
        rig = load_rig(api,base,path,info)
        result = measure(rig,base,cases,corners)
        result["zip"] = str(path)
        series.append(result)
        need(identity() == token, "測試過程改寫輸入。")
    report = dict(status="PROBE_REVIEW" if series[0]["findings"] else "PROBE_COMPLETE",
                  mode="stress" if args.stress else "pixels" if args.pixels else "geometry",
                  current=series[0], stimulus=token, hz=60, pixels=bool(corners),
                  limit="Core 離線抽測；不是 VTS、真人面捕或正式驗收。模型像素為峰對峰行程；靜態臉部為距離差。")
    if len(series) == 2:
        old=report["previous"]=series[1]
        gains={}
        for name in ("small","side","yaw","roll","nod","opposed"):
            axis=int(name=="nod")
            prior=old["rows"][name]["chest"][axis]
            now=series[0]["rows"][name]["chest"][axis]
            gains[name] = round(now/prior,4) if prior>.001 else None
        report["chest_ratio"]=gains
    return report


def display(data):
    print(data["status"],data["mode"],data["limit"])
    print("輸入 SHA-256:",data["stimulus"])
    for key in ("previous","current"):
        if key not in data:
            continue
        d=data[key]
        print(key,d["zip"],"SHA-256:",d["archive"])
        print(d["model"],d["frames"],"幀；正面髮尖至中線差",round(d["neutral"]["tip_imbalance_px"],4),"px")
        f=d["neutral"]
        print("眼高、臉頰、嘴角差",*(round(f[k],3) for k in
              ("eye_height_difference_px","cheek_difference_px","mouth_corner_height_difference_px")),
              "px；鏡向", f["mirror_pairs"], "對，下顎平均差", round(f["mirrored_jaw_mean_px"],3))
        print("測試          胸前局部 X / Y     膝 X / Y          裙 X / Y           後髮 X / Y")
        for name,fields in d["rows"].items():
            print(f"{name:10s}",*(f"{fields[k][0]:7.2f}/{fields[k][1]:6.2f} " for k in ("chest","knee","skirt","hair")))
        if d.get("pixels"):
            z=d["pixels"]
            print("下顎侵入",z["intrusion_poses"],"/",z["jaw_poses"],"嘴形幀",z["mouth_frames"],
                  "微張最小高度",round(z["min_gap_at_006_px"],3))
            print("虹膜間隙超標",z["eye_gaps_gt_2"],"/",z["eye_samples"],
                  "髮口重疊像素",z["hair_mouth_overlap"],"肩帶最低 alpha",z["shoulder_min_alpha"])
            print("同時反向侵入",z["reversal_intrusions"],"/",z["reversal_frames"],
                  "失敗案例/首幀", {k:v["bad_frames"][0] for k,v in z["corners"].items() if v["incursions"]})
        for f in d["findings"]:
            print("查核：",f)
    if "chest_ratio" in data:
        print("離線行程比（非下一版目標）：",data["chest_ratio"])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("model",help="v035 或專案內候選 ZIP 路徑，須同層 manifest 和 runtime")
    p.add_argument("--root",type=Path,default=Path.cwd(),help="可信 VT 工作區")
    p.add_argument("--against",help="對照版本或 ZIP")
    p.add_argument("--pixels",action="store_true",help="另以本機 GL 測下顎、髮際、眼口、肩帶及三組換向")
    p.add_argument("--stress",action="store_true",help="包含 --pixels，再把三組曾失敗的反向操作擴至全 32 組")
    p.add_argument("--json",action="store_true")
    args=p.parse_args()
    try:
        with contextlib.redirect_stdout(sys.stderr):
            data=run(args)
        print(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)) if args.json else display(data)
        return int(bool(data["current"]["findings"]))
    except ERRORS+(ImportError,AssertionError,ArithmeticError,SystemExit) as exc:
        msg=f"{type(exc).__name__}: {exc or '測試前提或模型斷言不符；請查工具版本、材質點、口部遮罩。'}"
        print(json.dumps(dict(status="PROBE_INCOMPLETE",error=msg),ensure_ascii=False)
              if args.json else "PROBE_INCOMPLETE "+msg)
        return 2


if __name__ == "__main__":
    sys.exit(main())
