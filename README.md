# VT Live2D Skills

用於 Codex 的兩個繁體中文技能：接手與修正 Live2D 全身模型，以及驗收 VTube Studio 的模型包和面捕連動。**這是技能包，不是可直接匯入 VTube Studio 的模型。**

| 技能 | 用途 |
|---|---|
| [`$vt-live2d`](vt-live2d/SKILL.md) | 找到正式版；診斷臉型、眼口、髮絲、胸前衣料及全身跟隨。參考影片的動作，保留角色原貌。 |
| [`$vt-live2d-qa`](vt-live2d-qa/SKILL.md) | 唯讀查驗 ZIP、貼圖、面捕與物理接線；在相容工作區重播相同輸入，找出換向、遮擋等回歸。 |

## 安裝

1. 下載 [VT-Live2D-Skills.zip](./VT-Live2D-Skills.zip?raw=1) 並解壓縮。已下載整個儲存庫時，也可以直接使用其中兩個技能資料夾。
2. 把 `vt-live2d` 和 `vt-live2d-qa` 放進 Codex 的使用者技能目錄。Windows 預設是 `%USERPROFILE%\.codex\skills`；若自訂 `CODEX_HOME`，則使用它底下的 `skills`。已安裝同名技能時先比較差異，避免覆蓋自己的修改。
3. 確認兩個資料夾都直接包含 `SKILL.md`，在專案目錄開啟新的 Codex 對話。下列範例是給 Codex 的訊息，不是 PowerShell 指令。

## 直接使用

**接著製作**
> `$vt-live2d 從目前正式版接著做，修正轉頭時髮絲穿臉的問題。保留角色原貌，再用相同動作驗收。`

**只檢查、不改檔**
> `$vt-live2d-qa 比較目前正式版與它的上一版，加測快速換向，列出有問題的部位、失敗幀和未測項目。`

**換新角色**
> `$vt-live2d 用我附的新角色圖開始。先檢查分層與遮擋，再規劃轉頭、眨眼、說話及上半身試動，不要套用舊版座標。`

## 工具與適用範圍

- [brief.py](vt-live2d/scripts/brief.py) 以版本指標、交付記錄和 SHA-256 確認正式包及父版，不以日期猜測。
- [audit_vts.py](vt-live2d-qa/scripts/audit_vts.py) 僅需 Python 3.8+ 標準庫。預設查核 VT-fullbody 系列；其他單設定模型可用 `--layout-only` 初查主要資產參照，不能當成完整驗收。
- [motion_probe.py](vt-live2d-qa/scripts/motion_probe.py) 要求可信的原 VT 工作區、歷史工具和基準檔、Live2D Core 及繪圖環境。`--pixels` 會查眼口、髮際及曾遇過的換向問題；`--stress` 擴至 32 組換向。離線重播、隔離 VTS 回讀和本人面捕是不同證據。

這份備份不含角色模型、貼圖、測試錄影、個人 VTS 設定或第三方執行環境。文件中的 `D:\VT` 是原工作區範例，v035 是已記錄的案例，不代表下一次一定使用這一版。

## 備份核對

兩個技能共 11 個原始檔，與隨附 ZIP 逐位元組相符。若修改技能，請同步更新 ZIP 與下列雜湊。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\VT-Live2D-Skills.zip
```

SHA-256：`2999630CCBFB71754EE6D5A908CD6FEFC81826BD8DCA3DBE07BB54DB44C10BE5`
