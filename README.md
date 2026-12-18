<p align="center">
  <strong>繁體中文</strong> · <a href="./README.zh-CN.md">简体中文</a> · <a href="./README.en.md">English</a> · <a href="./README.ja.md">日本語</a> · <a href="./MANUAL.th.md">คู่มือภาษาไทย</a>
</p>

<h1 align="center">UAV Downloader</h1>

<p align="center">
  JableTV、MissAV、SupJav、Hanime1、Huangguo 的桌面下載器與自動監控工具，內建 <strong>AI 生成字幕</strong>。<br />
  <strong>下載完成，自動補上 AI 字幕：</strong>日語音軌在本機辨識，可輸出日文、英文與繁中 SRT。<br />
  想自己瀏覽挑片，用 <strong>UAV Browser</strong>；想依分類持續追新，用 <strong>UAV Watcher</strong>。<br />
  <strong>真正的核心是無人值守：</strong>選好分類與排程後，自動找新片、跨站去重、下載並補上字幕。
</p>

<p align="center">
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Alos21750/UAV-Downloader?style=flat-square&label=release&color=ff5263" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader/releases"><img alt="Total downloads" src="https://img.shields.io/github/downloads/Alos21750/UAV-Downloader/total?style=flat-square&label=downloads&color=2ea44f" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader"><img alt="GitHub stars" src="https://img.shields.io/github/stars/Alos21750/UAV-Downloader?style=flat-square&logo=github&color=f5b942" /></a>
  <a href="./LICENSE"><img alt="Apache 2.0 license" src="https://img.shields.io/github/license/Alos21750/UAV-Downloader?style=flat-square" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader/pkgs/container/uav-downloader"><img alt="Docker amd64 and arm64" src="https://img.shields.io/badge/Docker-amd64%20%7C%20arm64-2496ed?style=flat-square&logo=docker&logoColor=white" /></a>
</p>

<p align="center">
  <strong><a href="https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Browser.exe">下載 UAV Browser</a></strong>
  ·
  <strong><a href="https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Watcher.exe">下載 UAV Watcher</a></strong>
  ·
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest">UAV Watcher portable ZIP（v3.1.0 起）</a>
  ·
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest">查看最新版本</a>
</p>

> [!TIP]
> **預設完全本地，不用 API Key，也不會上傳內容。** UAV Browser 與 UAV Watcher 可在影片下載完成後，自動建立播放器可切換的 `.ja.srt`、`.en.srt`、`.zh-TW.srt`，且不修改 MP4。需要時也可自行接入常見 LLM API；雲端模式只會把辨識後的字幕文字作為影音內容送出，另含必要的 API 驗證與一般連線資訊，絕不傳送影片或音訊。

<p align="center">
  <img src="./docs/assets/uav-browser.png" width="100%" alt="UAV Downloader UAV Browser v3.1.0 English dark interface with JableTV, MissAV and SupJav browse tabs" />
</p>

## 版本更新

[所有版本與下載檔](https://github.com/Alos21750/UAV-Downloader/releases)

### [v4.0.0](https://github.com/Alos21750/UAV-Downloader/releases/tag/v4.0.0) — 黃果最新作品、佇列搜尋與合併修復

修正黃果 AI 短劇與 AI 漫劇首頁誤報 0 筆。Watcher 按作品計算日期跳過次數，單部多集舊劇不會讓掃描提早結束。Browser 可用站名、片名、網址搭配狀態搜尋整份佇列，按 Esc 清除；NAS 可搜尋網址、狀態及解析度。合併時若本機 HLS 片段遺失、過短或檔頭異常，只補抓缺損片段一輪，仍不完整則保留可續傳資料。這不會解除來源站的 HTTP 403 限制。

### [v3.8.8](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.8) — 佇列更新更順，MissAV 不再把錯誤頁當成零筆結果

Browser 大型佇列與 NAS 狀態查詢減少重複工作。Watcher 閒置時不再反覆重畫進度，往上讀日誌也不會被新訊息拉回底部。MissAV 會分辨可用影片、明確的零筆結果，以及服務錯誤或僅靠 JavaScript 載入的頁面。這不是上游封鎖或分片 403 的修復。

### [v3.8.7](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.7) — 長段語音不再讓整部影片的字幕中斷

修正 #76：字幕辨識會將過長的連續語音切成相接的小段，並保留影片原本的時間戳。先前在 v3.8.6 失敗的影片可以直接用本機檔案重做字幕，不必重新下載。

### [v3.8.6](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.6) — 換片源或畫質時安全續傳

Browser 和 Watcher 不再把不同片源、畫質或時間軸的分段混成一支 MP4。取消會等到寫入結束再清理；同一輸出只保留一代受管分段，無人值守重試不會一直累積快取。從 v3.8.5 或更早版本升級，舊分段會保留，但第一次續傳可能要重抓。[續傳與快取說明](docs/transfer-cache.md)

### [v3.8.5](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.5) — 停止下載時保留真正的磁碟錯誤

按下停止時，已開始寫入的工作若遇到磁碟錯誤，不會被誤報成取消或網路失敗。Docker／NAS 佇列重開後仍會提示檢查磁碟並手動恢復；Browser 的剪貼簿提示也不再覆蓋正在輸入的網址。

### [v3.8.4](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.4) — MissAV 限流與拒絕存取分開處理

同一程序內的 MissAV 下載會共用同一來源回覆的有效 `Retry-After`（HTTP 429／503），不會連帶暫停其他來源。片段若收到 403，Browser 和 Watcher 會說明來源拒絕請求、快取已保留；這不代表能取得被拒絕的片段。

### [v3.8.3](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.3) — MissAV 續傳先檢查第一個缺片

若第一個缺片仍回覆 403，就保留已驗證分段，不再請求後面整批。Browser 的進度會計入已有分段，即使這次沒有下載到新分段，也不會歸零。

### [v3.8.2](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.2) — 重開 Browser 後仍可匯出已驗證的開頭

MissAV 工作的匯出驗證紀錄會隨佇列保存。重試失敗或重開後，仍可將從開頭連續且可驗證的分段另存為 `*.partial.mp4`，不跳過缺口、不覆寫成品。搬移佇列時請一併保留 CSV 旁的 `.receipts` 資料夾，影片快取需留在原處。

### [v3.8.1](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.1) — 角色追蹤與自適應介面

Watcher → MissAV → **角色（標題關鍵字）** 可多選 13 個角色。每次共用最近更新的前 10 頁；標題沒提到角色就不會命中。若同時勾選「最近更新」，則依原本設定追蹤整個清單。

Browser 會在空間不足時把搜尋欄換到下一列；Watcher 在矮視窗保留分類與操作區。Web 佇列會隨螢幕寬度切換單／雙欄，內容不變時保留原畫面。

### [v3.8.0](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.0) — 缺片診斷與部分匯出

Browser 可從未完成的 MissAV 工作匯出本次執行中已驗證的連續開頭，另存為 `*.partial.mp4`。缺片診斷會顯示原因和位置；HLS 播放清單中途更換 AES-128 金鑰時，也會使用各分段指定的金鑰與 IV。

### v3.7.0：更清楚的介面、自訂下載限速

- Browser 與 Watcher 提升小字可讀性、說明對齊與深淺色對比；Watcher 設定改為分區卡片，窄視窗自動單欄，小視窗底部操作不再被設定區擠掉。
- 在 Watcher 主畫面或 Browser 下載頁直接輸入 **MB/s 上限**，例如 `2.5`；`0` 為不限速。支援 `0.01–10000`，Enter、離開欄位或關閉視窗時保存，重開仍生效。
- 上限由**同一個程式內的所有影片下載共用**，不是每個任務各自計算。MB/s 沿用 1024² 位元組；網路緩衝可能短暫突波，其他程式視窗與 AI 模型下載另外計算。
- 修正限速等待中改為不限速／取消的反應，減少不必要的介面重畫；補齊常用佇列按鈕翻譯與空清單提示。
- 黃果合集仍只支援相容串流直接合併，**本版沒有自動轉碼**。即使同為 1080p，編碼、時間基準或音訊設定不同仍會安全停止，並保留分集快取。

### v3.6.0 黃果合集：所有 EP，一個 MP4

- 在 **UAV Watcher → 顯示設定** 勾選「**黃果合集：將所有 EP 合成一個 MP4**」。預設關閉，原本逐集下載不變；變更於下次掃描生效，僅適用 Watcher 的黃果任務。
- 同一作品依 EP **數字順序**合併；以本次掃描實際找到的集數為準，不宣稱作品已完結。發現新增集數時重建完整合集，成功後才原子替換舊合集，避免半成品覆蓋可播放的檔案。
- 沿用黃果的每站資料夾與作品更新日期篩選；分集快取保留供中斷重試與後續補集，因此需要額外磁碟空間。
- 缺集或任一集下載失敗時延後產生合集，不默默跳過；影片／音訊規格不相容時明確報錯並保留快取。使用無重新編碼的合併，不會強行轉成可能損壞的 MP4。
- Browser、CLI、Web 佇列仍是分集下載；合集功能本身不增加中文語音辨識，合併影片不等於自動生成中文字幕。

### v3.5.1 黃果取址與 Watcher 修正

- 相容黃果新版匿名播放取址流程：網站已不再直接把播放網址放在 HTML。只使用正常公開介面，不匯入登入憑證、不繞過存取限制。
- Watcher 不再把來源讀取失敗誤報成 `invalid URL` 或記為已下載／永久略過；失敗的掃描會保留待重試狀態。舊版誤標的紀錄會重新檢查，已完成下載和日期／版本排除紀錄保留。
- 採納獨立審查的 PR #66：Hanime1 缺少標題時可使用同一影片的下載頁補回；已取得的可用來源不因補標題失敗而遺失。
- 本版維持現有介面，不包含 Qt／Tauri 重構。[本次維護紀錄](docs/maintenance/2026-11-15-issue-audit.md)。

### v3.5.0 效能與穩定性

- 黃果分集資訊使用短效、限量的記憶體快取並合併重複請求；依更新標記刷新，播放網址與驗證標頭不存入快取。
- 切換頁面、取消掃描或停止 Watcher 時，黃果請求會配合停止；正在等待的網路連線仍需等有限逾時。跨時區更新日期統一以台北日期判定。
- Watcher 分類依網站分批建立，搜尋採短暫防抖；未開啟網站的選項仍會保存，不改變每站資料夾／日期設定。
- 改善代理／HTTP／網站驗證的錯誤區分，並修正共用 HLS 解析器對重新導向後「只有 query」子網址的處理。
- 已全面檢視 issue／PR；[維護紀錄](docs/maintenance/2026-11-10-issue-audit.md)與 [HGhub 借鑑、授權說明](docs/hghub-review.md)。UAV 維持 Apache-2.0，並未搬用 HGhub 的非商業授權程式碼。

### v3.4.0 黃果短劇支援

- 新增 Huangguo（黃果）公開短劇頁面與分集網址支援，整合 Browser、Watcher、CLI 與 Web 下載佇列。
- Browser／Watcher 提供 AI 短劇、AI 漫劇分類；分類清單展開網站實際提供的分集，不猜測缺號集數。貼上分集網址只下載該集，主網址代表第 1 集。
- 每集使用獨立識別與檔名，避免同名短劇或不同集數互相覆蓋；Watcher 可沿用共用設定或指定本站資料夾／日期。
- 黃果的日期篩選使用站方標示的「作品更新日期」，不是每集首播日；同一作品各集可能共用日期。無法確認日期時會跳過，不猜測為今天。
- 目前支援 MPEG-TS 分段的 HLS，不支援 fMP4／DASH 或私有播放器協定。網站的加密縮圖不解密，介面使用預設佔位圖。
- 僅處理公開可存取來源，不繞過登入、付費或其他存取限制。字幕引擎仍以日語辨識為主，並非新增中文語音辨識模型。

### v3.3.1 修正

- SupJav FST 依播放器的來源優先順序選源，支援相對網址與明確標為 HLS 的非 `.m3u8` 網址；實際畫質仍取決於來源。
- 無效頁面不再誤當成空白搜尋結果；已儲存設定的回應無效時，會繼續正常請求回退。真正的 Cloudflare 封鎖仍會回報，不保證解除。
- Watcher 清單抓取失敗會標為未完成並重試，不會誤記首次掃描已完成；其他正常站點仍繼續處理。

### v3.3.0 新功能

- 泰文介面與[泰文手冊](MANUAL.th.md)，並強化持久化佇列：匯入／匯出、篩選、暫停／恢復、排程與有限次重試。
- [選用 Docker Web UI](docs/docker-cli.md#nas-web-queue-opt-in)：具驗證的持久化網址佇列、進度、取消／重試與磁碟錯誤停止保護；CLI 仍是預設。
- 卡片「預覽 ↗」可在系統瀏覽器開啟來源完整播放器，不會下載；程式內嵌播放仍為開放提案。
- 補強檔名模板、MissAV 版本識別、網址／路徑驗證、CSV 匯出及磁碟診斷；完整結果掃描不再默默停在 50 頁。

### 前版：v3.2.1

已修正 Browser 在啟動過程中立即關閉的競態；背景 UI 更新改由主執行緒處理。

- 「下載 → 舊影片字幕」可為已存在的影片生成字幕。
- 設定可啟用慢速／停滯下載自動重排（預設關閉）。
- Watcher 移除原本 50 頁上限，新增「全部版本」；不同版本存入每站指定資料夾下的 `versions/<kind>`，避免覆寫。
- SupJav 新增 EVS、VAS、LUC、VOE 來源；HTTP 429 會等待重試，真正的 403 驗證仍需有效工作階段。
- 磁碟寫入異常會停止下載，不再當成網路錯誤反覆重試；檢查裝置後再手動恢復。

## 三種工作模式，一個下載核心

| 需求 | 建議 | 操作方式 |
|---|---|---|
| 想瀏覽、搜尋、逐片挑選 | **UAV_Browser.exe** | 看片卡、複選、加入佇列或直接下載 |
| 想讓電腦無人值守自動追新 | **UAV_Watcher.exe** | 選網站、分類、日期、版本優先與排程；之後自動掃描、去重、下載與產生字幕 |
| Defender 對 one-file UAV Watcher 發出偵測 | **UAV_Watcher_portable.zip** | 先核對雜湊與偵測資訊，再評估不需臨時自解壓的備用包；若備用包也被偵測，請停止並回報 |
| 想在 NAS／伺服器無介面執行 | **Docker / CLI** | 傳入一個或多個網址，或掛載 `urls.txt` |

不確定時先下載 **UAV Browser**。兩個 Windows 執行檔都免安裝 Python，Release 版本已包含 ffmpeg。

> [!NOTE]
> 每版 Release 提供 `UAV_Browser.exe`、`UAV_Watcher.exe`、`UAV_Watcher_portable.zip`、`UAV_SHA256SUMS.txt`，以及內建 FFmpeg 的對應原始碼包 `UAV_FFmpeg_7.1_Corresponding_Source.tar.xz`。**一般使用者不必下載原始碼包，也不必另裝 FFmpeg。** AI 元件由程式在第一次實際使用時自動取得，不必另外下載或解壓模型包；舊版 ALOS／Jable 檔名也已停止發布。

深入了解：[UAV Browser](./docs/uav-browser.md) · [UAV Watcher 無人值守流程](./docs/uav-watcher.md) · [AI 字幕](./docs/ai-subtitles.md) · [Docker / CLI](./docs/docker-cli.md) · [升級至 UAV](./docs/migration-to-uav.md)

## Windows：30 秒開始

1. 下載 [UAV_Browser.exe](https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Browser.exe) 或 [UAV_Watcher.exe](https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Watcher.exe)。
2. 把檔案放在可寫入的資料夾，直接雙擊執行。
3. 首次開啟選擇語言；之後可隨時切換繁體中文、简体中文、English、日本語與明／暗主題。

影片進度到 100% 後的合併／MP4 重新封裝，以及字幕辨識的 WAV／ASR 大型暫存，會使用影片儲存資料夾所在磁碟，不再占用 Windows 系統 `%TEMP%`（通常是 C 槽）。

SmartScreen 信譽提醒與 Defender Antivirus 隔離是不同事件。請先閱讀 [Windows 下載與安全驗證](./WINDOWS_SECURITY.md)：核對 `UAV_SHA256SUMS.txt` 與 GitHub provenance；若 Defender 顯示 threat name，請勿直接降低防護設定。

## UAV Browser：瀏覽、挑選、下載

1. 在「瀏覽」選 JableTV、MissAV、SupJav、Hanime1 或 Huangguo，再選分類或輸入關鍵字；Hanime1 另有可組合類型、排序、時間、片長與 240 個標籤的完整篩選器。
2. 勾選多部影片後加入佇列，或直接下載選取項目。
3. 也可在「下載」貼上網址，或從 `.txt` / `.csv` 匯入多個網址。
4. 在「設定」調整儲存位置、畫質、檔案命名、同時下載數、單片執行緒、速度上限、AI 字幕與 Proxy。

| 能力 | 現行行為 |
|---|---|
| 下載佇列 | 每項顯示狀態、進度與速度；佇列會保存；進行中的工作可停止並優先重新排隊，失敗項目可單獨重試 |
| 並行下載 | 預設 2，最多 32 個影片下載；AI 字幕使用獨立背景佇列，不占用下載名額 |
| 單片執行緒 | 設定範圍 1–16；MissAV 會自動限制為每片最多 4 條、全體最多 8 條並延長尾段重試，SupJav／Hanime1 直連最多 4 條。使用 Proxy 時可調低以減少負載 |
| 畫質偏好 | 最高、1080p、720p、480p、360p、最低；實際可用畫質依來源而定 |
| 檔案命名 | 預設「番號＋完整標題」；可改成「僅番號」，保留第一個空白前的文字，例如 `FC2-PPV-1234567` |
| AI 字幕 | 不產生、日文、英文、繁中或三語；翻譯預設在本機執行，也可自行設定 LLM API；輸出為播放器可切換的同名 SRT |
| 網址操作 | 剪貼簿偵測、手動貼上、文字／CSV 批次匯入 |
| Proxy | 可用自訂 HTTP、HTTPS、SOCKS4、SOCKS5，或跟隨 Windows 已啟用的手動 ProxyServer；不修改 Windows 全域代理 |
| 更新 | 背景檢查 GitHub Release，有新版時由使用者確認後更新 |

## UAV Watcher：依分類自動追新

<p align="center">
  <img src="./docs/assets/uav-watcher.png" width="100%" alt="UAV Watcher v3.1.0 Traditional Chinese dark interface showing MissAV categories, date, quality, version priority and AI subtitles" />
</p>

1. 選擇儲存位置；若不選，會在執行檔旁自動建立 `tmp`。
2. 按「顯示設定」調整共同基準日期與資料夾，或替各網站分別指定日期與存放位置；也可調整畫質、檔案命名、單片執行緒、版本優先、AI 字幕與 Proxy。
3. 在五個網站分頁搜尋並勾選分類；支援群組全選。
4. 按「排程」選擇每 1–168 小時，或每天依電腦本地時間在指定時刻檢查。
5. 按「開始監控」。分類會保持可見；掃描或下載時才顯示進度，需要紀錄時按「顯示活動」。

| 網站 | 可選目標數 | 分組內容 |
|---|---:|---|
| JableTV | 129 | 動態／榜單、主分類與標籤群組 |
| MissAV | 115 | 動態／榜單、角色（標題關鍵字）、分類／標籤、片商群組 |
| SupJav | 10 | 動態／榜單與主要分類 |
| Hanime1 | 272 | 上市／上傳／排行、裏番／泡麵番等 9 種類型、6 種時間、8 種片長與完整 240 標籤 |
| Huangguo | 2 | AI 短劇、AI 漫劇；依作品更新日期篩選，展開實際分集 |

UAV Watcher 可設為每 1–168 小時自動檢查，或每天依這台電腦的本地時間在指定時刻檢查；舊設定仍預設每 24 小時。按「立即檢查」會立刻執行一次，不會另外建立重複排程。同一番號跨分類或跨網站重複時，會優先保留符合使用者版本偏好的候選；無法可靠辨識番號時只按完全相同網址去重，不猜測合併。MissAV 若只剩少數分段暫時無法取得，已驗證的片段會保留並在下一次檢查續傳。

下載記錄優先存於執行檔旁的 `.uav-watcher`；若該位置不可寫，會改用 `%APPDATA%\UAV Downloader\watch`。

## AI 字幕：下載完成，自動補上日／英／繁中 SRT

- 兩個 Windows GUI 都可在下載前選擇 **不產生／日文／英文／繁中／三語**。影片完成後只會在旁邊建立所選的 `.ja.srt`、`.en.srt`、`.zh-TW.srt`，不修改原始 MP4。若只要求英文或繁中而翻譯失敗，不會留下未要求的日文 sidecar。字幕翻譯預設使用不需 API Key 的本地模式。
- 日文辨識全程在本機執行。預設的 **自動（建議）** 使用固定 revision 的 [ReazonSpeech K2 v2](https://huggingface.co/reazon-research/reazonspeech-k2-v2) 與 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)，針對一般 CPU 最佳化，不需獨立顯示卡；經 SHA-256 驗證的辨識包約 **178 MB**，只在第一次實際要求字幕時下載。
- 原有的 [whisper.cpp](https://github.com/ggml-org/whisper.cpp) 模式仍可明確選用：**精準 large-v3-turbo q5（約 574 MB）**、**平衡 small q5（約 190 MB）**、**快速 base q5（約 60 MB）**。自動模式只會在執行失敗、輸出損壞或時間軸結構無效時另行下載並改用平衡模式；不會因為猜測文字內容好壞而擅自切換。
- [官方 Silero VAD](https://huggingface.co/ggml-org/whisper-vad/tree/main) 只作為語音閘門；辨識會使用保留原始靜音的、具上下文且互不重疊的視窗，再把結果映射回影片的絕對時間。ReazonSpeech 使用 CPU 高效率的 RNN-T 解碼；三個 Whisper 模式則使用 beam search、best-of 與溫度 fallback。
- App 會記錄自己產生字幕所使用的辨識 profile 與 pipeline 來源；兩者變更時會重新產生由 App 建立的字幕及衍生翻譯。沒有來源記錄的既有 SRT，或產生後由使用者修改過的 SRT，會原樣保留。
- 本地英文與台灣繁中翻譯使用固定版本、SHA-256 驗證的 [FuguMT](https://huggingface.co/staka/fugumt-ja-en) 與 [OPUS-MT](https://huggingface.co/Helsinki-NLP/opus-mt-en-zh) INT8 小模型，不使用 Google 或其他免費網路翻譯端點。使用者只需下載 UAV 應用程式；約 **147 MB** 的翻譯元件會在第一次實際產生英文、繁中或三語字幕時由 App 自動取得，之後可離線重用。選擇「不產生」／「日文」或改用 LLM API 都不會取得它。
- 若公司 Proxy／SSL 攔截使自動取得失敗，可把固定的 [`UAV_local_translation_v1.zip`](https://github.com/Alos21750/UAV-Downloader/releases/download/v3.1.0/UAV_local_translation_v1.zip) 原封不動放在 EXE 旁；也支援解壓成旁邊的 `UAV_local_translation_v1` 資料夾。App 只接受尺寸、SHA-256 與逐檔 manifest 全部吻合的元件，無須猜測應放到哪個 AppData 子目錄。
- 可選的 API 擴充支援 **OpenAI、Anthropic、Gemini** 與 **OpenAI-compatible** API；後者可連接 DeepSeek、OpenRouter、Groq、Ollama、LiteLLM 等相容服務。影音內容中只有辨識後的字幕文字會送到所選服務；API 驗證與一般連線資訊也會正常送出，但影片與音訊始終留在本機。
- 使用者自行提供的 API Key 會透過 Windows DPAPI，以目前登入的 Windows 帳號加密保存；專案與 EXE 不附帶任何 API Key。各服務的費用、額度、資料處理與使用政策由該供應商決定，使用前請自行確認。
- 本地翻譯會逐一保留每個 cue 與原時間軸，套用 900 多組人工撰寫與審核的成人語境、安全／同意、拍攝隱私、現場指示與日常短句，並使用保守的台灣用語校正及版本化 exact-match 翻譯記憶；不做容易反轉「停／不要停」語意的模糊比對。
- UAV Browser 的影片下載與字幕處理使用獨立佇列；字幕逐部在背景產生，不會占用 1–32 個影片下載名額。
- 產生速度取決於 CPU、影片長度、實際語音比例與所選翻譯服務；三語共用同一次本機語音辨識。本地模式也會重用中間翻譯結果，避免重複推論。

## 支援範圍

| 網站 | UAV Browser 瀏覽／搜尋／下載 | UAV Watcher 分類監控 | Docker／CLI 網址下載 |
|---|:---:|:---:|:---:|
| JableTV | ✓ | ✓ | ✓ |
| MissAV | ✓ | ✓ | ✓ |
| SupJav | ✓ | ✓ | ✓ |
| Hanime1 | ✓ | ✓ | ✓ |
| Huangguo | ✓ | ✓ | ✓ |

網站與 CDN 可能隨時調整；若某站失效，請先確認已使用最新版，再附上可重現資訊開 Issue。

Hanime1 支援官方 `watch?v=` 網址、站內搜尋、分頁，以及可組合的排序、類型、上架時間、片長與完整 240 標籤；裏番／泡麵番的精簡列表版型也能正確解析。下載時會即時解析站方簽名 MP4，依畫質偏好選擇可用來源，並支援最多 4 路分段、斷線續傳與單路備援。

## 從原始碼執行

需要 **Python 3.12+** 與 Tk；這與目前固定版本的 NumPy 最低需求一致。

```bash
git clone https://github.com/Alos21750/UAV-Downloader.git
cd UAV-Downloader
python -m pip install -e .

# 完整 GUI
uav-browser

# 自動監控工具
uav-watcher

# 單一網址、無 GUI，並指定下載位置與每片 3 個下載執行緒
uav-browser --nogui --url "https://jable.tv/videos/example/" --output "/path/to/downloads" --max-workers-per-video 3
```

`-o` 是 `--output` 的縮寫；若省略，預設會儲存在 `./download`。`--max-workers-per-video` 接受 1–16，可在 Proxy 負載較高時調低。

Linux 若未內建 Tk，請先用系統套件管理器安裝 `python3-tk`。macOS／Linux 是原始碼執行方式；Windows Release 才提供免安裝 EXE。

## Docker / NAS

公開映像為 `ghcr.io/alos21750/uav-downloader:latest`，GitHub Actions 會建置 amd64 與 arm64。

```bash
# 下載單一網址；把主機資料夾掛載到 /downloads
docker run --rm -v "/path/to/downloads:/downloads" \
  ghcr.io/alos21750/uav-downloader:latest "https://jable.tv/videos/example/"

# docker compose：直接傳網址
docker compose run --rm uav "https://jable.tv/videos/example/"

# 或把網址逐行放進 ./downloads/urls.txt
docker compose run --rm uav
```

可用環境變數：

| 變數 | 用途 |
|---|---|
| `RESOLUTION` | `highest`、`1080`、`720`、`480`、`360`、`lowest` |
| `MAX_WORKERS_PER_VIDEO` | 每部影片的分段工作執行緒上限，範圍 1–16；調低可減少 Proxy 負載 |
| `URL` / `URLS` | 傳入一個或多個網址 |
| `URLS_FILE` | 網址清單；預設 `/downloads/urls.txt` |
| `DOWNLOAD_DIR` | 容器內儲存位置；預設 `/downloads` |

Docker 是無介面、執行完即結束的下載工作，不包含 UAV Browser 或 UAV Watcher GUI。

## 遇到問題

開 [GitHub Issue](https://github.com/Alos21750/UAV-Downloader/issues/new) 時，請提供：

- App 版本、使用的工具與作業系統。
- 網站與可重現網址，以及預期／實際結果。
- 若程式閃退，附上執行檔旁的 `crash_log.txt` 或 `crash_native.log`。
- 不要上傳 Cookie、Proxy 帳密、Token 或其他私密值。

需要 Proxy 時，可在 UAV Browser「設定」或 UAV Watcher 頂部選擇自訂代理、Windows 系統代理或停用。兩個 GUI 共用設定，且只作用於本程式；Windows 模式目前支援已啟用的手動 ProxyServer。PAC 設定網址會提示但不執行，WPAD 自動偵測尚未支援。

## Stars 與專案活動

<p align="center">
  <img src="./docs/assets/star-history.svg" width="100%" alt="Verified GitHub star history for UAV Downloader" />
</p>

圖表由本 repo 的 GitHub Actions 使用唯讀 repository token 取得目前 stargazers 的 `starredAt` 時間後產生；不請求或輸出帳號名稱。只有資料或圖表格式改變時才更新。曲線反映「目前仍按 Star 的帳號」之加入日期，已取消 Star 的帳號不在資料中。

<details>
<summary>為什麼不再使用舊的 api.star-history.com 圖片？</summary>

GitHub 在 2026 年 7 月限制 stargazer 清單存取，舊的匿名 Star History 圖片端點因而失效。這個專案改用自身 GitHub Actions 權限生成靜態 SVG，避免 README 留下壞圖，也不把 Token 放進 README。參考：[GitHub 公告](https://github.blog/changelog/2026-06-30-upcoming-access-restrictions-to-public-api-endpoints-and-ui-views/) · [Star History 說明](https://www.star-history.com/blog/github-stargazer-api-restriction/)

</details>

## 授權與使用責任

程式碼採 [Apache License 2.0](./LICENSE)。本工具僅供合法的個人與研究用途；請遵守所在地法律、網站條款與內容權利，只下載你有權取得的內容。

版本變更與已修復問題請看 [Releases](https://github.com/Alos21750/UAV-Downloader/releases)。

<p align="center">Built and maintained by <a href="https://github.com/Alos21750">ALOS</a>.</p>
