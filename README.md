# VT Live2D Skills

**一張立繪，做成能在 VTube Studio 載入的角色。** OnePic 1.0 在本機去背、拆件、補繪遮擋區，建立網格和變形器，寫出新的 `.moc3`、面捕設定與物理。交付角色 ZIP、分層圖、動態預覽和檢查報告，無須先備妥 PSD 或舊模型。

**[下載 Skills](./VT-Live2D-Skills.zip?raw=1)**　·　**[新手圖文教學](docs/TUTORIAL.md)**　·　**[角色圖庫](docs/GALLERY.md)**

## 六款示範

這六個角色都用文字另外生成，沒有拿私人立繪當參考。**上排是全身模型，下排是半身模型。** 點圖可查看從角色包直接取出的 512 × 512 透明圖示。

| 森林禮服 | 沙漠領航員 | 星圖長袍 |
| :---: | :---: | :---: |
| [<img src="docs/images/icons/forest.png" width="230" alt="森林禮服，紅色捲髮與金色葉片髮飾">](docs/images/icons/forest.png) | [<img src="docs/images/icons/navigator.png" width="230" alt="沙漠領航員，銅紅馬尾、金髮環與紫色眼睛">](docs/images/icons/navigator.png) | [<img src="docs/images/icons/astronomer.png" width="230" alt="星圖長袍，深色長髮與彎月髮飾">](docs/images/icons/astronomer.png) |
| **書店店員** | **機械師** | **救援外套** |
| [<img src="docs/images/icons/bookseller.png" width="230" alt="書店店員，珊瑚短髮、雀斑與綠色髮夾">](docs/images/icons/bookseller.png) | [<img src="docs/images/icons/engineer.png" width="230" alt="機械師，栗色短髮、藍眼睛與紅色外套">](docs/images/icons/engineer.png) | [<img src="docs/images/icons/rescue.png" width="230" alt="救援外套，深色短髮、濃眉及橘色衣領">](docs/images/icons/rescue.png) |

[六款角色的眨眼、轉頭與開口對照](docs/GALLERY.md) · [表情九宮格](docs/images/expressions.png) · [全身重心](docs/images/body.png) · [三色底髮絲檢查](docs/images/hair-check.png)

> **下載的是工具，不含範例角色。** 請另備一張自己的單人立繪，雙眼張開、嘴部清楚。全身圖可做全身連動；半身圖不會自動補出圖外的腿。運行包不是 Cubism Editor 的 `.cmo3` 工程。

## 用 Codex 製作

第一次使用，請看 [安裝與驗證](docs/TUTORIAL.md#安裝工具)。已經裝好兩個 Skills，直接跳到第 3 步。

1. 解壓縮 [VT-Live2D-Skills.zip](./VT-Live2D-Skills.zip?raw=1)，將 `vt-live2d` 與 `vt-live2d-qa` 兩個資料夾放進 `%USERPROFILE%\.codex\skills`。若有自訂 `CODEX_HOME`，則使用底下的 `skills`。確認兩個資料夾內各自有 `SKILL.md`；已有同名技能，先比較差異。
2. 在 Windows 安裝 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Steam 版 VTube Studio。需要可使用的 OpenGL 3.3 繪圖環境。首次執行會建立 Python 3.12 環境並下載套件及所需權重（全部權重約 1.52 GB）。圖片本機處理，不需要外部推論 API 金鑰。
3. 另開 Codex 對話、附上一張立繪，輸入：

> `$vt-live2d 用這張立繪自動拆件、補繪、建模和設定面捕。保留原角色，審核眼口、轉頭、髮絲和身體連動，交付 VTube Studio 模型 ZIP 和預覽。`

## 不用 Codex 也能跑

在本儲存庫根目錄開 PowerShell，將圖片和輸出父目錄換成自己的路徑。只下載 Skills ZIP 也能在解壓後、看得到兩個技能資料夾的那一層執行。詳見 [完整製作與驗收指令](docs/TUTORIAL.md#用-powershell-製作)。

```powershell
$art = 'D:\Art\角色立繪.png'
uv run --no-project --script .\vt-live2d\scripts\make_vts.py "$art" --out 'D:\Art\Results' | Tee-Object -Variable buildLog
if ($LASTEXITCODE -ne 0) { throw '製作未完成，請看上方錯誤；不要拿上一包當成果。' }
$zip = ($buildLog[-1] | ConvertFrom-Json).zip
```

- 預設自動尋找本機已安裝的 Cubism Core，不需要其他角色模型。`--fetch` 可預先下載並驗證權重；`--offline` 只用已快取的權重。完整離線方式、顯示環境及來源見[執行說明](vt-live2d/references/onepic.md)。
- 若要讓本次交付額外通過實機讀入，確認 VTS 已關閉並在命令尾端加 `--test-vts`。這是可選的 Windows 隔離測試，不會關閉正在使用的 VTS。預設只用 Core 讀回和渲染。
- 以最後一行 JSON 的 `zip` 和 `report` 為準。重跑另建交付目錄，不會蓋掉舊版。驗證失敗不出新 ZIP。

| 產物 | 用途 |
|---|---|
| `OnePic-*.zip` | 角色運行包：`.moc3`、圖集、圖示、模型參照、參數表、物理與 VTS 面捕設定 |
| `design/` | 獨立 PNG 圖層、補繪底圖、分區及定位資訊 |
| `review/` | 6.4 秒 MP4 與測試參數、九格表情、全身和三色背景檢查圖。影片使用合成輸入，不放進模型包 |
| `report.json` | 來源和輸出 SHA-256、網格與姿勢測試、實機測試狀態 |

**[匯入與面捕校正](docs/TUTORIAL.md#匯入角色)**：把 `OnePic-*.zip` 解壓後的同名模型目錄放入 `VTube Studio_Data\StreamingAssets\Live2DModels`，再選擇模型、開啟自己的追蹤裝置並校正。參閱 [VTS 模型匯入](https://github.com/DenchiSoft/VTubeStudio/wiki/Loading-your-own-Models)。肩頸、腰胯、髮尾、衣料與下擺的動作來自臉部角度、位置及物理，並不是全身或手指動捕。

## 如何驗收

```powershell
# 接續上方的 PowerShell。若另開視窗，先把 $zip 和 $art 設為模型包及原圖的實際路徑。
$report = Join-Path (Split-Path -Parent $zip) 'report.json'
uv run --no-project --python 3.12 python -B -X utf8 .\vt-live2d-qa\scripts\audit_onepic.py "$zip" --report "$report" --source "$art" --evidence
if ($LASTEXITCODE -ne 0) { throw '驗收未通過，請先檢查錯誤。' }
```

只有角色 ZIP 時，看 [單包檢查](docs/TUTORIAL.md#核對成品)。檢查器只用 Python 3.8+ 標準庫，不在陌生的 ZIP 上執行原生程式。`ONEPIC_STATIC_OK`、Core 重繪、隔離 VTS 載入和真人面捕是四種不同的證據。

### 六款示範的實測結果

| 測試 | 結果 |
|---|---|
| 單張立繪 → 模型 | 三款全身、三款半身，包含透明及非透明背景。六包皆已核對原圖、角色包、報告和檢查檔的雜湊。 |
| 幾何與接縫 | 總計 1,575 個姿勢、144 次接縫檢查，受測內部區域沒有新增透明洞。髮梢、眼角和衣領仍要看實際渲染。 |
| Windows VTube Studio 1.35.10 | 六包各自通過隔離載入。六包均無快捷鍵動作，選單圖示及表情對照來自這批模型。 |

**驗收範圍**：數字只計入本頁展示的六款，不代表任意輸入都能成功。動作預覽由合成參數驅動，並非真人面捕。公開版只附示範圖示和靜態檢查圖，不含原始立繪、角色包、影片、個人設定、Core 或 AI 權重。

## 既有角色與測試

[單圖製作技術說明](vt-live2d/references/onepic.md) · [模型驗收規格](vt-live2d-qa/references/onepic.md) · [常見問題](docs/TUTORIAL.md#常見問題)

- [`$vt-live2d`](vt-live2d/SKILL.md) 也能接續既有角色。歷史 VT-fullbody 工作區用 [brief.py](vt-live2d/scripts/brief.py) 讀交付紀錄和雜湊以確認版本，不以檔案日期推算。
- [`$vt-live2d-qa`](vt-live2d-qa/SKILL.md) 可檢查 ZIP、比對同輸入動作。OnePic 用 [audit_onepic.py](vt-live2d-qa/scripts/audit_onepic.py)，原 VT-fullbody 系列保留 [audit_vts.py](vt-live2d-qa/scripts/audit_vts.py) 和 [motion_probe.py](vt-live2d-qa/scripts/motion_probe.py)。其他單模型包只能用 `audit_vts.py --layout-only` 初查參照。歷史工具需要對應原專案；單圖工具不需要 `D:\VT`。
- [公開回歸測試](tests/test_onepic.py) 使用合成幾何資料。若有自己的交付批次，設定 `ONEPIC_TEST_ROOT` 便可比對報告及成員；另設 `ONEPIC_REQUIRE_VTS=1` 要求每包具備隔離測試記錄。
- [打包工具](tools/package_skills.py) 只採指定的 28 個技能檔案。圖文教學與示範圖存放在 `docs/`，不會打包進技能 ZIP。修改後用 `--write` 重建 ZIP 並更新下方雜湊。

```powershell
uv run --no-project --script .\tests\test_onepic.py
python -B .\tools\package_skills.py
Get-FileHash -Algorithm SHA256 -LiteralPath .\VT-Live2D-Skills.zip
```

SHA-256：`C058C9D253182A94E215CC54668275E47B61827D8405455EFE3A12828CECC0FF`
