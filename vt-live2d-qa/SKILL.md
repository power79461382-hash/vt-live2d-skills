---
name: vt-live2d-qa
description: 唯讀驗收、找出回歸或比較 Live2D／VTube Studio 的模型包與面捕動作。適用「檢查這份 VTS ZIP」「對比兩版」「動作還像機器人嗎」「髮絲有沒有穿臉」「真人測過嗎」「交付前審核」。特別適合 D:\VT 的 VT-fullbody 系列；要製作或直接修改請由 vt-live2d 主導。
---

# VT｜Live2D 驗收與交付

先說哪一包、哪個症狀、比較哪兩版、能驗到哪一層。只審核就不改模型、安裝設定、原始證據或裝置狀態。修改任務用 `$vt-live2d`，修好再回這裡重跑。查有 `.codegraph` 的專案程式前先用 `codegraph_explore`；沒有索引就跳過。

## 找正式版，再挑測試

這兩個技能一起安裝時，在 PowerShell 執行以下命令。若是手動解壓，將 `$qa` 和 `$brief` 指到實際技能目錄。只收到指定 ZIP 時直接檢查該路徑，不必找舊版。

```powershell
$root = 'D:\VT'
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { "$HOME\.codex" }
$qa = Join-Path $homeDir 'skills\vt-live2d-qa'
$brief = Join-Path $homeDir 'skills\vt-live2d\scripts\brief.py'
$b = python -B -X utf8 $brief --root $root --json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$b.current) { throw "先核對正式版：$($b.error)" }
python -B -X utf8 "$qa\scripts\audit_vts.py" $b.archive --delivery
```

- **只驗 ZIP**：`audit_vts.py` 接受 ZIP 路徑，不是版號。沒有正式清單或散檔就省略 `--delivery`；旁邊已有清單仍會核對。需要比較時加 `--against` 和另一個 ZIP，兩包使用同樣規格。其他角色只能用 `--layout-only` 核對單一設定與主要資產，不可用它掩蓋本系列的驗收失敗。
- **查自然度或退版問題**：先通過嚴格靜態檢查。只在可信的原專案執行 `motion_probe.py`；它會匯入既有工具與原生 Core，不是通用 ZIP 檢視器。已交付的父版由 `parent` 雜湊確認，不自行推算。檢查新候選時用候選 ZIP 作第一個參數、`$b.archive` 作對照，不能只測舊版。

```powershell
if ($LASTEXITCODE -ne 0) { throw '先排除靜態檢查錯誤' }
if (!$b.parent_archive) { throw '找不到已核實的父版；先做單版檢查' }
python -B -X utf8 "$qa\scripts\motion_probe.py" $b.archive --root $root --against $b.parent_archive --pixels
```

- 省略 `--against` 和其值可查單版。省略 `--pixels` 只量離線幾何與通道；交付或改髮型、換向時把 `--pixels` 換成 `--stress`，涵蓋 32 組反向輸入。每個工具可加 `--json`。
- `0` 只代表所選檢查完成且當前樣本無警示；`1` 為動態發現需複查；`2` 為格式、相容性或檢查失敗。兩版一起測時也要讀 `previous.findings`。不能把缺檔、未執行、沒有鏡頭或退出碼 0 寫成真人驗收通過。

## 判讀與交付

- 依 [驗收流程](references/validation.md) 分開報告靜態、離線重繪、隔離 VTS、本人面捕。列出會影響使用的問題、最短重現動作或幀號、比較數字和未驗項目。
- 復驗 v035、了解舊失敗或選用視覺對照時讀 [v035 案例與基準](references/v035.md)。案例數字不是下一版規格。
- 有既有成品才附實際 ZIP、編輯檔、影片、報告路徑。只驗收不自動發行，不把測試副本當可交付版本。
