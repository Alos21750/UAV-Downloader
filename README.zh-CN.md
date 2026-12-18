<p align="center">
  <a href="./README.md">繁體中文</a> · <strong>简体中文</strong> · <a href="./README.en.md">English</a> · <a href="./README.ja.md">日本語</a>
</p>

<h1 align="center">UAV Downloader</h1>

<p align="center">
  面向 JableTV、MissAV、SupJav、Hanime1、Huangguo 的桌面下载器与自动监控工具，内置 <strong>AI 生成字幕</strong>。<br />
  <strong>视频下载完成后自动添加 AI 字幕：</strong>日语音轨在本机识别，可输出日文、英文与繁体中文 SRT。<br />
  想自行浏览和选择视频，请使用 <strong>UAV Browser</strong>；想按分类持续追踪新内容，请使用 <strong>UAV Watcher</strong>。<br />
  <strong>真正的核心是无人值守：</strong>设置一次分类与计划任务，之后自动发现新片、跨站去重、下载并生成字幕。
</p>

<p align="center">
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest"><img alt="最新版本" src="https://img.shields.io/github/v/release/Alos21750/UAV-Downloader?style=flat-square&label=release&color=ff5263" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader/releases"><img alt="总下载量" src="https://img.shields.io/github/downloads/Alos21750/UAV-Downloader/total?style=flat-square&label=downloads&color=2ea44f" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader"><img alt="GitHub Stars" src="https://img.shields.io/github/stars/Alos21750/UAV-Downloader?style=flat-square&logo=github&color=f5b942" /></a>
  <a href="./LICENSE"><img alt="Apache 2.0 许可证" src="https://img.shields.io/github/license/Alos21750/UAV-Downloader?style=flat-square" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader/pkgs/container/uav-downloader"><img alt="Docker amd64 和 arm64" src="https://img.shields.io/badge/Docker-amd64%20%7C%20arm64-2496ed?style=flat-square&logo=docker&logoColor=white" /></a>
</p>

<p align="center">
  <strong><a href="https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Browser.exe">下载 UAV Browser</a></strong>
  ·
  <strong><a href="https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Watcher.exe">下载 UAV Watcher</a></strong>
  ·
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest">UAV Watcher portable ZIP（v3.1.0 起）</a>
  ·
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest">查看最新版本</a>
</p>

> [!TIP]
> **默认完全在本机运行，无需 API Key，也不会上传内容。** UAV Browser 与 UAV Watcher 可在视频下载完成后自动建立播放器可切换的 `.ja.srt`、`.en.srt`、`.zh-TW.srt`，且不会修改 MP4。需要时也可自行接入常见 LLM API；云端模式只会发送识别后的字幕文字以及必要的 API 验证和常规连接信息，绝不会上传视频或音频。

<p align="center">
  <img src="./docs/assets/uav-browser.png" width="100%" alt="UAV Downloader UAV Browser 深色界面，包含 JableTV、MissAV 与 SupJav 浏览标签" />
</p>

## 版本更新

[所有版本与下载文件](https://github.com/Alos21750/UAV-Downloader/releases)

### [v4.0.0](https://github.com/Alos21750/UAV-Downloader/releases/tag/v4.0.0) — 黄果最新作品、队列搜索和合并修复

修复黄果 AI 短剧和 AI 漫剧首页误报 0 条的问题。Watcher 按作品计算跳过次数，多集旧剧不会提前结束扫描。Browser 可按站名、片名、网址和状态搜索整个队列，按 Esc 清除；NAS 支持搜索网址、状态及分辨率。合并时若本地 HLS 分片丢失、太短或文件头异常，仅尝试补齐受影响的分片一轮。仍不完整时保留可续传数据。这不会解除来源站的 HTTP 403 限制。

### [v3.8.8](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.8) — 队列刷新更流畅，MissAV 不再把错误页面当作零条结果

Browser 大队列刷新和 NAS 状态查询减少了重复工作。Watcher 空闲时不再反复重绘进度，阅读旧日志也不会被新消息拉回底部。MissAV 现可区分有效影片、明确的空结果、服务错误和仅靠 JavaScript 加载的搜索页。此更新不会解除上游对分片的拒绝。

### [v3.8.7](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.7) — 较长的连续语音不再中断整部视频的字幕生成

修复 #76：字幕识别现在会将过长的连续语音拆成首尾相接的小段，保留原始时间戳。在 v3.8.6 中失败的视频可以直接使用本地文件重新生成字幕，无需重新下载。

### [v3.8.6](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.6) — 更换片源或画质时安全续传

Browser 和 Watcher 不再把不同片源、画质或时间轴的分段混成一个 MP4。取消时会等写入结束再清理；同一输出只保留一代受管分段，无人值守重试不会不断堆积缓存。从 v3.8.5 或更早版本升级时，旧分段会保留，但首次续传可能需要重新下载。[续传与缓存说明](docs/transfer-cache.md)

### [v3.8.5](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.5) — 停止下载时保留真实的磁盘错误

点击停止时，已经开始的写入如果遇到磁盘错误，不会被误报为取消或网络失败。Docker／NAS 队列重启后仍会提示检查磁盘并手动恢复；Browser 的剪贴板提示也不会覆盖正在输入的网址。

### [v3.8.4](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.4) — MissAV 区分限流和拒绝访问

同一进程内的 MissAV 下载会遵守同一来源返回的有效 `Retry-After`（HTTP 429／503），不会暂停其他来源。分段返回 403 时，Browser 和 Watcher 会说明来源拒绝请求、缓存已保留；这不代表能获取被拒绝的分段。

### [v3.8.3](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.3) — MissAV 续传先检查第一个缺失分段

如果第一个缺失分段仍返回 403，就保留已验证的分段，不再请求后面整批。即使本次重试没有下载到新分段，Browser 的进度也会计入已有分段，不会归零。

### [v3.8.2](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.2) — 重启 Browser 后仍可导出已验证的开头

MissAV 任务的导出验证记录会随队列保存。重试失败或重启后，仍可将从开头连续且可验证的分段另存为 `*.partial.mp4`，不跳过缺口，也不覆盖成品。移动队列 CSV 时请一并保留旁边的 `.receipts` 文件夹，视频缓存需留在原处。

### [v3.8.1](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.1) — 角色追踪与自适应界面

在 Watcher → MissAV → **角色（标题关键词）** 中可多选 13 个角色。每次共用最近更新的前 10 页；标题未提到角色便不会命中。同时勾选「最近更新」则按原设置追踪整个列表。

Browser 在空间不足时将搜索框换到下一行；Watcher 在较矮的窗口保留分类和操作区。Web 队列随屏幕宽度切换单／双栏，内容不变时不重绘。

### [v3.8.0](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.0) — 缺片诊断与部分导出

Browser 可将本次运行中已验证的、从开头连续的 MissAV 分段另存为 `*.partial.mp4`。缺片诊断会显示失败原因和位置；HLS 播放列表中途更换 AES-128 密钥时，会使用各分段指定的密钥和 IV。

### v3.7.0：更清楚的界面、自定义下载限速

- Browser 与 Watcher 改善小字可读性、说明对齐及明暗主题对比；Watcher 设置改为分区卡片，窄窗口自动单栏，小窗口底部操作不再被设置区挤掉。
- 在 Watcher 主界面或 Browser 下载页／设置中输入 **MB/s 上限**，例如 `2.5`；`0` 为不限速。支持 `0.01–10000`，Enter、离开输入框或正常关闭窗口时保存。
- 上限由**同一程序进程内的所有视频下载共享**，不是每个任务各算一份。MB/s 沿用 1024² 字节；网络缓冲可能短暂突发，其他程序窗口及 AI 模型下载另计。
- 改善限速期间取消／改为不限速的响应，减少重复重绘，补齐常用队列按钮翻译与空列表提示。
- 黄果合集仍只支持兼容流直接合并，**本版没有自动转码**。即使都是 1080p，编码、时间基准或音频设置不同仍会安全停止，并保留分集缓存。

### v3.6.0 黄果合集：所有 EP，一个 MP4

- 在 **UAV Watcher → 显示设置** 中勾选“**黄果合集：将所有 EP 合成一个 MP4**”。默认关闭，原有逐集下载不变；更改在下次扫描时生效，仅适用于 Watcher 的黄果任务。
- 同一作品按 EP **数字顺序**合并，以本次扫描实际找到的集数为准，不代表作品已完结。发现新增集数时重建完整合集，成功后才原子替换旧合集，避免半成品覆盖可播放文件。
- 沿用黄果的每站文件夹与作品更新日期筛选；分集缓存保留用于中断重试和后续补集，因此需要额外磁盘空间。
- 缺集或任一集下载失败时推迟生成合集，不会默默跳过；视频／音频格式不兼容时明确报错并保留缓存。合并不重新编码，也不强行转换不兼容的输入。
- Browser、CLI、Web 队列仍为分集下载；合集功能本身不增加中文语音识别，合并视频不等于自动生成中文字幕。

### v3.5.1 黄果取址与 Watcher 修复

- 兼容黄果新版匿名播放取址流程：网站已不再直接把播放地址放在 HTML 中。仅使用正常公开接口，不导入登录凭证、不绕过访问限制。
- Watcher 不再把来源读取失败误报为 `invalid URL` 或记为已下载／永久跳过；失败的扫描保留待重试状态。旧版误标记录会重新检查，成功下载和日期／版本排除记录保留。
- 采纳独立审查的 PR #66：Hanime1 缺失标题时可从同一视频的下载页补回；已取得的可用来源不会因补标题失败而丢失。
- 保持现有界面，不包含 Qt／Tauri 重构。[本次维护记录](docs/maintenance/2026-11-15-issue-audit.md)。

### v3.5.0 性能与稳定性

- 黄果分集信息采用短期、限量的内存缓存并合并重复请求，按更新标记刷新；播放网址与验证标头不会缓存。
- 翻页、取消扫描和停止 Watcher 会传递至黄果请求；正在等待的网络连接仍需等待有限超时。跨时区更新日期统一按台北日期判断。
- Watcher 按需分批创建各站分类，筛选输入加入防抖；未打开站点的选择及每站文件夹／日期设置保持不变。
- 区分代理／网络、普通 HTTP 与网站验证错误；修复重定向后只有 query 的 HLS 子网址解析。
- 参见 [issue／PR 审查记录](docs/maintenance/2026-11-10-issue-audit.md)及 [HGhub 借鉴与授权说明](docs/hghub-review.md)。UAV 保持 Apache-2.0，没有复制 HGhub 的非商业授权实现。

### v3.4.0 黄果短剧支持

- 新增 Huangguo（黄果）公开短剧页面与分集网址支持，整合 Browser、Watcher、CLI 与 Web 下载队列。
- Browser／Watcher 提供 AI 短剧、AI 漫剧分类；分类列表展开网站实际提供的分集，不猜测缺号集数。粘贴分集网址只下载该集，主网址代表第 1 集。
- 每集使用独立标识与文件名，避免同名短剧或不同集数互相覆盖；Watcher 可沿用共用设置或指定本站文件夹／日期。
- 黄果的日期筛选使用网站标注的“作品更新日期”，不是每集首播日；同一作品各集可能共用日期。无法确认日期时会跳过，不会猜测为今天。
- 目前支持采用 MPEG-TS 分段的 HLS，不支持 fMP4／DASH 或私有播放器协议。网站的加密缩略图不会解密，界面使用默认占位图。
- 仅处理公开可访问来源，不绕过登录、付费或其他访问限制。字幕引擎仍以日语识别为主，并非新增中文语音识别模型。

### v3.3.1 修复

- SupJav FST 按播放器的来源优先顺序选源，支持相对网址与明确标为 HLS 的非 `.m3u8` 网址；实际画质仍取决于来源。
- 无效页面不再被当成空白搜索结果；已保存设置的响应无效时，会继续正常请求回退。真正的 Cloudflare 封锁仍会报错，不保证解除。
- Watcher 列表抓取失败会标为未完成并重试，不会误记首次扫描已完成；其他正常站点仍继续处理。

### v3.3.0 新功能

- 泰语界面与[泰语手册](MANUAL.th.md)，增强持久队列：导入／导出、筛选、暂停／恢复、计划与有限次重试。
- [可选 Docker Web UI](docs/docker-cli.md#nas-web-queue-opt-in)：经过验证的持久网址队列、进度、取消／重试及磁盘错误停止保护；CLI 仍是默认方式。
- 卡片“预览 ↗”在系统浏览器打开来源完整播放器，不会下载；程序内嵌播放仍为开放提案。
- 加固文件名模板、MissAV 版本识别、网址／路径验证、CSV 导出及磁盘诊断；完整结果扫描不再默默停在 50 页。

### 前版：v3.2.1

已修复 Browser 启动过程中立即关闭的竞态；后台 UI 更新由主线程处理。

- “下载 → 旧视频字幕”可以为已有视频生成字幕。
- 设置可启用慢速／停滞下载自动重新排队（默认关闭）。
- Watcher 移除原有 50 页限制，增加“全部版本”；不同版本存入每站指定目录下的 `versions/<kind>`。
- SupJav 增加 EVS、VAS、LUC、VOE 来源；HTTP 429 等待重试，真正的 403 验证仍需有效会话。
- 磁盘写入异常会停止下载，避免按网络错误反复重试；检查设备后手动恢复。

## 三种工作模式，一个下载核心

| 需求 | 建议 | 操作方式 |
|---|---|---|
| 浏览、搜索并逐个选择视频 | **UAV_Browser.exe** | 浏览视频卡片、多选、加入队列或立即下载 |
| 让电脑无人值守自动追新 | **UAV_Watcher.exe** | 选择网站、分类、日期、版本优先级与计划任务；之后自动扫描、去重、下载并生成字幕 |
| Defender 对单文件 UAV Watcher 报告检测 | **UAV_Watcher_portable.zip** | 先核对哈希和检测详情，再评估无需临时自解压的备用包；若备用包也被检测，请停止使用并报告 |
| 在 NAS／服务器上无界面运行 | **Docker / CLI** | 传入一个或多个网址，或挂载 `urls.txt` |

如果不确定，请先使用 **UAV Browser**。两个 Windows 可执行文件均无需安装 Python，Release 版本已经包含 ffmpeg。

> [!NOTE]
> 每个 Release 提供 `UAV_Browser.exe`、`UAV_Watcher.exe`、`UAV_Watcher_portable.zip`、`UAV_SHA256SUMS.txt`，以及内置 FFmpeg 的对应源代码包 `UAV_FFmpeg_7.1_Corresponding_Source.tar.xz`。**普通用户无需下载源代码包，也无需另外安装 FFmpeg。** AI 组件会由程序在第一次实际使用时自动获取，无需另外下载或解压模型包；旧版 ALOS／Jable 文件名也已停止发布。

深入了解：[UAV Browser](./docs/uav-browser.md) · [UAV Watcher 无人值守流程](./docs/uav-watcher.md) · [AI 字幕](./docs/ai-subtitles.md) · [Docker / CLI](./docs/docker-cli.md) · [升级至 UAV](./docs/migration-to-uav.md)

## Windows：30 秒开始

1. 下载 [UAV_Browser.exe](https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Browser.exe) 或 [UAV_Watcher.exe](https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Watcher.exe)。
2. 将文件放在可写入的文件夹中，双击运行。
3. 首次打开时选择语言；以后可随时切换简体中文、繁體中文、English、日本語以及浅色／深色主题。

视频进度达到 100% 后的合并／MP4 重新封装，以及字幕识别使用的 WAV／ASR 大型临时文件，会使用视频保存文件夹所在磁盘，不再占用 Windows 系统 `%TEMP%`（通常是 C 盘）。

SmartScreen 信誉警告和 Defender Antivirus 隔离是不同事件。请先阅读 [Windows 下载与安全验证](./WINDOWS_SECURITY.md)：核对 `UAV_SHA256SUMS.txt` 与 GitHub provenance；如果 Defender 显示威胁名称，请勿直接降低安全防护。

## UAV Browser：浏览、选择、下载

1. 在“浏览”中选择 JableTV、MissAV、SupJav、Hanime1 或 Huangguo，然后选择分类或输入关键词；Hanime1 另有可组合类型、排序、时间、时长与 240 个标签的完整筛选器。
2. 勾选多个视频后加入队列，或立即下载所选内容。
3. 也可在“下载”页粘贴网址，或从 `.txt` / `.csv` 导入多个网址。
4. 在“设置”中调整保存位置、画质、文件命名、并发下载数、单片线程数、速度上限、AI 字幕和 Proxy。

| 功能 | 当前行为 |
|---|---|
| 下载队列 | 每项显示状态、进度和速度；队列会持久保存；进行中的任务可停止并优先重新排队，失败任务可单独重试 |
| 并发下载 | 默认同时下载 2 个视频，最多 32 个；AI 字幕使用独立后台队列，不占用视频下载名额 |
| 单片线程 | 设置范围为 1–16；MissAV 会自动限制为每片最多 4 条、全部 MissAV 合计最多 8 条，并延长末段重试；SupJav／Hanime1 直连最多 4 条。使用 Proxy 时可调低以减轻负载 |
| 画质偏好 | 最高、1080p、720p、480p、360p、最低；实际可用画质取决于来源 |
| 文件命名 | 默认为“番号＋完整标题”；可切换为“仅番号”，保留第一个空格前的文字，例如 `FC2-PPV-1234567` |
| AI 字幕 | 关闭、日文、英文、繁体中文或三语；默认在本机翻译，也可自行配置 LLM API；输出为播放器可切换的同名 SRT |
| 网址操作 | 剪贴板检测、手动粘贴、文本／CSV 批量导入 |
| Proxy | 支持自定义 HTTP、HTTPS、SOCKS4、SOCKS5，或使用 Windows 已启用的手动 ProxyServer；不会修改 Windows 全局代理 |
| 更新 | 后台检查 GitHub Release，发现新版本后由用户确认更新 |

## UAV Watcher：按分类自动追踪新内容

<p align="center">
  <img src="./docs/assets/uav-watcher.png" width="100%" alt="UAV Watcher 深色界面，显示 MissAV 分类、日期、画质、版本优先级与 AI 字幕" />
</p>

1. 选择保存位置；若留空，UAV Watcher 会在可执行文件旁自动建立 `tmp`。
2. 点击“显示设置”调整共同基准日期与文件夹，或为各网站分别指定日期与保存位置；也可调整画质、文件命名、单片线程、版本优先级、AI 字幕和 Proxy。
3. 在五个网站标签中搜索并勾选分类；支持整组全选。
4. 点击“计划”选择每 1–168 小时检查一次，或每天按本机时间在指定时刻检查。
5. 点击“开始监控”。分类会保持可见；仅在扫描或下载时显示进度，需要日志时点击“显示活动”。

| 网站 | 可选目标数 | 分组内容 |
|---|---:|---|
| JableTV | 129 | 动态／排行、主要分类和标签组 |
| MissAV | 115 | 动态／排行、角色（标题关键词）、分类／标签和厂商组 |
| SupJav | 10 | 动态／排行和主要分类 |
| Hanime1 | 272 | 上市／上传／排行、里番／泡面番等 9 种类型、6 种时间、8 种时长与完整 240 标签 |
| Huangguo | 2 | AI 短剧、AI 漫剧；按作品更新日期筛选，展开实际分集 |

UAV Watcher 可设置为每 1–168 小时自动检查，或每天按这台电脑的本地时间在指定时刻检查；旧设置仍默认为每 24 小时。点击“立即检查”会马上运行一次，不会建立重复计划。同一番号在不同分类或网站重复出现时，会优先保留符合用户版本偏好的候选项；无法可靠识别番号时仅按完全相同的网址去重，不会猜测合并。MissAV 如果只剩少量分段暂时无法获取，已验证的片段会保留并在下一次检查时续传。

下载记录优先保存在可执行文件旁的 `.uav-watcher`；如果该位置不可写，则改用 `%APPDATA%\UAV Downloader\watch`。

## AI 字幕：下载完成后自动添加日／英／繁中 SRT

- 两个 Windows GUI 均可在下载前选择 **关闭／日文／英文／繁体中文／三语**。视频完成后只会在旁边建立所选的 `.ja.srt`、`.en.srt`、`.zh-TW.srt`，不会修改原始 MP4。如果只要求英文或繁中而翻译失败，不会留下未选择的日文 sidecar。字幕翻译默认使用无需 API Key 的本机模式。
- 日语识别始终在本机执行。默认的 **自动（推荐）** 使用固定 revision 的 [ReazonSpeech K2 v2](https://huggingface.co/reazon-research/reazonspeech-k2-v2) 与 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)，针对普通 CPU 优化，无需独立显卡；经过 SHA-256 验证的识别包约 **178 MB**，仅在第一次实际需要字幕时下载。
- 原有 [whisper.cpp](https://github.com/ggml-org/whisper.cpp) 模式仍可明确选择：**精确 large-v3-turbo q5（约 574 MB）**、**平衡 small q5（约 190 MB）**、**快速 base q5（约 60 MB）**。自动模式仅在执行失败、输出损坏或时间轴结构无效时另行下载并切换到平衡模式；不会根据对文字质量的主观猜测自行切换。
- [官方 Silero VAD](https://huggingface.co/ggml-org/whisper-vad/tree/main) 只用作语音门控；识别使用保留原始静音、带上下文且互不重叠的窗口，再将结果映射回视频的绝对时间。ReazonSpeech 使用高效的 CPU RNN-T 解码；三个 Whisper 模式使用 beam search、best-of 和温度 fallback。
- App 会记录其生成字幕所用的识别 profile 与 pipeline 来源；两者发生变化时，会重新生成由 App 建立的字幕及其衍生翻译。没有来源记录的现有 SRT，或生成后由用户修改过的 SRT，会保持不变。
- 本机英文与台湾繁体中文翻译使用固定版本、经过 SHA-256 验证的 [FuguMT](https://huggingface.co/staka/fugumt-ja-en) 与 [OPUS-MT](https://huggingface.co/Helsinki-NLP/opus-mt-en-zh) INT8 小模型，不使用 Google 或其他免费网络翻译端点。用户只需下载 UAV 应用；约 **147 MB** 的翻译组件会在第一次实际生成英文、繁中或三语字幕时由 App 自动获取，之后可离线复用。选择“关闭”／“日文”或改用 LLM API 时都不会获取它。
- 如果公司 Proxy／SSL 拦截导致自动获取失败，可将固定的 [`UAV_local_translation_v1.zip`](https://github.com/Alos21750/UAV-Downloader/releases/download/v3.1.0/UAV_local_translation_v1.zip) 原样放在 EXE 旁；也支持解压成旁边的 `UAV_local_translation_v1` 文件夹。App 仅在文件大小、SHA-256 和逐文件 manifest 全部验证通过后使用，无需猜测 AppData 子目录。
- 可选 API 扩展支持 **OpenAI、Anthropic、Gemini** 和 **OpenAI-compatible** API；兼容模式可连接 DeepSeek、OpenRouter、Groq、Ollama、LiteLLM 等服务。影音内容中只有识别后的字幕文字会发送到所选服务；API 验证和普通连接信息也会正常发送，但视频与音频始终保留在本机。
- 用户自行提供的 API Key 会通过 Windows DPAPI，使用当前登录的 Windows 帐号加密保存；项目与 EXE 不包含任何 API Key。各服务的价格、额度、数据处理和使用政策由相应供应商决定，使用前请自行确认。
- 本机翻译会让每个 cue 保持原有时间轴，并使用 900 多组由维护者编写和审核的成人语境、安全／同意、拍摄隐私、现场指示和日常短语，同时加入保守的台湾用语修正与版本化 exact-match 翻译记忆；不会使用可能颠倒“停／不要停”含义的模糊匹配。
- UAV Browser 的视频下载与字幕处理使用独立队列；字幕逐个在后台生成，不占用 1–32 个视频下载名额。
- 生成速度取决于 CPU、视频长度、实际语音比例和所选翻译服务；三语共用同一次本机语音识别。本机模式也会复用中间翻译结果，避免重复推理。

## 支持范围

| 网站 | UAV Browser 浏览／搜索／下载 | UAV Watcher 分类监控 | Docker／CLI 网址下载 |
|---|:---:|:---:|:---:|
| JableTV | ✓ | ✓ | ✓ |
| MissAV | ✓ | ✓ | ✓ |
| SupJav | ✓ | ✓ | ✓ |
| Hanime1 | ✓ | ✓ | ✓ |
| Huangguo | ✓ | ✓ | ✓ |

网站和 CDN 可能随时调整；如果某个网站失效，请先确认正在使用最新版本，再附上可复现信息提交 Issue。

Hanime1 支持官方 `watch?v=` 网址、站内搜索、分页，以及可组合的排序、类型、上架时间、时长和完整 240 标签；里番／泡面番的精简列表版式也能正确解析。下载时会实时解析站方签名 MP4，按画质偏好选择可用来源，并支持最多 4 路分段、断线续传和单路备用。

## 从源代码运行

需要 **Python 3.12+** 与 Tk；这与当前固定版本的 NumPy 最低要求一致。

```bash
git clone https://github.com/Alos21750/UAV-Downloader.git
cd UAV-Downloader
python -m pip install -e .

# 完整 GUI
uav-browser

# 分类自动监控工具
uav-watcher

# 单个网址、无 GUI，并指定保存位置与每片 3 个下载线程
uav-browser --nogui --url "https://jable.tv/videos/example/" --output "/path/to/downloads" --max-workers-per-video 3
```

`-o` 是 `--output` 的简写；若省略，默认保存在 `./download`。`--max-workers-per-video` 接受 1–16，可在 Proxy 负载较高时调低。

Linux 若未内置 Tk，请先通过系统包管理器安装 `python3-tk`。macOS／Linux 使用源代码运行；免安装 EXE 仅提供给 Windows。

## Docker / NAS

公开镜像为 `ghcr.io/alos21750/uav-downloader:latest`，GitHub Actions 会构建 amd64 和 arm64 版本。

```bash
# 下载单个网址；将主机文件夹挂载到 /downloads
docker run --rm -v "/path/to/downloads:/downloads" \
  ghcr.io/alos21750/uav-downloader:latest "https://jable.tv/videos/example/"

# docker compose：直接传入网址
docker compose run --rm uav "https://jable.tv/videos/example/"

# 或将网址逐行写入 ./downloads/urls.txt
docker compose run --rm uav
```

可用环境变量：

| 变量 | 用途 |
|---|---|
| `RESOLUTION` | `highest`、`1080`、`720`、`480`、`360`、`lowest` |
| `MAX_WORKERS_PER_VIDEO` | 每个视频的分段工作线程上限，范围 1–16；调低可减轻 Proxy 负载 |
| `URL` / `URLS` | 传入一个或多个网址 |
| `URLS_FILE` | 网址列表；默认为 `/downloads/urls.txt` |
| `DOWNLOAD_DIR` | 容器内保存位置；默认为 `/downloads` |

Docker 是无界面、执行完即退出的下载任务，不包含 UAV Browser 或 UAV Watcher GUI。

## 遇到问题

提交 [GitHub Issue](https://github.com/Alos21750/UAV-Downloader/issues/new) 时，请提供：

- App 版本、使用的工具和操作系统。
- 网站与可复现网址，以及预期／实际结果。
- 如果程序崩溃，请附上可执行文件旁的 `crash_log.txt` 或 `crash_native.log`。
- 不要上传 Cookie、Proxy 帐号密码、Token 或其他私密信息。

需要 Proxy 时，可在 UAV Browser“设置”或 UAV Watcher 顶部选择自定义代理、Windows 系统代理或禁用。两个 GUI 共用该设置，而且只作用于本程序；Windows 模式目前支持已启用的手动 ProxyServer。PAC 配置网址会被提示但不会执行，尚不支持 WPAD 自动检测。

## Stars 与项目活动

<p align="center">
  <img src="./docs/assets/star-history.svg" width="100%" alt="UAV Downloader 已验证的 GitHub Star 历史" />
</p>

图表由本仓库的 GitHub Actions 使用只读 repository token 取得当前 stargazer 的 `starredAt` 时间后生成；不会请求或输出帐号名称。只有数据或图表格式变化时才会更新。因此曲线表示“目前仍为仓库点 Star 的帐号”的加入日期；已经取消 Star 的帐号不包含在数据中。

<details>
<summary>为什么不再使用旧的 api.star-history.com 图片？</summary>

GitHub 在 2026 年 7 月限制了 stargazer 列表访问，导致旧的匿名 Star History 图片端点失效。本项目现在通过自己的 GitHub Actions 权限生成静态 SVG，既避免 README 出现失效图片，也不会把 Token 放入 README。参考：[GitHub 公告](https://github.blog/changelog/2026-06-30-upcoming-access-restrictions-to-public-api-endpoints-and-ui-views/) · [Star History 说明](https://www.star-history.com/blog/github-stargazer-api-restriction/)

</details>

## 许可证与使用责任

代码采用 [Apache License 2.0](./LICENSE)。本工具仅供合法的个人或研究用途；请遵守所在地法律、网站条款和内容权利，只下载您有权访问的内容。

版本变更与已解决的问题请查看 [Releases](https://github.com/Alos21750/UAV-Downloader/releases)。

<p align="center">由 <a href="https://github.com/Alos21750">ALOS</a> 构建和维护。</p>
