<p align="center">
  <a href="./README.md">繁體中文</a> · <a href="./README.zh-CN.md">简体中文</a> · <a href="./README.en.md">English</a> · <strong>日本語</strong>
</p>

<h1 align="center">UAV Downloader</h1>

<p align="center">
  JableTV、MissAV、SupJav、Hanime1、Huangguo に対応したデスクトップダウンローダー兼自動監視ツールです。<strong>AI 字幕生成</strong>を内蔵しています。<br />
  <strong>動画のダウンロード後に AI 字幕を自動追加：</strong>日本語音声をローカルで認識し、日本語・英語・繁体字中国語の SRT を出力できます。<br />
  動画を閲覧して選ぶ場合は <strong>UAV Browser</strong>、選択したカテゴリの新着を継続的に追跡する場合は <strong>UAV Watcher</strong> を使用してください。<br />
  <strong>最大の特長は無人自動運転です：</strong>カテゴリとスケジュールを一度設定すれば、新着の検出、重複排除、ダウンロード、字幕生成まで自動化できます。
</p>

<p align="center">
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest"><img alt="最新リリース" src="https://img.shields.io/github/v/release/Alos21750/UAV-Downloader?style=flat-square&label=release&color=ff5263" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader/releases"><img alt="総ダウンロード数" src="https://img.shields.io/github/downloads/Alos21750/UAV-Downloader/total?style=flat-square&label=downloads&color=2ea44f" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader"><img alt="GitHub Stars" src="https://img.shields.io/github/stars/Alos21750/UAV-Downloader?style=flat-square&logo=github&color=f5b942" /></a>
  <a href="./LICENSE"><img alt="Apache 2.0 ライセンス" src="https://img.shields.io/github/license/Alos21750/UAV-Downloader?style=flat-square" /></a>
  <a href="https://github.com/Alos21750/UAV-Downloader/pkgs/container/uav-downloader"><img alt="Docker amd64 と arm64" src="https://img.shields.io/badge/Docker-amd64%20%7C%20arm64-2496ed?style=flat-square&logo=docker&logoColor=white" /></a>
</p>

<p align="center">
  <strong><a href="https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Browser.exe">UAV Browser をダウンロード</a></strong>
  ·
  <strong><a href="https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Watcher.exe">UAV Watcher をダウンロード</a></strong>
  ·
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest">UAV Watcher portable ZIP（v3.1.0 以降）</a>
  ·
  <a href="https://github.com/Alos21750/UAV-Downloader/releases/latest">最新リリースを表示</a>
</p>

> [!TIP]
> **既定では完全ローカルで動作し、API Key もアップロードも不要です。** UAV Browser と UAV Watcher は、動画を変更せずに、プレーヤーで切り替え可能な `.ja.srt`、`.en.srt`、`.zh-TW.srt` をダウンロード後に作成できます。必要に応じて一般的な LLM API も設定できます。クラウドモードでメディア由来の情報として送信されるのは認識済み字幕テキストのみで、ほかに必要な API 認証情報と通常の接続メタデータが送信されます。動画や音声は送信されません。

<p align="center">
  <img src="./docs/assets/uav-browser.png" width="100%" alt="JableTV、MissAV、SupJav の閲覧タブを表示する UAV Downloader UAV Browser のダーク画面" />
</p>

## リリースノート

[すべてのリリースとダウンロード](https://github.com/Alos21750/UAV-Downloader/releases)

### [v4.0.0](https://github.com/Alos21750/UAV-Downloader/releases/tag/v4.0.0) — 黄果の新着一覧、キュー検索と結合時の復旧

黄果の両カテゴリで新着が 0 件になる問題を修正しました。Watcher はスキップを話数ではなく作品数で数えます。Browser では状態を絞り込み、サイト名・タイトル・URL でキュー全体を検索できます（Esc で解除）。NAS は URL・状態・解像度で検索できます。結合時に欠落、短すぎるファイル、ヘッダー異常を検出した場合、該当する HLS セグメントだけを一度再取得します。失敗時は再開用データを保持します。配信元の HTTP 403 は解消しません。

### [v3.8.8](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.8) — キュー更新を軽量化し、MissAV の一覧エラーを明確化

Browser の大きなキューと NAS の状態取得を軽量化しました。Watcher は待機中の再描画を減らし、過去のログを読んでいる間は自動スクロールしません。MissAV は動画カード、明示的な検索結果ゼロ、エラーページ、JavaScript でのみ表示される検索ページを区別します。配信元によるセグメントの拒否を解消するものではありません。

### [v3.8.7](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.7) — 長い発話で字幕生成が中断する問題を修正

継続する発話が認識ウィンドウの上限を超えた場合は、元の時間軸を保ったまま隙間なく分割します（#76）。v3.8.6 で処理が止まった動画は、再ダウンロードせずにローカルファイルから字幕を再生成できます。

### [v3.8.6](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.6) — 配信元や画質を変更しても異なる映像が混ざらないように修正

Browser と Watcher は、配信元・画質・タイムラインが異なる断片を同じ MP4 に結合しません。キャンセル時は書き込みの終了を待ってから片付け、出力ごとに保持するキャッシュは一世代だけです。v3.8.5 以前の断片は削除されませんが、アップグレード後の初回再開時は再取得が必要な場合があります。[キャッシュの仕様](docs/transfer-cache.md)

### [v3.8.5](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.5) — 停止操作と重なったディスクエラーを正しく表示

停止を押した時点で進行中の書き込みが失敗しても、キャンセルや通信エラーとは区別して表示します。Docker／NAS のキューを再起動しても、ディスク確認と手動再開の案内が残ります。Browser は入力中の URL をクリップボードの候補で上書きしません。

### [v3.8.4](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.4) — MissAV のレート制限とアクセス拒否を区別

同じプロセス内の MissAV ダウンロードは、同じ配信元からの有効な `Retry-After`（HTTP 429／503）を共有します。他の配信元は停止しません。断片が 403 の場合、Browser と Watcher は、要求が拒否されキャッシュは保持されたことを表示します。拒否された断片を取得できるようにする変更ではありません。

### [v3.8.3](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.3) — MissAV の再開時に最初の欠落セグメントを先に確認

そのセグメントが再び 403 を返した場合、検証済みの断片を保持し、残りをまとめて要求しません。再試行で新たな断片を取得できなくても、Browser の進捗にはキャッシュ済みの断片が反映されます。

### [v3.8.2](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.2) — Browser 再起動後も動画の先頭部分を保存可能に

MissAV の部分保存に必要な検証記録をキューとともに保存します。再試行の失敗後や再起動後でも、先頭から欠落なく検証できる区間を別の `*.partial.mp4` として保存でき、完成ファイルは上書きしません。キューの CSV を移動する際は隣の `.receipts` フォルダーも一緒に移し、動画キャッシュは元の場所に残してください。

### [v3.8.1](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.1) — 役柄の追跡と画面幅に合わせた配置

Watcher → MissAV → **役柄（タイトルのキーワード）** で13種類から複数選択できます。最近の更新の先頭10ページを一度だけ調べ、タイトルに該当語がない動画は対象外です。更新フィード全体も選ぶと通常どおり全件が対象です。

Browser は幅が足りない場合に検索欄を次の行へ移します。Watcher は高さの低いウィンドウでもカテゴリと操作ボタンを表示します。Web キューは幅に合わせて1列／2列に切り替わり、変化のない一覧を再描画しません。

### [v3.8.0](https://github.com/Alos21750/UAV-Downloader/releases/tag/v3.8.0) — 欠落セグメントの診断と部分保存

未完了の MissAV 動画について、Browser の起動中に検証できた先頭からの連続区間を、別の `*.partial.mp4` として保存できます。欠落した断片の位置と失敗理由を表示し、HLS の AES-128 鍵が途中で切り替わる場合も各断片に指定された鍵と IV を使用します。

### v3.7.0：読みやすい UI とダウンロード速度制限

- 小さい文字、説明の配置、明暗テーマのコントラストを改善。Watcher 設定は画面幅に応じてカードを並べ替え、小さいウィンドウでも操作ボタンを表示します。
- Watcher のメイン画面、Browser のダウンロード画面／設定で **MB/s 上限**を入力できます。例：`2.5`、`0` は無制限。`0.01–10000` に対応し、Enter、フォーカス移動、通常終了時に保存します。
- 上限は**同じアプリプロセス内の全動画ダウンロードで共有**します。MB/s は 1024² バイト換算です。通信バッファによる短い超過があり、別のアプリ起動と AI モデル取得は別枠です。
- 速度制限中のキャンセル／無制限への変更を改善し、不要な再描画を削減。主なキュー操作を翻訳し、空のリストに操作案内を追加しました。
- Huangguo 合集は互換ストリームの直接結合のみです。**自動再エンコードはありません**。同じ解像度でも形式が異なる場合は安全に停止し、各話のキャッシュを保持します。

### v3.6.0：Huangguo 合集 — 全エピソードを1つの MP4 に

- **UAV Watcher → 設定を表示**で「**Huangguo 合集：全エピソードを1つの MP4 に結合**」を有効にします。既定はオフで、従来の個別ダウンロードは変わりません。変更は次のスキャンから、Watcher の Huangguo タスクのみに適用されます。
- 同じ作品を EP の**数値順**で結合します。対象はスキャンで実際に見つかった話数であり、作品の完結を意味しません。追加話が見つかると合集を再構築し、成功した後にだけ既存ファイルをアトミックに置き換えます。
- Huangguo のサイト別保存先と作品更新日のフィルターを使用します。再試行と追加話のために各話のキャッシュを保持するので、追加のディスク空き容量が必要です。
- 欠番やダウンロード失敗を黙って飛ばさず、合集の作成を保留します。映像／音声の形式が非互換の場合はエラーを表示し、キャッシュを保持します。再エンコードせずに結合し、非互換の入力を強制変換しません。
- Browser、CLI、Web キューは引き続き各話を個別にダウンロードします。この機能は中国語音声認識を追加するものではなく、動画の結合だけで中国語字幕が生成されるわけではありません。

### v3.5.1：Huangguo の再生 URL 取得と Watcher の修正

- HTML に再生 URL を埋め込まなくなった Huangguo の新しい匿名再生情報取得に対応。通常の公開エンドポイントのみを使い、ログイン情報の取り込みやアクセス制限の回避は行いません。
- Watcher が取得失敗を `invalid URL` と誤表示し、永久にスキップする問題を修正。失敗したスキャンは再試行対象となり、旧版の誤ったスキップ記録も再確認します。成功履歴と日付・バージョンによる除外は保持します。
- 個別審査した PR #66 を採用。同じ動画のダウンロードページから Hanime1 の欠落タイトルを補完し、補完に失敗しても取得済みの再生可能な URL を保持します。
- 現在の画面構成を維持し、Qt／Tauri への移行は含みません。[メンテナンス記録](docs/maintenance/2026-11-15-issue-audit.md)。

### v3.5.0：応答性と安定性

- Huangguo のエピソード情報に、容量・有効期間を制限したメモリーキャッシュと同時リクエストの共有を追加。更新マーカーで再取得し、再生 URL や認証ヘッダーは保存しません。
- ページ変更、スキャンの取消、Watcher の停止を取得処理へ伝達します。実行中の通信は有限のタイムアウトまで待つ場合があります。時差付き更新日時は台北の日付へ統一します。
- Watcher のカテゴリをサイトごとに必要時に分割構築し、フィルター入力を短時間まとめて処理。未表示サイトの選択やサイト別の保存先・基準日は保持します。
- プロキシ／通信障害、通常の HTTP エラー、サイト認証を区別。リダイレクト後のクエリーのみの HLS 子 URL を修正しました。
- [issue／PR 監査](docs/maintenance/2026-11-10-issue-audit.md)と [HGhub の設計・ライセンス検討](docs/hghub-review.md)。UAV は Apache-2.0 を維持し、HGhub の非商用ライセンス実装はコピーしていません。

### v3.4.0：Huangguo ショートドラマ対応

- Huangguo の公開エピソード URL を Browser、Watcher、CLI、Web ダウンロードキューで利用できます。
- Browser／Watcher に AI ショートドラマと AI アニメのカテゴリを追加。一覧では実際のエピソードリンクを展開し、欠番は推測しません。個別 URL はその話のみ、動画のルート URL は第 1 話を対象にします。
- サイト・作品・話数を含む識別子で重複や上書きを防止。Watcher の保存先・基準日は共通設定またはサイト別設定を利用できます。
- Huangguo の日付フィルターにはサイトの「作品更新日」を使います。各話の公開日ではなく、同じ作品の各話が同一日付になる場合があります。日付を確認できない項目はスキップし、今日の日付で補完しません。
- 現在は MPEG-TS セグメントの HLS に対応し、fMP4、DASH、独自のプレーヤープロトコルには対応していません。サイトの暗号化サムネイルは復号せず、代替画像を表示します。
- ログイン、有料サービス、アクセス制限の回避は行いません。字幕エンジンは引き続き日本語中心で、中国語音声認識モデルの追加ではありません。

### v3.3.1 の修正

- SupJav FST はプレイヤーの優先順位に従ってソースを選択します。相対 URL と、HLS と明示された `.m3u8` 以外の URL に対応。実際の画質は配信元に依存します。
- 無効なページを検索結果ゼロとして扱わなくなりました。保存済み設定で無効な応答が返った場合は通常のリクエストも試します。実際の Cloudflare ブロックを回避できる保証はありません。
- Watcher は一覧取得の失敗を未完了として再試行し、初回スキャンを誤って完了扱いにしません。他の正常なサイトは処理を継続します。

### v3.3.0 の新機能

- タイ語 UI と[タイ語マニュアル](MANUAL.th.md)。永続キューのインポート／エクスポート、絞り込み、一時停止／再開、予約、回数制限付き再試行を追加。
- [任意の Docker Web UI](docs/docker-cli.md#nas-web-queue-opt-in)：認証付き永続 URL キュー、進捗、キャンセル／再試行、ストレージ障害時の停止。既定は引き続き CLI です。
- カードの「プレビュー ↗」で既定ブラウザーの配信元プレーヤーを開きます。ダウンロードは開始しません。アプリ内埋め込み再生は未実装です。
- ファイル名テンプレート、MissAV バージョン識別、URL／パス検証、CSV 出力、ストレージ診断を強化。全件走査の 50 ページ上限を撤廃。

### 前版：v3.2.1

Browser 起動中の終了競合を修正し、バックグラウンド UI 更新をメインスレッドで処理します。

- 「ダウンロード → ローカル動画字幕」で既存の動画に字幕を生成できます。
- 低速・停止中のダウンロードを自動再キューする設定を追加（既定は無効）。
- Watcher の 50 ページ制限を撤廃。「すべての版」はサイト別保存先の `versions/<kind>` に分けて保存します。
- SupJav の EVS、VAS、LUC、VOE ソースに対応。HTTP 429 は待機して再試行し、403 検証には有効なセッションが必要です。
- ストレージ書き込みエラーでダウンロードを停止します。機器を確認してから手動で再開してください。

## 3 つのワークフロー、1 つのダウンロードコア

| やりたいこと | 推奨ツール | 操作方法 |
|---|---|---|
| 閲覧・検索して動画を個別に選ぶ | **UAV_Browser.exe** | カードを閲覧し、複数選択してキューに追加、またはすぐにダウンロード |
| 無人で新着を自動追跡する | **UAV_Watcher.exe** | サイト、カテゴリ、基準日、バージョン優先度、スケジュールを設定し、検出・重複排除・ダウンロード・字幕生成を自動実行 |
| Defender が one-file 版 UAV Watcher を検出する | **UAV_Watcher_portable.zip** | ハッシュと検出内容を確認してから、一時自己展開を行わない代替版を評価してください。代替版も検出された場合は使用を中止して報告してください |
| NAS／サーバーで画面なしに実行する | **Docker / CLI** | 1 件以上の URL を渡すか、`urls.txt` をマウント |

迷った場合は **UAV Browser** から始めてください。どちらの Windows 実行ファイルも Python のインストールは不要で、Release 版には ffmpeg が含まれています。

> [!NOTE]
> 各 Release には `UAV_Browser.exe`、`UAV_Watcher.exe`、`UAV_Watcher_portable.zip`、`UAV_SHA256SUMS.txt` と、同梱 FFmpeg の対応ソースアーカイブ `UAV_FFmpeg_7.1_Corresponding_Source.tar.xz` が含まれます。**通常の利用ではソースアーカイブの取得や FFmpeg の別途インストールは不要です。** AI コンポーネントは初回の実利用時に App が自動取得するため、モデルパックを別途ダウンロード／展開する必要はありません。旧 ALOS／Jable ファイル名の公開も終了しています。

詳細：[UAV Browser](./docs/uav-browser.md) · [UAV Watcher の無人自動運転](./docs/uav-watcher.md) · [AI 字幕](./docs/ai-subtitles.md) · [Docker / CLI](./docs/docker-cli.md) · [UAV への移行](./docs/migration-to-uav.md)

## Windows：30 秒で開始

1. [UAV_Browser.exe](https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Browser.exe) または [UAV_Watcher.exe](https://github.com/Alos21750/UAV-Downloader/releases/latest/download/UAV_Watcher.exe) をダウンロードします。
2. 書き込み可能なフォルダーへ置き、ダブルクリックして実行します。
3. 初回起動時に言語を選択します。以後は日本語、English、繁體中文、简体中文、およびライト／ダークテーマをいつでも切り替えられます。

進捗 100% 後のフルサイズ結合／MP4 再多重化ワークスペースと、字幕認識用の大きな WAV／ASR 一時ファイルは、Windows の `%TEMP%`（通常 C:）ではなく、選択した動画保存先と同じドライブを使用します。

SmartScreen の評価警告と Defender Antivirus の隔離は別の事象です。まず [Windows のダウンロードとセキュリティ検証](./WINDOWS_SECURITY.md)を読み、`UAV_SHA256SUMS.txt` と GitHub provenance を確認してください。Defender が脅威名を表示した場合、保護設定を安易に弱めないでください。

## UAV Browser：閲覧・選択・ダウンロード

1. 「閲覧」で JableTV、MissAV、SupJav、Hanime1、Huangguo のいずれかを選び、カテゴリを開くか検索します。Hanime1 ではジャンル、並び順、公開日、再生時間、240 タグを組み合わせる詳細フィルターも利用できます。
2. 複数の動画を選択してキューに追加するか、そのままダウンロードします。
3. 「ダウンロード」タブへ URL を貼り付けるほか、`.txt` / `.csv` から複数 URL を取り込めます。
4. 「設定」で保存先、画質、ファイル名、同時ダウンロード数、動画ごとのワーカー数、速度制限、AI 字幕、Proxy を調整できます。

| 機能 | 現在の動作 |
|---|---|
| ダウンロードキュー | 項目ごとに状態、進捗、速度を表示し、キューを保存します。実行中の項目は停止して最優先で再キューでき、失敗した項目は個別に再試行できます |
| 同時ダウンロード | 既定は 2 本、最大 32 本です。AI 字幕は別のバックグラウンドキューで処理され、動画のダウンロード枠を使用しません |
| 動画ごとのワーカー | 設定範囲は 1–16 です。MissAV は自動的に動画ごと最大 4、全体最大 8 接続に制限され、終盤の再試行も延長されます。SupJav／Hanime1 の直接ダウンロードは最大 4 接続です。Proxy の負荷を下げる場合は小さい値にしてください |
| 画質設定 | 最高、1080p、720p、480p、360p、最低。実際に利用できる画質は配信元によって異なります |
| ファイル名 | 既定は「品番＋完全タイトル」です。「品番のみ」では最初の空白より前（例: `FC2-PPV-1234567`）を使用できます |
| AI 字幕 | オフ、日本語、英語、繁体字中国語、3 言語。翻訳は既定でローカル実行され、任意で LLM API を設定できます。同名の切り替え可能な SRT として出力されます |
| URL 入力 | クリップボード検出、手動貼り付け、テキスト／CSV 一括取り込み |
| Proxy | 独自の HTTP、HTTPS、SOCKS4、SOCKS5、または Windows で有効な手動 ProxyServer を使用できます。Windows のグローバル設定は変更しません |
| 更新 | バックグラウンドで GitHub Release を確認し、新版のインストール前にユーザーへ確認します |

## UAV Watcher：カテゴリの新着を自動監視

<p align="center">
  <img src="./docs/assets/uav-watcher.png" width="100%" alt="MissAV のカテゴリ、日付、画質、バージョン優先度、AI 字幕を表示する UAV Watcher のダーク画面" />
</p>

1. 保存先を選択します。未指定の場合、実行ファイルの隣に `tmp` が自動作成されます。
2. 「設定を表示」で共通の基準日と保存先、または各サイトの日付とフォルダーを指定できます。画質、ファイル名、動画ごとのワーカー数、バージョン優先度、AI 字幕、Proxy も同じ画面で変更できます。
3. 5 サイトのタブでカテゴリを検索して選択します。グループ単位の全選択にも対応しています。
4. 「スケジュール」で 1–168 時間ごとの確認、またはコンピューターのローカル時刻による毎日の確認時刻を設定します。
5. 「監視開始」を押します。カテゴリは常に表示され、スキャンまたはダウンロード中のみ進捗が表示されます。ログが必要な場合は「アクティビティを表示」を押します。

| サイト | 選択可能な対象数 | グループ内容 |
|---|---:|---|
| JableTV | 129 | フィード／ランキング、主要カテゴリ、タググループ |
| MissAV | 115 | フィード／ランキング、役柄（タイトルのキーワード）、カテゴリ／タグ、メーカー |
| SupJav | 10 | フィード／ランキング、主要カテゴリ |
| Hanime1 | 272 | 新着／ランキング、裏番／ショートアニメを含む 9 ジャンル、6 期間、8 再生時間、全 240 タグ |
| Huangguo | 2 | AI ショートドラマ、AI アニメ。作品更新日で絞り込み、実際の各話リンクを展開 |

UAV Watcher は 1–168 時間ごと、またはこのコンピューターのローカル時刻で毎日指定時刻に確認できます。既存設定の既定値は引き続き 24 時間です。「今すぐ確認」は重複スケジュールを作成せずに 1 回だけ直ちに実行します。同じ識別番号がカテゴリやサイトをまたいで重複した場合、設定したバージョン優先度に合う候補を残します。番号を確実に識別できない場合は完全に同一の URL だけを重複排除し、推測による統合は行いません。MissAV で一時的に少数のセグメントだけ取得できなかった場合、検証済みの部分は保持され、次回確認時に再開されます。

ダウンロード履歴は、書き込み可能な場合は実行ファイルの隣の `.uav-watcher` に保存されます。書き込めない場合は `%APPDATA%\UAV Downloader\watch` を使用します。

## AI 字幕：ダウンロード後に日／英／繁体字中国語 SRT を自動追加

- どちらの Windows GUI でも、ダウンロード前に **オフ／日本語／英語／繁体字中国語／3 言語**を選択できます。動画の完了後、選択した `.ja.srt`、`.en.srt`、`.zh-TW.srt` だけを隣に作成し、元の MP4 は変更しません。英語または中国語だけを要求して翻訳に失敗した場合、要求していない日本語 sidecar は残りません。字幕翻訳の既定は API Key 不要のローカルモードです。
- 日本語音声認識は常にローカルで実行されます。既定の **自動（推奨）** プロファイルは、固定 revision の [ReazonSpeech K2 v2](https://huggingface.co/reazon-research/reazonspeech-k2-v2) と [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) を使用します。一般的な CPU 向けに最適化され、専用 GPU は不要です。SHA-256 検証済みの認識パックは約 **178 MB** で、実際に字幕を初めて要求したときだけダウンロードされます。
- 従来の [whisper.cpp](https://github.com/ggml-org/whisper.cpp) プロファイルも明示的に選択できます：**高精度 large-v3-turbo q5（約 574 MB）**、**バランス small q5（約 190 MB）**、**高速 base q5（約 60 MB）**。自動モードがバランス版を追加ダウンロードして切り替えるのは、実行失敗、出力破損、またはタイムライン構造が無効な場合だけです。正常な文字列の品質を推測して勝手に切り替えることはありません。
- [公式 Silero VAD](https://huggingface.co/ggml-org/whisper-vad/tree/main) は発話ゲートとしてのみ使用されます。認識は元の無音を保持した、文脈を含む重複しないウィンドウで実行し、結果を動画の絶対時刻へ戻します。ReazonSpeech は CPU 効率の高い RNN-T デコードを使用し、3 種類の Whisper プロファイルは beam search、best-of 候補、temperature fallback を使用します。
- App は生成した字幕の認識プロファイルとパイプラインの provenance を記録します。いずれかが変更された場合は App 生成字幕と派生翻訳を再生成しますが、provenance のない既存 SRT やユーザーが編集した SRT は変更せずに保持します。
- ローカルの英語および台湾繁体字中国語翻訳には、固定版かつ SHA-256 検証済みの [FuguMT](https://huggingface.co/staka/fugumt-ja-en) と [OPUS-MT](https://huggingface.co/Helsinki-NLP/opus-mt-en-zh) INT8 小型モデルを使用します。Google やその他の無料オンライン翻訳エンドポイントは使用しません。ユーザーがダウンロードするのは UAV App だけです。約 **147 MB** の翻訳コンポーネントは英語、繁体字中国語、または 3 言語の処理を初めて開始したとき App が自動取得し、以後はオフラインで再利用します。オフ、日本語のみ、LLM API では取得しません。
- 企業 Proxy／SSL インターセプターで自動取得できない場合は、固定版 [`UAV_local_translation_v1.zip`](https://github.com/Alos21750/UAV-Downloader/releases/download/v3.1.0/UAV_local_translation_v1.zip) を変更せず EXE の隣へ置いてください。隣の `UAV_local_translation_v1` フォルダーへ展開した形も認識します。サイズ、SHA-256、全ファイル manifest が一致した場合だけ使用するため、AppData の配置先を推測する必要はありません。
- オプションの API 拡張は **OpenAI、Anthropic、Gemini**、および **OpenAI-compatible** API に対応しています。互換モードでは DeepSeek、OpenRouter、Groq、Ollama、LiteLLM などへ接続できます。選択したサービスへ送信されるメディア由来の情報は認識済み字幕テキストだけです。必要な API 認証情報と通常の接続メタデータも送信されますが、動画と音声は常にローカルに残ります。
- ユーザーが入力した API Key は、現在サインインしている Windows アカウント用の Windows DPAPI で暗号化して保存されます。プロジェクトや EXE に API Key は含まれません。料金、使用量上限、データ処理、利用規約は選択したプロバイダーによって異なるため、使用前に最新条件を確認してください。
- ローカル翻訳では各 cue を元のタイムスタンプに固定し、メンテナーが作成・確認した 900 以上の成人向け文脈、安全／同意、撮影時のプライバシー、現場指示、日常表現に加え、保守的な台湾表現の補正とバージョン管理された exact-match 翻訳メモリを使用します。「止めて」と「止めないで」のような意味を反転させる恐れがある曖昧一致は使用しません。
- UAV Browser は動画ダウンロードと字幕処理を別々のキューで管理するため、バックグラウンド字幕処理は 1–32 個の動画ダウンロード枠を占有しません。
- 所要時間は CPU、動画の長さ、実際の発話量、選択した翻訳サービスによって異なります。3 言語モードは 1 回のローカル音声認識を共有し、ローカルモードでは中間翻訳結果も再利用して重複推論を避けます。

## 対応範囲

| サイト | UAV Browser の閲覧／検索／ダウンロード | UAV Watcher のカテゴリ監視 | Docker／CLI の URL ダウンロード |
|---|:---:|:---:|:---:|
| JableTV | ✓ | ✓ | ✓ |
| MissAV | ✓ | ✓ | ✓ |
| SupJav | ✓ | ✓ | ✓ |
| Hanime1 | ✓ | ✓ | ✓ |
| Huangguo | ✓ | ✓ | ✓ |

サイトや CDN は予告なく変更される場合があります。動作しなくなった場合はまず最新版へ更新し、再現情報を添えて Issue を作成してください。

Hanime1 は公式 `watch?v=` URL、サイト内検索、ページ送りに加え、並べ替え、ジャンル、公開日、再生時間、全 240 タグを組み合わせた絞り込みに対応します。裏番／ショートアニメのコンパクト表示も解析できます。ダウンロード時に最新の署名付き MP4 URL を解決し、画質設定に従ってソースを選択します。最大 4 分割接続、レジューム、単一接続フォールバックも利用できます。

## ソースコードから実行

現在のコードには **Python 3.12+** と Tk が必要です。これは固定された NumPy バージョンの最低要件と一致します。

```bash
git clone https://github.com/Alos21750/UAV-Downloader.git
cd UAV-Downloader
python -m pip install -e .

# フル GUI
uav-browser

# カテゴリ自動監視ツール
uav-watcher

# 1 件の URL を GUI なしで、保存先と動画ごとの 3 ワーカーを指定して実行
uav-browser --nogui --url "https://jable.tv/videos/example/" --output "/path/to/downloads" --max-workers-per-video 3
```

`-o` は `--output` の短縮形です。省略すると `./download` に保存されます。`--max-workers-per-video` は 1–16 を受け付け、Proxy の負荷を下げる場合は小さくできます。

Linux に Tk がない場合は、システムのパッケージマネージャーで `python3-tk` をインストールしてください。macOS／Linux はソースコードから実行し、インストール不要の EXE は Windows Release のみで提供されます。

## Docker / NAS

公開イメージは `ghcr.io/alos21750/uav-downloader:latest` です。GitHub Actions が amd64 と arm64 の両方をビルドします。

```bash
# 1 件の URL をダウンロードし、ホストのフォルダーを /downloads にマウント
docker run --rm -v "/path/to/downloads:/downloads" \
  ghcr.io/alos21750/uav-downloader:latest "https://jable.tv/videos/example/"

# docker compose：URL を直接渡す
docker compose run --rm uav "https://jable.tv/videos/example/"

# または ./downloads/urls.txt に 1 行 1 URL で記載
docker compose run --rm uav
```

利用可能な環境変数：

| 変数 | 用途 |
|---|---|
| `RESOLUTION` | `highest`、`1080`、`720`、`480`、`360`、`lowest` |
| `MAX_WORKERS_PER_VIDEO` | 動画ごとのセグメントワーカー上限（1–16）。小さくすると Proxy の負荷を軽減できます |
| `URL` / `URLS` | 1 件以上の URL を渡す |
| `URLS_FILE` | URL リスト。既定は `/downloads/urls.txt` |
| `DOWNLOAD_DIR` | コンテナ内の保存先。既定は `/downloads` |

Docker は GUI なしで処理完了後に終了するダウンロードジョブです。UAV Browser または UAV Watcher の GUI は含まれません。

## トラブルシューティング

[GitHub Issue](https://github.com/Alos21750/UAV-Downloader/issues/new) を作成するときは、次の情報を含めてください：

- App のバージョン、使用したツール、OS。
- サイトと再現可能な URL、期待した結果と実際の結果。
- クラッシュした場合は、実行ファイルの隣にある `crash_log.txt` または `crash_native.log`。
- Cookie、Proxy の認証情報、Token、その他の秘密情報はアップロードしないでください。

Proxy が必要な場合は、UAV Browser の「設定」または UAV Watcher 上部で、独自 Proxy、Windows システム Proxy、または無効を選択できます。2 つの GUI はこの設定を共有し、本アプリだけに適用します。Windows モードは現在、有効な手動 ProxyServer に対応しています。PAC 設定 URL は表示しますが実行せず、WPAD 自動検出にはまだ対応していません。

## Stars とプロジェクト活動

<p align="center">
  <img src="./docs/assets/star-history.svg" width="100%" alt="UAV Downloader の検証済み GitHub Star 履歴" />
</p>

グラフは本リポジトリの GitHub Actions によって生成されます。読み取り専用の repository token を使用し、現在の各 stargazer の `starredAt` 時刻だけを取得します。ユーザー名は要求も出力もしません。データまたはグラフ形式が変化した場合だけファイルを更新します。そのため、この曲線は「現在もリポジトリに Star を付けているアカウント」の追加日を示し、Star を解除したアカウントは含まれません。

<details>
<summary>以前の api.star-history.com 画像を使用しない理由</summary>

GitHub は 2026 年 7 月に stargazer リストへのアクセスを制限し、従来の匿名 Star History 画像エンドポイントが動作しなくなりました。本プロジェクトでは、README に Token を置くことなく壊れた画像を避けるため、独自の GitHub Actions 権限で静的 SVG を生成しています。参考：[GitHub の告知](https://github.blog/changelog/2026-06-30-upcoming-access-restrictions-to-public-api-endpoints-and-ui-views/) · [Star History の説明](https://www.star-history.com/blog/github-stargazer-api-restriction/)

</details>

## ライセンスと適切な利用

コードは [Apache License 2.0](./LICENSE) で提供されます。本ツールは合法的な個人利用または研究目的に限って使用してください。所在地の法律、サイトの規約、コンテンツの権利を守り、アクセス権限のあるコンテンツだけをダウンロードしてください。

バージョン変更と解決済みの問題は [Releases](https://github.com/Alos21750/UAV-Downloader/releases) を参照してください。

<p align="center"><a href="https://github.com/Alos21750">ALOS</a> が開発・保守しています。</p>
