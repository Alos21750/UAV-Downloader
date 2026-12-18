<p align="center">
  <a href="./README.md">繁體中文</a> · <a href="./README.zh-CN.md">简体中文</a> · <strong>English</strong> · <a href="./README.ja.md">日本語</a> · <a href="./MANUAL.th.md">คู่มือภาษาไทย</a>
</p>

<h1 align="center">UAV Downloader</h1>

<p align="center">
  Desktop downloading and category monitoring for JableTV, MissAV, SupJav, Hanime1, and Huangguo, with <strong>built-in AI subtitles</strong>.<br />
  <strong>Download the video, then automatically add AI subtitles:</strong> local Japanese speech transcription can create Japanese, English, and Traditional Chinese SRT files.<br />
  Use <strong>UAV Browser</strong> to browse and pick videos, or <strong>UAV Watcher</strong> to keep watching selected feeds.<br />
  <strong>The real differentiator is unattended automation:</strong> schedule a category once, then discover, deduplicate, download, and subtitle new releases automatically.
</p>

<p align="center">
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Alos21750/UAV-Downloader?style=flat-square&label=release&color=ff5263" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader/releases"><img alt="Total downloads" src="https://img.shields.io/github/downloads/Alos21750/UAV-Downloader/total?style=flat-square&label=downloads&color=2ea44f" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader"><img alt="GitHub stars" src="https://img.shields.io/github/stars/Alos21750/UAV-Downloader?style=flat-square&logo=github&color=f5b942" /></a>
  <a href="./LICENSE"><img alt="Apache 2.0 license" src="https://img.shields.io/github/license/Alos21750/UAV-Downloader?style=flat-square" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader/pkgs/container/uav-downloader"><img alt="Docker amd64 and arm64" src="https://img.shields.io/badge/Docker-amd64%20%7C%20arm64-2496ed?style=flat-square&logo=docker&logoColor=white" /></a>
</p>

<p align="center">
  <strong><a href="https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Browser.exe">Download UAV Browser</a></strong>
  ·
  <strong><a href="https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Watcher.exe">Download UAV Watcher</a></strong>
  ·
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest">UAV Watcher portable ZIP (v3.1.0+)</a>
  ·
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest">View the latest release</a>
</p>

> [!TIP]
> **Fully local by default, with no API key and no uploads.** After a download, UAV Browser and UAV Watcher can create selectable `.ja.srt`, `.en.srt`, and `.zh-TW.srt` sidecars without modifying the MP4. You can optionally connect a common LLM API; recognized subtitle text is then the only media-derived content sent, alongside required API authentication and ordinary connection metadata—never video or audio.

<p align="center">
  <img src="./docs/assets/uav-browser.png" width="100%" alt="UAV Downloader UAV Browser v3.1.0 English dark interface with JableTV, MissAV and SupJav browse tabs" />
</p>

## Release notes

[All releases and downloads](https://github.com/Alos21750/UAV-Downloader/releases)

### [v4.0.0](https://github.com/Alos21750/UAV-Downloader/releases/tag/v4.0.0) — Latest Huangguo listings, queue search and merge recovery

Both Huangguo categories now read the latest series from the first page. Watcher counts skipped series, not episodes. Browser searches the entire queue by site, title or URL within a status filter (Esc clears); NAS searches URLs, states and resolutions. During merge, missing, too-short or invalid-header HLS files trigger one repair pass for affected segments only. Incomplete jobs keep resumable data. This does not resolve upstream HTTP 403 refusals.

### [v3.8.8](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.8) — Smoother queues and clearer MissAV listing errors

Browser does less work on large queues, and NAS status polling holds the worker lock for less time. Watcher avoids idle progress redraws and preserves your place when reading older logs. MissAV now distinguishes usable cards and confirmed empty listings from error pages or JavaScript-only searches. This does not fix upstream segment refusals.

### [v3.8.7](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.7) — Long speech no longer aborts subtitle generation

Fixes #76: continuous speech longer than a recognition window is split into adjoining windows on the original timeline. If v3.8.6 stopped on an existing video, generate subtitles again from the local file; no new download is needed.

### [v3.8.6](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.6) — Safe resume when the source or quality changes

Browser and Watcher no longer mix segments from different sources, qualities, or timelines in one MP4. Cancellation waits for writers to finish, and retries keep only one managed set of segments per output. Upgrading from v3.8.5 or earlier leaves old segments untouched, but the first resume may need to download them again. [How the cache works](docs/transfer-cache.md)

### [v3.8.5](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.5) — Storage errors survive cancellation and restart

Stopping a download no longer hides a disk error from a write already in progress. After restarting, the Docker/NAS queue still tells you to check the disk and resume manually. Browser clipboard suggestions no longer replace a URL you are typing.

### [v3.8.4](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.4) — MissAV: distinguish rate limits from refused segments

MissAV downloads in the same process honor a valid HTTP 429/503 `Retry-After` for the same origin without pausing other origins. For a segment HTTP 403, Browser and Watcher explain that the source refused the request and the cache was kept. This does not grant access to refused segments.

### [v3.8.3](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.3) — MissAV: check the first missing segment before a batch

If that segment still returns 403 on resume, UAV keeps the verified segments and stops requesting the rest of the batch. Browser counts cached segments toward progress even when the retry downloads nothing new.

### [v3.8.2](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.2) — Keep partial export available after restarting Browser

Browser saves MissAV export receipts with the queue. After a failed retry or restart, you can still export the verified, uninterrupted beginning to a separate `*.partial.mp4`, without skipping gaps or overwriting the final video. When moving the queue CSV, keep its adjacent `.receipts` directory with it and leave the media cache in place.

### [v3.8.1](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.1) — role tracking and responsive layouts

In Watcher → MissAV → **Roles (title keywords)**, choose any of 13 roles. They share a scan of the first 10 recent-feed pages. Titles without matching words are not included. Selecting the full Latest feed still tracks all its items.

Browser moves search to a second row when space is tight. Watcher keeps its categories and controls accessible in shorter windows. The NAS queue switches between one and two columns and avoids redrawing unchanged jobs.

### [v3.8.0](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.0) — missing segments and partial export

Browser can export the verified beginning of an incomplete MissAV download from the current session to a separate `*.partial.mp4`. Diagnostics identify missing segments and their failure reasons. HLS downloads also honor per-segment AES-128 keys and IVs when a playlist rotates keys.

### v3.7.0: clearer desktop UI and custom bandwidth limits

- More readable small text, aligned explanations and improved light/dark contrast. Watcher settings use responsive cards and preserve the action row in short windows.
- Enter a custom **MB/s cap** in Watcher's main screen or Browser's download toolbar/settings, e.g. `2.5`. `0` is unlimited; supported range is `0.01–10000`. Enter, focus loss and normal window close save the preference.
- All media workers **in one app process share the cap**. MB/s retains the 1024²-byte convention; socket buffers can cause brief bursts. Other app instances and AI model downloads are separate.
- More responsive cancellation/unlimited changes, less redundant UI repainting, localized queue controls and useful empty-queue guidance.
- Huangguo collections still require compatible streams: **no automatic transcoding** in this release. Matching visible resolution does not guarantee identical codec, time-base or audio settings; incompatible inputs stop safely and retain episode caches.

### v3.6.0: Huangguo collections — all episodes, one MP4

- In **UAV Watcher → Show settings**, enable **Huangguo: combine all episodes into one MP4**. It is off by default; ordinary per-episode downloads stay unchanged. Changes take effect on the next scan and apply only to Huangguo jobs in Watcher.
- Episodes of the same series are combined in **numeric EP order**, using the episodes actually found in the scan—not a claim that the series has ended. Newly discovered episodes trigger a complete rebuild; the previous collection is replaced atomically only after success.
- Uses Huangguo's per-site destination and series-update-date filter. Episode caches are retained for interrupted retries and later additions, so allow extra disk space.
- A missing episode or failed download delays the collection rather than silently skipping a part. Incompatible video/audio formats produce a clear error and keep the cache. Joining uses stream copy, not re-encoding or forced conversion of incompatible inputs.
- Browser, CLI, and the Web queue continue downloading individual episodes. This feature does not add Chinese speech recognition; combining videos does not itself generate Chinese subtitles.

### v3.5.1: Huangguo playback and Watcher fixes

- Supports Huangguo's new anonymous playback lookup: playback URLs are no longer embedded in HTML. Uses the normal public endpoint without importing login credentials or bypassing access restrictions.
- Watcher no longer labels source-resolution failures as `invalid URL` or permanently skips them. Failed scans remain incomplete; legacy false-skip entries are reconsidered without deleting successful downloads or date/version exclusions.
- Independently reviewed PR #66 recovers missing Hanime1 titles from the matching download page, without discarding an existing playable source when optional title lookup fails.
- Keeps the current desktop interface; no Qt/Tauri migration. [Maintenance review](docs/maintenance/2026-11-15-issue-audit.md).

### v3.5.0: responsiveness and reliability

- Bounded, short-lived in-memory Huangguo episode metadata caching and concurrent request sharing; update markers invalidate entries. Playback URLs and authentication headers are never cached.
- Page changes, scan cancellation, and Watcher stop now reach Huangguo metadata work. Pending network calls may still take their bounded timeout. Offset-aware update dates use the Taipei calendar date.
- Watcher builds each site's categories on demand in small batches and debounces filtering, while preserving selections for unopened sites and per-site destination/date settings.
- Distinguishes proxy/network failures, ordinary HTTP errors, and site challenges; fixes query-only HLS child URLs after manifest redirects.
- See the [issue/PR audit](docs/maintenance/2026-11-10-issue-audit.md) and [HGhub design/license review](docs/hghub-review.md). UAV remains Apache-2.0; no HGhub noncommercial implementation was copied.

### New in v3.4.0: Huangguo short dramas

- Public Huangguo episode URLs work in Browser, Watcher, CLI, and the Web download queue.
- Browser/Watcher offer AI short-drama and AI cartoon categories. Listings expand the actual episode links; missing episode numbers are not invented. A direct episode URL downloads that episode only; the root video URL means episode 1.
- Site-prefixed episode identifiers prevent title/episode collisions. Watcher supports shared or separate destination/date settings.
- Huangguo date filtering uses the site's **series update date**, not each episode's release date; episodes of a series may share that date. Unknown dates are skipped, never assumed to be today.
- Support currently covers HLS with MPEG-TS segments, not fMP4, DASH, or private player protocols. Encrypted site thumbnails are not decrypted; the interface shows a placeholder.
- No login, paywall, or access-control bypass. The subtitle engine remains Japanese-focused; this does not add a Chinese speech-recognition model.

### Fixed in v3.3.1

- SupJav FST follows the player's source priority, including relative URLs and explicitly HLS-typed non-`.m3u8` URLs. Actual quality still depends on the provider.
- Invalid pages no longer appear as empty search results; an invalid saved-settings response allows the normal request fallback to continue. Genuine Cloudflare blocks remain visible errors, not guaranteed bypasses.
- Watcher marks listing failures as incomplete for retry instead of incorrectly completing the first scan; healthy sites continue processing.

### New in v3.3.0

- Thai interface and [Thai manual](MANUAL.th.md), plus richer persistent queue controls: import/export, filters, pause/resume, scheduling and bounded retries.
- [Optional Docker Web UI](docs/docker-cli.md#nas-web-queue-opt-in): authenticated persistent URL queue, progress, cancel/retry and storage-error halt; CLI remains the default.
- **Preview ↗** beside Select opens the source's full player in your system browser without downloading. Embedded playback remains an open proposal.
- Hardened filename templates, MissAV variant identity, URL/path validation, CSV export and storage diagnostics. Full-result scans no longer silently stop at 50 pages.

### Previous: v3.2.1

Browser now closes safely during startup; background UI updates run on the main thread.

- Generate subtitles for existing videos from Download → Subtitle Local Files.
- Enable optional slow/stalled-download requeue in Settings (default off).
- Watcher scans beyond the former 50-page cap and can keep all release variants
  in separate `versions/<kind>` folders under each site's selected destination.
- SupJav supports EVS, VAS, LUC and VOE alongside existing sources; HTTP 429 waits
  and retries, while real 403 challenges still require a valid session.
- Destination write errors stop downloads instead of retrying disk failures
  as network errors. Check the device before explicitly resuming.

## Three workflows, one download core

| What you want to do | Choose | Workflow |
|---|---|---|
| Browse, search, and pick individual videos | **UAV_Browser.exe** | Browse cards, multi-select, queue, or download now |
| Automatically follow new releases unattended | **UAV_Watcher.exe** | Choose sites, categories, a date, version priority, and schedule; discovery, deduplication, downloading, and subtitles then run automatically |
| Defender reports a detection on the one-file UAV Watcher | **UAV_Watcher_portable.zip** | Verify the hash and detection details before evaluating the fallback that does not temporarily self-extract; stop and report it if the fallback is also detected |
| Run headlessly on a NAS or server | **Docker / CLI** | Pass one or more URLs, or mount a `urls.txt` file |

If you are unsure, start with **UAV Browser**. Both Windows executables are portable, need no Python installation, and include ffmpeg in the release build.

> [!NOTE]
> Each release provides `UAV_Browser.exe`, `UAV_Watcher.exe`, `UAV_Watcher_portable.zip`, `UAV_SHA256SUMS.txt`, and the bundled FFmpeg's corresponding source archive, `UAV_FFmpeg_7.1_Corresponding_Source.tar.xz`. **Ordinary users do not need the source archive or a separate FFmpeg installation.** The app fetches AI components automatically on first use, so users do not need to download or extract model packs. Legacy ALOS and Jable filenames are no longer published.

Learn more: [UAV Browser](./docs/uav-browser.md) · [UAV Watcher unattended automation](./docs/uav-watcher.md) · [AI subtitles](./docs/ai-subtitles.md) · [Docker / CLI](./docs/docker-cli.md) · [migrate to UAV](./docs/migration-to-uav.md)

## Windows: start in 30 seconds

1. Download [UAV_Browser.exe](https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Browser.exe) or [UAV_Watcher.exe](https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Watcher.exe).
2. Put the file in a writable folder and double-click it.
3. Pick a language on first launch. You can later switch among English, 繁體中文, 简体中文, 日本語, plus light and dark themes.

The full-size merge/MP4-remux workspace used after progress reaches 100%, plus large WAV/ASR subtitle scratch files, now stays on the video's selected destination volume instead of Windows `%TEMP%` (normally C:).

SmartScreen reputation warnings and Defender Antivirus quarantine are different events. Read [Windows download and security verification](./WINDOWS_SECURITY.md) first: verify `UAV_SHA256SUMS.txt` and GitHub provenance, and do not weaken protection when Defender reports a threat name.

## UAV Browser: browse, pick, download

1. Open Browse, choose JableTV, MissAV, SupJav, Hanime1, or Huangguo, then select a category or search. Hanime1 also has a full filter that combines genre, sort, date, duration, and 240 tags.
2. Select multiple cards and add them to the queue, or download the selection immediately.
3. You can also paste URLs on the Download tab or import a `.txt` / `.csv` list.
4. Use Settings for the destination, quality, filename format, concurrent videos, per-video workers, speed limit, AI subtitles, and proxy.

| Capability | Current behavior |
|---|---|
| Download queue | Per-item state, progress, and speed; queue persistence; stop and immediately requeue an active item, or retry one failed item |
| Concurrency | 2 video downloads by default, up to 32; AI subtitles run in a separate background queue without occupying download slots |
| Per-video workers | The setting accepts 1–16. MissAV is automatically limited to 4 per video and 8 total with longer tail retries; SupJav/Hanime1 direct downloads use at most 4. Lower this when using a proxy to reduce load |
| Quality preference | Highest, 1080p, 720p, 480p, 360p, or Lowest; actual variants depend on the source |
| Filename format | `Code + full title` by default, or `Code only`, which keeps everything before the first whitespace, such as `FC2-PPV-1234567` |
| AI subtitles | Off, Japanese, English, Traditional Chinese, or all three; translation is local by default, with an optional user-configured LLM API; output is selectable sidecar SRT files |
| URL input | Clipboard detection, manual paste, and text/CSV batch import |
| Proxy | Custom HTTP, HTTPS, SOCKS4, or SOCKS5, or the enabled Windows manual ProxyServer; no change to the Windows global proxy |
| Updates | Background GitHub Release check; the user confirms before installing an update |

## UAV Watcher: monitor categories automatically

<p align="center">
  <img src="./docs/assets/uav-watcher.png" width="100%" alt="UAV Watcher v3.1.0 Traditional Chinese dark interface showing MissAV categories, date, quality, version priority, and AI subtitles" />
</p>

1. Choose a destination. If left unset, UAV Watcher creates `tmp` beside the executable.
2. Select Show settings to change the shared baseline date and folder, or assign a separate date and destination to each site. Quality, filename format, per-video workers, version priority, AI subtitles, and proxy remain configurable there too.
3. Search and select categories on any of the five site tabs; group-wide selection is available.
4. Select Schedule to check every 1–168 hours or once a day at a specified computer-local time.
5. Press Start Monitoring. Categories remain visible; progress appears only while work is active, and Show activity opens the log area when needed.

| Site | Selectable targets | Groups |
|---|---:|---|
| JableTV | 129 | Feeds/rankings, primary categories, and tag groups |
| MissAV | 115 | Feeds/rankings, roles (title keywords), categories/tags and makers |
| SupJav | 10 | Feeds/rankings and primary categories |
| Hanime1 | 272 | Release/upload/ranking feeds, 9 genres including Ura and short anime, 6 date ranges, 8 durations, and all 240 tags |
| Huangguo | 2 | AI short dramas and AI cartoons; filter by series update date and expand actual episode links |

UAV Watcher can check every 1–168 hours or once a day at a specified time using this computer's local time; existing settings continue to default to every 24 hours. Check Now runs one immediate check without creating another recurring schedule. When the same recognized title code appears across categories or sites, the candidate matching your selected version priority is kept. If a code cannot be identified reliably, only an identical URL is deduplicated—UAV Watcher does not guess. If a MissAV download temporarily ends with only a few segments missing, validated chunks are retained and resumed on the next check.

State is stored in `.uav-watcher` beside the executable when writable, otherwise in `%APPDATA%\UAV Downloader\watch`.

## AI subtitles: download first, get selectable Japanese, English, and Traditional Chinese SRTs

- Both Windows GUIs offer **Off / Japanese / English / Traditional Chinese / all three** before download. When a video finishes, the app creates only the selected `.ja.srt`, `.en.srt`, and/or `.zh-TW.srt` sidecars without modifying the MP4. If only English or Chinese is requested and translation fails, no unrequested Japanese sidecar is left behind. Subtitle translation defaults to the local mode, which requires no API key.
- Japanese transcription always stays local. The default **Auto (recommended)** profile uses pinned revisions of [ReazonSpeech K2 v2](https://huggingface.co/reazon-research/reazonspeech-k2-v2) and [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx). It is optimized for ordinary CPUs and needs no discrete GPU. Its SHA-256-verified recognition pack is approximately **178 MB** and downloads only when subtitles are first requested.
- The original [whisper.cpp](https://github.com/ggml-org/whisper.cpp) profiles remain explicitly selectable: **Accurate, large-v3-turbo q5, ~574 MB**; **Balanced, small q5, ~190 MB**; and **Fast, base q5, ~60 MB**. Auto downloads and falls back to Balanced only after an execution failure, corrupt output, or invalid timeline structure; it does not guess whether otherwise valid text is “good enough.”
- [Official Silero VAD](https://huggingface.co/ggml-org/whisper-vad/tree/main) is used only as a speech gate. Transcription runs on context-rich, non-overlapping windows that retain the original silence, then remaps cues to absolute video time. ReazonSpeech uses CPU-efficient RNN-T decoding; the three Whisper profiles use beam search, best-of candidates, and temperature fallback.
- The app records the recognition profile and pipeline provenance of subtitles it generates. A change to either retriggers app-generated recognition and derived translations, while pre-existing SRT files without provenance and user-edited SRT files are preserved unchanged.
- Local English and Taiwan Traditional Chinese translation uses pinned, SHA-256-verified [FuguMT](https://huggingface.co/staka/fugumt-ja-en) and [OPUS-MT](https://huggingface.co/Helsinki-NLP/opus-mt-en-zh) INT8 models. It does not use Google or another free network translation endpoint. Users download only the UAV app; the app automatically fetches the approximately **147 MB** translation component when an English, Traditional Chinese, or all-three job first starts, then reuses it offline. Off, Japanese-only, and LLM API jobs do not fetch it.
- If a corporate proxy or SSL interceptor prevents that automatic fetch, place the pinned [`UAV_local_translation_v1.zip`](https://github.com/Alos21750/UAV-Downloader/releases/download/v3.1.0/UAV_local_translation_v1.zip) unchanged beside the EXE. An extracted sibling folder named `UAV_local_translation_v1` is also accepted. The app uses it only after its size, SHA-256, and per-file manifest all verify; no AppData subfolder guesswork is required.
- Optional API extensions support the **OpenAI, Anthropic, Gemini**, and **OpenAI-compatible** APIs. The compatible option can connect to services such as DeepSeek, OpenRouter, Groq, Ollama, and LiteLLM. Recognized subtitle text is the only media-derived content sent to the selected service; required API authentication and ordinary connection metadata are also sent, while video and audio always remain local.
- User-supplied API keys are encrypted with Windows DPAPI for the current signed-in Windows account. No API key is bundled with the project or either EXE. Pricing, quotas, data handling, and acceptable-use policies depend on the chosen provider; check that provider's current terms before use.
- Local translation keeps every cue attached to its original timestamp and adds more than 900 maintainer-authored and reviewed adult-domain, safety/consent, filming-privacy, production-direction, and everyday phrases, plus conservative Taiwan wording and versioned exact-match translation memory. It deliberately avoids fuzzy matching that could invert meanings such as “stop” and “don’t stop.”
- UAV Browser keeps video downloads and subtitle processing in separate queues, so background subtitle work does not occupy any of the 1–32 video download slots.
- Runtime depends on CPU, video length, the amount of speech, and the selected translation service. All-three mode reuses one local transcription pass; local mode also reuses intermediate translation output instead of repeating inference.

## Supported scope

| Site | UAV Browser browse/search/download | UAV Watcher monitoring | Docker/CLI URL download |
|---|:---:|:---:|:---:|
| JableTV | ✓ | ✓ | ✓ |
| MissAV | ✓ | ✓ | ✓ |
| SupJav | ✓ | ✓ | ✓ |
| Hanime1 | ✓ | ✓ | ✓ |
| Huangguo | ✓ | ✓ | ✓ |

Sites and CDNs can change without notice. If one stops working, update first, then open an Issue with reproducible details.

Hanime1 support covers official `watch?v=` URLs, search, pagination, and combinable sort, genre, published-date, duration, and complete 240-tag filters. Compact Ura Anime and short-anime grids are parsed too. The downloader resolves fresh signed MP4 URLs, applies the selected quality preference, and provides up to four ranged connections, resume, and a serial fallback.

## Run from source

The current code requires **Python 3.12+** and Tk. This matches the minimum version supported by the pinned NumPy dependency.

```bash
git clone https://github.com/Alos21750/UAV-Downloader.git
cd UAV-Downloader
python -m pip install -e .

# Full GUI
uav-browser

# Category monitor
uav-watcher

# One URL, no GUI, with an explicit output directory and 3 workers per video
uav-browser --nogui --url "https://jable.tv/videos/example/" --output "/path/to/downloads" --max-workers-per-video 3
```

`-o` is the short form of `--output`. If omitted, downloads are saved under
`./download`. `--max-workers-per-video` accepts 1–16 and can be lowered to
reduce proxy load.

On Linux, install `python3-tk` with your system package manager if Tk is not already available. macOS and Linux run from source; the portable EXE release is for Windows.

## Docker / NAS

The public image is `ghcr.io/alos21750/uav-downloader:latest`. GitHub Actions builds both amd64 and arm64 variants.

```bash
# Download one URL; mount a host directory at /downloads
docker run --rm -v "/path/to/downloads:/downloads" \
  ghcr.io/alos21750/uav-downloader:latest "https://jable.tv/videos/example/"

# docker compose: pass a URL directly
docker compose run --rm uav "https://jable.tv/videos/example/"

# Or put one URL per line in ./downloads/urls.txt
docker compose run --rm uav
```

Environment variables:

| Variable | Purpose |
|---|---|
| `RESOLUTION` | `highest`, `1080`, `720`, `480`, `360`, or `lowest` |
| `MAX_WORKERS_PER_VIDEO` | Maximum segment workers per video, from 1–16; lower it to reduce proxy load |
| `URL` / `URLS` | Pass one or more URLs |
| `URLS_FILE` | URL list; defaults to `/downloads/urls.txt` |
| `DOWNLOAD_DIR` | Container destination; defaults to `/downloads` |

Docker is a headless, run-to-completion download job. It does not contain the UAV Browser or UAV Watcher GUI.

## Troubleshooting

When opening a [GitHub Issue](https://github.com/Alos21750/UAV-Downloader/issues/new), include:

- App version, selected tool, and operating system.
- Site and reproducible URL, plus expected and actual behavior.
- For a crash, attach `crash_log.txt` or `crash_native.log` from beside the executable.
- Never upload cookies, proxy credentials, tokens, or other private values.

If you need a proxy, choose a custom proxy, Windows system proxy, or Direct in UAV Browser Settings or at the top of UAV Watcher. Both GUIs share the setting and it applies only to this application. Windows mode currently supports an enabled manual ProxyServer. A PAC configuration URL is reported but not executed; WPAD auto-detection is not yet supported.

## Stars and project activity

<p align="center">
  <img src="./docs/assets/star-history.svg" width="100%" alt="Verified GitHub star history for UAV Downloader" />
</p>

The chart is generated by this repository's GitHub Actions workflow. It uses a read-only repository token to request only each current stargazer's `starredAt` timestamp; usernames are neither requested nor written. The file changes only when the data or chart format changes. The curve therefore represents join dates for accounts that currently still star the repository; removed stars are not included.

<details>
<summary>Why is the old api.star-history.com image no longer embedded?</summary>

GitHub restricted access to stargazer listings in July 2026, which broke the old anonymous Star History image endpoint. This repository now generates a static SVG with its own GitHub Actions permission, avoiding a broken README image without putting a token in the README. References: [GitHub announcement](https://github.blog/changelog/2026-06-30-upcoming-access-restrictions-to-public-api-endpoints-and-ui-views/) · [Star History explanation](https://www.star-history.com/blog/github-stargazer-api-restriction/)

</details>

## License and responsible use

Code is licensed under the [Apache License 2.0](./LICENSE). Use this tool only for lawful personal or research purposes. Follow local law, site terms, and content rights, and download only material you are authorized to access.

See [Releases](https://github.com/Alos21750/UAV-Downloader/releases) for version notes and resolved issues.

<p align="center">Built and maintained by <a href="https://github.com/Alos21750">ALOS</a>.</p>
