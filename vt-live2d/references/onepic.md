# OnePic 1.0｜一張立繪製成 VTube Studio 模型

入口：[make_vts.py](../scripts/make_vts.py)。唯一必要的創作素材是一張角色圖。**新建模型**，不是鏤空貼圖套在原專案的骨架上。此流程不需要舊模型、使用者提供的 PSD、影片或 API 金鑰。需要執行環境和本機可用的 Cubism Core；不是任意圖片保證成功的線上轉檔服務。

## 看圖與準備

- 適合單人的日系 2D 角色，正面或微側、雙眼睜開可見、看得到下顎和嘴角，閉嘴或微笑，至少露出肩膀。全身連動請提供含腳底的完整立繪。半身圖做半身模型，不生成圖外的腿。背景以透明為佳，也能處理純色或有背景的圖。
- 可讀單幀 PNG、JPEG 或 WebP，檔案 ≤96 MiB、短邊 ≥256 px、≤48 MP。處理畫面長邊上限 1,984 px，縮放後兩眼中心間距須 ≥38 px，建議 ≥70 px。多人、側臉、大張嘴、眼罩、嚴重遮擋、強烈透視、細密半透明薄紗或相近色背景都可能失敗。不要把一張直播畫面或表情表當成乾淨立繪。
- 已實測的主路徑是 Windows 64 位元、Steam 版 VTube Studio、OpenGL 3.3 以上的桌面顯示環境和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。依 [單檔腳本規格](https://docs.astral.sh/uv/guides/scripts/) 使用獨立 Python 3.12 環境，避免污染既有 Python。不要用系統 Python 3.8 直接跑製作器。純 CPU 可以跑推論；渲染檢查仍需 OpenGL。
- 預設查本機 Steam 安裝路徑與函式庫。找不到 Core 時傳 `--core "完整可信路徑\Live2DCubismCore.dll"`，或設定 `VT_CUBISM_CORE`。僅使用自己有權使用、來源可信的本機安裝。不要從陌生 ZIP、立繪旁或來路不明網站載入 DLL。

## 一次執行

以下從**想留存交付檔的工作區**執行。腳本和圖片都可以用完整路徑；不在 VTS 安裝目錄、技能目錄或公開儲存庫內製作私人角色。

```powershell
$base = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { "$HOME\.codex" }
$make = Join-Path $base 'skills\vt-live2d\scripts\make_vts.py'
$art = 'D:\Art\角色立繪.png'
uv run --no-project --script "$make" "$art"
```

安裝前在下載的儲存庫可改用 `uv run --no-project --script .\vt-live2d\scripts\make_vts.py "D:\Art\角色立繪.png"`。以程式最後一行 JSON 的 `zip` 和 `report` 為準，切勿靠檔案日期猜。

| 選項 | 效用 |
|---|---|
| `--out "D:\Output"` | 指定交付的父資料夾。預設 `.\OnePic-results`。只建立新目錄，重複執行追加流水號，不覆蓋舊模型。 |
| `--fetch` | 先快取並校驗所有權重，可不給圖片。若只需透明圖，直接製作可省略去背權重。首次使用 uv 還會下載 Python／套件。 |
| `--cache DIR` | 改權重位置；預設 `~/.cache/vt-onepic`，亦可用 `VT_ONEPIC_CACHE`。錯誤大小或 SHA-256 一律拒載。 |
| `--offline` | 不抓取缺少的模型權重。套件也要離線時，先用相同腳本預熱 uv，然後用 `uv run --offline --no-project --script "$make" "$art" --offline`。 |
| `--device auto` | 預設。已安裝相容 CUDA 版 Torch 且空閒顯存足夠時才用 GPU；另有 `cpu`、`cuda`。CUDA 精度與 CPU 不同，兩者不承諾相同雜湊。 |
| `--test-vts` | 額外實開隔離的 Windows VTS 副本，要求實機讀入、參數數目與設定存回一致。僅在明確要測、可信安裝且 VTS 已關閉時用。不可強關現有程式。 |
| `--no-movie` | 省略 MP4 和逐幀參數，仍須通過 Core 和靜態圖面檢查。不能把略過的項目當作已測。 |

**本機模式**：預設不啟動 VTS，也不把立繪傳給外部服務。四份權重合計 1,521,856,968 bytes，程式只下載固定版本檔案，逐檔比對長度與 SHA-256。需另外預留套件、RAM、顯示記憶體和輸出空間。`--test-vts` 另需暫存應用程式副本的空間。信任自動偵測的 Steam 路徑前先確認來源。

## 產物及匯入

1. 每次產生 `OnePic-<12位識別碼>/`。角色包是裡面的 `OnePic-*.zip`，不是公開的 `VT-Live2D-Skills.zip`。先完成 [配套驗收](../../vt-live2d-qa/references/onepic.md)。驗收失敗沒有正式 ZIP；可能留有檢查中間檔或錯誤訊息，供下一輪診斷。
2. ZIP 中只有一層同名模型目錄，含 `.moc3`、`.model3.json`、`.cdi3.json`、`.physics3.json`、`.vtube.json`、`icon.png` 與至少一張 2048×2048 RGBA 貼圖。將**解壓後這一層目錄**放到 VTS 的 `VTube Studio_Data\StreamingAssets\Live2DModels`，再選模型。避免多套一層資料夾；同名已存在時請勿覆寫已校正設定。詳見 [VTube Studio 載入說明](https://github.com/DenchiSoft/VTubeStudio/wiki/Loading-your-own-Models)。
3. `design/` 有裁切圖層、材質編號圖、移除活動五官後的底圖和 `parts.json`。圖層框是來源座標；用程序生成的局部筆觸由變形網格定位。`review/` 有動態 MP4、逐幀測試參數、表情、全身和三色底邊緣圖。`report.json` 記錄來源、模型、證據雜湊、設定、數值及測試層級。以上在 ZIP 之外，均是私有素材，不要提交到公開庫。
4. 交付的是**可執行的運行模型**和拆件，不是可在 Cubism Editor 逐點編輯的 `.cmo3` 或分層 PSD。面捕對應已設定；實際使用者仍須在自己的 VTS 選擇鏡頭、開啟追蹤和校正中立臉。面捕驅動的重心與衣服反應不是全身骨架定位、手指追蹤或任意姿勢生成。

## 內部流程與修復定位

| 階段 | 找哪裡 | 重點 |
|---|---|---|
| 去背、臉部與分區 | [inputs](../scripts/onepic/inputs.py)、[parsing](../scripts/onepic/parsing.py) | 處理 EXIF、來源透明度或 IS-Net；背景符合邊緣顏色模型才做去色溢。偵測單臉、28 點、19 種材質分數，按眼線建立旋轉座標。 |
| 拆件、補繪 | [layers](../scripts/onepic/layers.py)、[features](../scripts/onepic/features.py) | 語義分區搭配五官／肩胯錨點。向被遮擋面延續筆色、反射鄰近材質並平滑；補眼下皮膚和嘴部，依原圖建立閉眼睫毛、口腔、舌色和獨立牙齒，高色度下唇保留。只補活動會露出的局部，不聲稱復原原畫被擋住的完整形體。 |
| 建模、寫檔 | [rigging](../scripts/onepic/rigging.py)、[moc](../scripts/onepic/moc.py) | 建立網格、UV、遮罩、分層變形器及參數關鍵形；每張圖重新計算。新寫 MOC3 4.00 子集，不借用舊角色的二進位。 |
| 接線、物理 | [package](../scripts/onepic/package.py) | 左右眼獨立、虹膜受眼皮遮罩、微笑與開口是不同軸。臉轉向與位置分開，連到肩、重心、髮、布料、袖口與下擺。以可見部位決定從屬通道；禁用熱鍵、音量替代、待機循環和整體畫面平移。 |
| 自測 | [qa](../scripts/onepic/qa.py)、[render](../scripts/onepic/render.py)、[motion](../scripts/onepic/motion.py)、[smoke](../scripts/onepic/smoke.py) | [Cubism Core 結構確認](https://docs.live2d.com/en/cubism-sdk-manual/moc3-consistency/)後由實際頂點重繪。影片只用於診斷，物理為近似值。隔離實機為可選附加檢查。 |

- `ONEPIC_FAIL`：先看拒絕在哪步，保留原圖和失敗證據。找不到 OpenGL 時修桌面繪圖環境；不要跳過驗證或改成截圖冒充。人臉辨識不足時改用清晰的正面立繪，勿調低信心門檻。未提供足夠素材時不能宣稱做完。
- `--test-vts` 在指定輸出父目錄內建立一次性的應用程式副本，排除個人模型、外掛權限、設定、素材和背景；獨立建立設定，關閉相機自啟、麥克風、API 及串流，在隱藏視窗載入後關閉這個子行程。只保存核對摘要，暫存副本隨測試清理。若安裝結構或日誌格式不符，測試會失敗，勿將離線結果誤報為實機成功。

## 外部依賴與來源

二進位、權重和第三方程式均不隨技能壓縮檔分發。各來源的授權、使用情境和商用條件請分別核對；不代表與原作者、Live2D 或 VTube Studio 有合作或背書。權重的精確版本、路徑和 SHA-256 見 [MODELS](../scripts/onepic/inputs.py)。

- 角色偵測與定位：[deepghs/anime_face_detection](https://huggingface.co/deepghs/anime_face_detection)、[anime-face-detector](https://github.com/hysts/anime-face-detector)、[HRNetV2 權重](https://huggingface.co/hysts/anime-face-detector-hrnetv2)。
- 背景與分件：[skytnt/anime-seg](https://huggingface.co/skytnt/anime-seg)、[See-through](https://github.com/shitagaki-lab/see-through)、[l2d_sam_iter2](https://huggingface.co/24yearsold/l2d_sam_iter2)、[Segment Anything](https://github.com/facebookresearch/segment-anything)。
- 格式參考：[MOC3 區段資料](https://github.com/AyagamiDev/docs/blob/main/model/moc3_file_format.md)、[版面說明](https://github.com/MangoLion/stretchystudio/blob/master/docs/live2d-export/MOC3_FORMAT.md)。原生讀回只用本機已安裝的 Core。
