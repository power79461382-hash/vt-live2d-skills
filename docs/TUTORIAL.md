# 從一張立繪到 VTube Studio 面捕

[回到首頁](../README.md) · [看六款成品](GALLERY.md) · [下載 Skills ZIP](../VT-Live2D-Skills.zip?raw=1)

這份教學使用 **Windows 64 位元、Steam 版 VTube Studio（VTS）和 OnePic 1.0**。先做出角色，再用自己的攝影機校正。製作時不必開相機，也不需要分層 PSD、既有模型或參考影片。

| 你現在手上有什麼？ | 從這裡開始 |
| --- | --- |
| 一張立繪，想交給 Codex 做 | [選圖](#選擇立繪) → [安裝](#安裝工具) → [用 Codex 製作](#用-codex-製作) |
| 一張立繪，不想用 Codex | [選圖](#選擇立繪) → [安裝](#安裝工具) → [用 PowerShell 製作](#用-powershell-製作) |
| 已經拿到 `OnePic-*.zip` | [核對成品](#核對成品) → [匯入角色](#匯入角色) → [校正面捕](#校正面捕) |
| 角色沒反應、有殘影或製作失敗 | [看懂三張檢查圖](#看懂三張檢查圖) · [嘴巴不動](#排查嘴巴不動) · [頭髮與重心](#排查頭髮與重心) · [常見問題](#常見問題) |

> **先分清兩種 ZIP。** `VT-Live2D-Skills.zip` 是製作工具，解壓給 Codex 或 PowerShell 使用。`OnePic-xxxxxxxxxxxx.zip` 才是給 VTS 的角色包。想連教學和範例圖一起留存，可在儲存庫首頁選 **Code → Download ZIP**，解壓後閱讀 `docs/`。

## 選擇立繪

- **一張圖、一個人。** 正面或微側、睜眼、嘴巴自然閉合或微笑，看得清眼角、嘴角和下巴，至少畫到肩膀。臉上有字幕、手掌擋嘴、閉眼、多人合照或表情表都不適合。
- **要全身連動，就保留雙腳。** 腰部以上的立繪會做成半身模型，不會補出畫面以外的腿。透明 PNG 最方便，單色或場景背景也可試。避免頭髮與背景完全同色。
- **臉部清晰度比畫布大小重要。** 長邊超過 1,984 px 會先縮小，再定位人臉。處理後雙眼中心距離至少要有 38 px，建議 70 px 以上。若人物只佔畫布一小角，先裁掉多餘留白，保留頭髮、手和腳。
- **檔案條件：**單幀 PNG、JPEG 或 WebP，最多 96 MiB、4,800 萬像素，短邊至少 256 px；寬高比須大於 0.18 且小於 3.2。

以 [六款示範](GALLERY.md) 為例，星圖長袍和森林禮服的原圖都是 1024 × 1536，處理後的眼距卻分別是 57.9 px 和 73.0 px。**首頁的正方形圖示是成品頭像，不是用來製作角色的立繪。**

## 安裝工具

### 兩種做法都需要

1. 安裝 [Steam 版 VTube Studio](https://store.steampowered.com/app/1325860/VTube_Studio/)。確認本機能正常開啟，再關閉程式。OnePic 會尋找本機安裝的 Cubism Core，不需要從其他網站下載 DLL。
2. 依照 [uv 官方安裝說明](https://docs.astral.sh/uv/getting-started/installation/) 安裝 uv。Windows 已有 WinGet 時，可以在 PowerShell 執行 `winget install --id=astral-sh.uv -e`。安裝後重開 PowerShell，輸入 `uv --version`，應看到版本號。
3. 下載 [VT-Live2D-Skills.zip](../VT-Live2D-Skills.zip?raw=1)，按右鍵選「全部解壓縮」。請在一般工作資料夾操作，不要把工具放到 VTS 的角色目錄。
4. 打開解壓後的資料夾。**看到下面兩個資料夾並排的那一層，就是工具根目錄。** 如果下載的是完整儲存庫，旁邊還會有 `README.md` 和 `docs/`，不必再把裡面的技能 ZIP 重複解壓。

```text
工具根目錄/
├─ vt-live2d/
│  ├─ SKILL.md
│  └─ scripts/
│     ├─ make_vts.py
│     └─ onepic/            ← 不要只複製 make_vts.py
└─ vt-live2d-qa/
   ├─ SKILL.md
   └─ scripts/
      └─ audit_onepic.py
```

第一次執行 [uv 單檔腳本](https://docs.astral.sh/uv/guides/scripts/) 會準備 Python 3.12 和相依套件。製作器按需下載權重，四份合計約 **1.52 GB**，不含 Python、套件與成品空間。可用 CPU 推論，畫面驗收仍需要支援 OpenGL 3.3 的桌面顯示環境。

<details>
<summary>選做：比對安裝包的 SHA-256</summary>

在放置 `VT-Live2D-Skills.zip` 的資料夾開 PowerShell，執行：

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath '.\VT-Live2D-Skills.zip'
```

將 `Hash` 與 [首頁末尾](../README.md) 的版本雜湊比對。這是**技能安裝包**的雜湊，不適用於 GitHub 自動產生的原始碼 ZIP 或角色 ZIP。

</details>

## 用 Codex 製作

不使用 Codex 可跳到 [PowerShell](#用-powershell-製作)。**若已安裝且兩個技能都能選到，直接從第 3 步開始。**

1. 把 `vt-live2d`、`vt-live2d-qa` 兩個完整資料夾放進 Codex 的使用者技能目錄。本版實測使用 `%USERPROFILE%\.codex\skills`；自訂 `CODEX_HOME` 時用其下的 `skills`。可把路徑貼到檔案總管網址列。若已經有同名資料夾，先比較版本，別直接覆寫自行修改的檔案，也不要重複安裝到多處。參考 [Codex 技能安裝位置](https://github.com/openai/codex/blob/main/codex-rs/skills/src/assets/samples/skill-creator/SKILL.md)。
2. 用下面的 PowerShell 核對安裝層級。四行都應顯示 `True`。如果不對，檢查是否多包了一層 `VT-Live2D-Skills`。

```powershell
$base = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skills = Join-Path $base 'skills'
Test-Path -LiteralPath "$skills\vt-live2d\SKILL.md" -PathType Leaf
Test-Path -LiteralPath "$skills\vt-live2d\scripts\make_vts.py" -PathType Leaf
Test-Path -LiteralPath "$skills\vt-live2d-qa\SKILL.md" -PathType Leaf
Test-Path -LiteralPath "$skills\vt-live2d-qa\scripts\audit_onepic.py" -PathType Leaf
```

3. 在 Codex 開啟準備存放成品的工作資料夾，另開對話。輸入 `$`，確認能選到 `vt-live2d` 和 `vt-live2d-qa`。附上立繪，或寫出 Codex 可讀的本機圖片路徑。下面這段是**對 Codex 說的話，不是 PowerShell 指令**：

> `$vt-live2d 用這一張立繪做 VTube Studio 模型。保留原本的臉型、髮色和服裝，自動拆件、補繪、建模、綁定面捕和物理。檢查微小開口、左右眨眼、轉頭、髮絲、衣料和重心，修正後重新驗收，給我角色 ZIP、動態預覽和 report.json。不要啟用相機或麥克風。`

4. 想額外驗證 VTS 真的讀得進去，先正常關閉 VTS，再補上：「**使用 `--test-vts` 跑一次隔離載入，請分開標示載入結果和未測的真人面捕。**」若只想檢查已有成品，可對 Codex 說：

> `$vt-live2d-qa 請唯讀檢查這個 OnePic ZIP 和同資料夾的 report.json、design、review，對照來源立繪。指出失敗的部位與幀號，不修改模型。`

完成後直接往下看 [核對成品](#核對成品)，不用為了驗收再製作一次。

## 用 PowerShell 製作

**不需要 Codex 或 API 金鑰。** 製作器在本機處理立繪；首次下載的是套件與權重。若不想將圖附到任何對話，直接走這條路。

在工具根目錄的檔案總管網址列輸入 `pwsh` 開啟 PowerShell 7，或在該資料夾按右鍵選「在終端機中開啟」。以下區塊請在**同一個 PowerShell 視窗**依序執行。

### 第一步：確認入口與版本

```powershell
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$make = (Resolve-Path -LiteralPath '.\vt-live2d\scripts\make_vts.py').Path
$qa = (Resolve-Path -LiteralPath '.\vt-live2d-qa\scripts\audit_onepic.py').Path
uv run --no-project --script "$make" --version
if ($LASTEXITCODE -ne 0) { throw '製作器無法啟動。請先確認 uv 和網路。' }
```

應看到 `OnePic 1.0`。若 `Resolve-Path` 報錯，先回到 [工具目錄示意圖](#安裝工具) 比對所在層級。

### 第二步：只指定一張圖

將第一行換成自己的立繪完整路徑。路徑有空白也要保留引號。預設把結果放到個人目錄的 `OnePic-results`，不會自動安裝到 VTS。若要測試隔離載入，請先關閉 VTS，再把 `$testVts` 改為 `$true`。

```powershell
$art = 'D:\Art\角色立繪.png'
$out = Join-Path $HOME 'OnePic-results'
$testVts = $false

if (-not (Test-Path -LiteralPath $art -PathType Leaf)) { throw "找不到立繪：$art" }
$extra = @()
if ($testVts) { $extra += '--test-vts' }
uv run --no-project --script "$make" "$art" --out "$out" @extra | Tee-Object -Variable buildLog
if ($LASTEXITCODE -ne 0) { throw '製作未完成。請看第一個錯誤，不要改拿舊成品。' }
$result = $buildLog[-1] | ConvertFrom-Json
$zip = $result.zip
$report = $result.report
$folder = Split-Path -Parent $zip
$result | Format-List status, zip, report, poses, vts
```

畫面會依序顯示定位、分區、補繪和網格、重讀模型及渲染、驗證及寫檔。成功時 `status` 是 `CORE_AND_PREVIEW_OK`，`zip` 是要匯入的檔案。`vts: not_run` 只代表沒要求額外開啟 VTS，不是製作失敗。

### 第三步：核對原圖和交付包

```powershell
uv run --no-project --python 3.12 python -B -X utf8 "$qa" "$zip" --report "$report" --source "$art" --evidence
if ($LASTEXITCODE -ne 0) { throw '驗收未過。保留這次資料夾，先不要匯入。' }
Get-ChildItem -LiteralPath "$folder" | Select-Object Name
```

檢查器應回傳 `ONEPIC_STATIC_OK`，且 `report_matched`、`source_matched`、`evidence_matched` 都為 `true`。這一步比對角色包、立繪和旁邊的拆件／預覽證據，不會打開 VTS。如果手上只有一份角色 ZIP，請看下方的 [單包檢查](#核對成品)。

<details>
<summary>選做：預先下載、完全離線、指定 Core、減少預覽檔案</summary>

先在有網路時使用**相同腳本路徑**準備環境，並驗證四個權重。預設權重目錄是 `%USERPROFILE%\.cache\vt-onepic`。

```powershell
uv run --no-project --script "$make" --fetch
if ($LASTEXITCODE -ne 0) { throw '權重尚未備妥。' }
uv run --no-project --python 3.12 python --version
```

要離線製作，把第二步以 `uv run` 開頭的**整行**換成下面這行。第一個 `--offline` 管 uv，第二個管製作器下載權重。驗收時也可把第三步的 `uv run` 改為 `uv run --offline`。

```powershell
uv run --offline --no-project --script "$make" "$art" --out "$out" --offline @extra | Tee-Object -Variable buildLog
```

- 找不到 Core：在第二步執行前加入 `$extra += @('--core', '本機可信安裝的完整 DLL 路徑')`，位置通常是 `VTube Studio_Data\Plugins\x86_64\Live2DCubismCore.dll`。不要從陌生模型包拿 DLL。
- 顯示記憶體不足時可加入 `$extra += @('--device', 'cpu')`。只需三張檢查圖時可加入 `$extra += '--no-movie'`；這會略過 MP4 和逐幀 JSON，不能算已看過影片。
- 上述 `$extra` 設定要放在 `$extra = @()` **之後、製作指令之前**。更多選項見 [製作器技術說明](../vt-live2d/references/onepic.md)。

</details>

## 核對成品

<details>
<summary>只有一份 OnePic 角色 ZIP，沒有原圖和報告？點此展開單包檢查。</summary>

不必重新建模。先準備上面的工具和 uv，在工具根目錄開 PowerShell，把第一行換成你的角色 ZIP。請用**最初的 OnePic 交付檔**，不是在 VTS 另存後自行壓回去的版本。

```powershell
$existingZip = 'D:\Art\OnePic-a1b2c3d4e5f6.zip'
uv run --no-project --python 3.12 python -B -X utf8 '.\vt-live2d-qa\scripts\audit_onepic.py' "$existingZip"
if ($LASTEXITCODE -ne 0) { throw '單包檢查未通過。' }
```

看到 `ONEPIC_STATIC_OK`，且三個 `*_matched` 均為 `false` 是正常的：此模式只查 ZIP 內部，沒有拿外部證據比對。這不代表其他來源的任意模型可安全載入。若你只有 ZIP，通過後可直接看 [匯入角色](#匯入角色)。

</details>

打開這次 `zip` 所在的資料夾。以下的 `a1b2c3d4e5f6` 是示意識別碼，你的檔名會不同。重跑會另建資料夾，請依照本次回傳的完整路徑，不要依修改日期猜。

```text
OnePic-a1b2c3d4e5f6/
├─ OnePic-a1b2c3d4e5f6.zip     ← 只有這份是角色包
├─ report.json                  ← 來源、輸出雜湊與驗收數據
├─ design/
│  ├─ layers/                   ← 獨立部件 PNG
│  ├─ underpaint.png            ← 補繪後的底圖
│  ├─ material-ids.png          ← 材質分區
│  └─ parts.json                ← 定位點、圖層、網格及參數資訊
└─ review/
   ├─ expressions.png           ← 九種表情與轉頭
   ├─ body.png                  ← 左、中、右三個姿勢
   ├─ edges.png                 ← 深、淺、綠色背景的邊緣
   ├─ motion.mp4                ← 預設 6.4 秒的合成輸入預覽
   └─ motion.json               ← 對應的逐幀參數
```

**先留著整個資料夾。** 透明接縫或臉部殘影通常要對照原圖、`design/` 和 `review/` 才能定位。補繪只延續動作露出來的區域，不是把所有被遮擋的設計還原成完整 PSD。改動 `design/layers` 裡的 PNG 也不會自動更新已經打包的角色。

| 看到的結果 | 能確認的事 | 還要做什麼 |
| --- | --- | --- |
| `CORE_AND_PREVIEW_OK` | Cubism Core 讀回新模型，通過幾何和渲染檢查 | 看實際表情、身體接合及髮絲邊緣 |
| `ONEPIC_STATIC_OK` | 檢查器通過結構與接線核對 | 只把本次傳入並核對的資料算作已驗證 |
| `NATIVE_LOAD_OK` | 可選的隔離 VTS 載入及設定回讀通過 | 仍需匯入自己的 VTS 並校正 |
| 真人面捕測試 | 自己的追蹤裝置確實能帶動這一版角色 | 分別確認小幅說話、眨眼和換向 |

若製作中斷，可能留有中間檔。**沒有這次成功回傳的角色 ZIP，就不要把資料夾自行壓縮當成品。**

## 看懂三張檢查圖

下方三張圖都由 Cubism Core 繪製，取自另外生成的示範角色，不是真人面捕或 VTS 視窗截圖。用自己的成品跟著檢查時，打開同一輪輸出的 `review/` 資料夾。

### 1. 表情：先看小幅變化

[![書店店員的九格表情檢查，包含兩眼閉合、半開、單眼、視線、口形和轉頭](images/expressions.png)](images/expressions.png)

| 左欄 | 中欄 | 右欄 |
| --- | --- | --- |
| 中立，和原圖比臉型 | 閉眼，看有沒有殘留瞳孔 | 半開，看虹膜是否被壓扁、小開口是否可見 |
| 單眼，檢查另一眼是否被帶動 | 斜看，檢查視線是否跑出眼眶 | 說話，檢查是否出現兩條嘴線 |
| 大笑，看牙齒及嘴角 | 一側轉頭，看下巴和臉側 | 反向轉頭並開口，看唇形是否飄移 |

### 2. 全身：用腳底當參照

[![森林禮服的三個姿勢，用相同鏡位比較頭、肩、腰帶、裙襬和鞋底的位置](images/body.png)](images/body.png)

先看中間，再看兩邊。這三格的鏡位相同。**鞋底位置相對穩定、肩線與腰帶有不同位移**，才能和整張貼圖左右平移區分。留意袖口、腋下和捲髮與衣領的交界是否露底。半身圖請比較肩頸、領口和衣料，不必找畫面外的腳。

### 3. 邊緣：同一束頭髮換三種底色

[![沙漠領航員的銅紅馬尾和肩線：上下兩列為相反姿勢，從左至右是深、淺、綠三種底色](images/hair-check.png)](images/hair-check.png)

打開 `review/edges.png`。先沿同一列看畫面右側馬尾和肩章之間的空隙：深底容易發現白霧，淺底適合找深邊，綠底適合找漏色。再上下比較，確認髮尾換方向時沒有撕裂、接點沒有突然分開。**不要把畫師本來就畫的高光當成去背瑕疵。**

最後播放 `review/motion.mp4`，暫停在眨眼、換向和停止的前後幾幀。左邊看身體、右邊看臉。若只有某一瞬間出現破綻，記下時間與方向，例如「2.5 秒往右轉時左側髮尾出現白邊」。影片只用來檢查，不放進模型 ZIP，也不會在直播時循環播放。

## 匯入角色

1. 在 VTS 開啟設定第一頁，找 **Open data folder**，再進入 `Live2DModels`。也可以從 Steam 的 VTube Studio 安裝目錄進入 `VTube Studio_Data\StreamingAssets\Live2DModels`。參考 [官方模型匯入說明](https://github.com/DenchiSoft/VTubeStudio/wiki/Loading-your-own-Models)。
2. 在其他資料夾解壓 **角色 ZIP**。找到直接包含 `.model3.json`、`.vtube.json` 和 `icon.png` 的那個資料夾，將它**整個複製**進 `Live2DModels`，不要拆散，也不要把外面那層交付目錄搬進去。
3. 若同名資料夾已存在，先停下來核對版本，保留原本校正過的設定。複製完成後重新啟動 VTS，在模型選單選擇自己的角色圖示。下圖是正確層級：

```text
Live2DModels/
└─ OnePic-a1b2c3d4e5f6/
   ├─ OnePic-a1b2c3d4e5f6.model3.json
   ├─ OnePic-a1b2c3d4e5f6.vtube.json
   ├─ OnePic-a1b2c3d4e5f6.moc3
   ├─ OnePic-a1b2c3d4e5f6.physics3.json
   ├─ OnePic-a1b2c3d4e5f6.cdi3.json
   ├─ icon.png
   └─ OnePic-a1b2c3d4e5f6.2048/
      └─ texture_00.png
```

貼圖可能多於一張，請整個保留。如果出現 `Live2DModels\OnePic-…\OnePic-…\*.model3.json`，就是多放了一層。OnePic 已提供 `.vtube.json`。若 VTS 提示重新自動設定，先檢查是否漏掉該檔；不要直接用通用 Auto-Setup 取代本模型的映射。

## 校正面捕

以下是 **PC 網路攝影機** 的操作。若使用手機追蹤，先依 [VTS 官方入門](https://github.com/DenchiSoft/VTubeStudio/wiki/Getting-Started) 完成裝置連線，再做同一份試動清單。

1. 在 VTS 設定第二頁選好攝影機，開啟 **Camera ON**。坐在平常直播的位置，讓眼睛和嘴角都看得清楚。
2. 正對鏡頭、雙眼自然睜開、嘴唇輕合，不要刻意微笑或抬下巴，按 **Calibrate**。如果改變了位置或鏡頭角度，先重新校正。
3. 不按快捷鍵，不播放動作檔，連續做下面的動作。以你自己的即時畫面判斷，不能只看預覽影片。設定位置參考 [官方相機校正](https://github.com/DenchiSoft/VTubeStudio/wiki/Getting-Started#calibrating-the-camera)。

| 時間 | 真人動作 | 看角色哪裡 |
| --- | --- | --- |
| 0–5 秒 | 正視鏡頭，閉嘴放鬆 | 嘴能閉合，臉不持續歪向一邊 |
| 5–10 秒 | 小聲說「一、二、三」，再張大嘴 | 小開口和大開口有差別，停下後沒有第二條唇線 |
| 10–15 秒 | 自然眨眼，再試單眼 | 眼皮遮住虹膜；若裝置同步雙眼，先查輸入是否能獨立分辨 |
| 15–20 秒 | 慢慢左右轉頭，再點頭 | 下巴和臉頰不扭曲，肩頸有跟隨 |
| 20–25 秒 | 身體微微移向左邊再向右 | 重心、髮尾、袖口和可見的下擺有連動 |
| 25–30 秒 | 停在中間，放鬆 | 頭髮和衣料逐漸停穩，不會不停來回抽動 |

全身模型的肩頸、腰胯和衣料是**面捕輸入搭配物理**產生的連動。這和直接追蹤手指或腿部是兩回事，並不會因為你抬手就精準還原手勢。

## 排查嘴巴不動

在 VTS 的 **Model Settings** 找到嘴部映射，先看輸入，再看輸出。`MouthOpen` 控制開合，`MouthSmile` 控制嘴角，兩者不能互相替代。詳見 [VTS 參數設定](https://github.com/DenchiSoft/VTubeStudio/wiki/VTS-Model-Settings#vts-parameter-setup)。

| 觀察結果 | 下一步 |
| --- | --- |
| 說話時 `MouthOpen` 沒有變化 | 檢查裝置、取景、光線和校正。先確認 VTS 收到嘴部輸入，不必急著重畫嘴巴。 |
| 輸入有數值，`ParamMouthOpenY` 沒跟著變 | 檢查輸出是否選對、是否載入原包的 `.vtube.json`，以及輸入範圍有沒有被重設。 |
| 輸出會變，畫面仍有重影或嘴巴偏位 | 比對 `expressions.png` 的右上、右中與左下三格。若預覽也有問題，保留圖層和報告，回到拆件及綁定階段修正。 |
| 只有小幅說話不明顯 | 先記下閉嘴和自然說話時的輸入值。在副本上一次只調一項；平滑過高也會增加延遲。 |

本版預設 `MouthOpen` 輸入 0.014–0.70，對應 `ParamMouthOpenY` 的 0–1；`MouthSmile` 對應 `ParamMouthForm`。這是 [製作器的預設值](../vt-live2d/scripts/onepic/package.py)，不是每台鏡頭都必須使用的校正值。

## 排查頭髮與重心

先分開測兩個動作：**坐在原處轉頭**，然後**保持正視、整個人向旁邊移**。兩者使用不同輸入。以下是 [沙漠領航員示範](GALLERY.md) 的實際接線；不同立繪未必含有每個部件。

| 要測的動作 | VTS 輸入 → 模型參數 | 接著觀察 |
| --- | --- | --- |
| 原地左右轉頭 | `FaceAngleX` → `ParamAngleX` 和 `ParamBodyAngleX` | 頭先轉、肩膀跟隨，髮片有橫向反應 |
| 點頭 | `FaceAngleY` → `ParamAngleY` 和 `ParamBodyAngleY` | 馬尾和外套下襬有上下反應 |
| 不轉頭，只側移 | `FacePositionX` → `ParamTrackShiftX` | 重心移動、袖口和下擺跟隨；鞋底相對穩定 |
| 左右歪頭 | `FaceAngleZ` → `ParamAngleZ` 和 `ParamBodyAngleZ` | 比較馬尾、耳飾和肩線的相對位置 |

如果頭部會動、衣料和頭髮完全不動，先查看 `.physics3.json` 是否仍在角色資料夾、`.model3.json` 是否指向它，再看 VTS 的物理開關與強度。`ParamHairWave`、`ParamHairFloat`、`ParamWeightX` 是**物理輸出**，不需要再各綁一個攝影機輸入。若整個角色像一張紙平移，先看 `body.png` 比較肩線和腳底，再檢查是否錯用了整體模型位移。

## 分享前檢查

- **示範用角色要另做。** 從文字重新設計，別把直播角色當參考圖，也別拿原角色換色、換衣或只裁出頭像。教學中的每張圖，都應該能追溯到獨立的示範立繪。
- 公開前同時看首頁、圖庫與教學。除了 `icon.png`，動作對照、邊緣測試、表情圖、影片縮圖和截圖裡也會出現角色。對照每一張確認來源，再檢查圖片中繼資料、替代文字和連結。
- 分享操作步驟通常不需要原始立繪、圖層、模型 ZIP、影片或設定檔。不要整包上傳工作目錄；檢查實際要提交的檔案，以及下載包的內容。

## 常見問題

| 症狀或訊息 | 優先處理 |
| --- | --- |
| 找不到 `uv`，或直接執行 Python 出現缺套件 | 重開終端機，先查 `uv --version`。製作器要用 `uv run --no-project --script`，不要用未準備好的系統 Python。 |
| Codex 找不到技能 | 檢查兩個 `SKILL.md` 的路徑，確認沒有多包一層；另開對話重新檢查。也可以直接跑 PowerShell。 |
| `No installed Core found` | 確認 Steam 版 VTS 安裝完整。非預設路徑請用 `--core` 指定可信的本機 DLL。 |
| `Offline: missing` 或 `Unexpected cached file` | 前者需要連網執行 `--fetch`。後者表示大小或雜湊不符，先保留原檔，換全新 `--cache` 目錄重新取得；製作也要使用同一目錄。 |
| `More than one face`、`No clear anime face` 或 `Face too small` | 一次只留一個角色。確認雙眼、嘴角及下巴清楚，裁掉過多留白，必要時換原始高解析度圖。 |
| `No substantial foreground`、髮邊有霧 | 先檢查透明度和背景，優先使用乾淨的透明立繪。看 `edges.png`，分辨原畫高光和去背殘色。 |
| OpenGL 或繪圖環境錯誤 | 改在能使用 OpenGL 3.3 的桌面工作階段執行並檢查驅動。`--device cpu` 只改推論，不會略過渲染。 |
| `--test-vts` 失敗 | 檢查 VTS 是否已開啟、官方安裝位置和暫存空間。不要強制結束直播程式。略過此選項的結果只能算未做實機載入。 |
| 找不到角色、只看到圖示或模型沒有物理 | 先核對資料夾層級、圖集、`.physics3.json` 和 `.vtube.json`，再檢查物理是否開啟。不要只複製圖示。 |
| 嚴格驗收失敗 | 使用剛產出的原始 ZIP 及同一輪的報告、立繪和證據。VTS 可能另存設定，不要把它改寫後的目錄重新壓縮來比對。 |

回報問題時，附上**第一條錯誤、發生步驟、受影響部位和時間點**就有幫助。不必公開原始立繪、真人影片、完整模型或含個人路徑的日誌。

[回到首頁](../README.md) · [示範圖庫](GALLERY.md) · [製作器技術細節](../vt-live2d/references/onepic.md) · [驗收依據](../vt-live2d-qa/references/onepic.md)
