#!/usr/bin/env python
# coding: utf-8

import platform
import errno
import stat
import html
import os
import re
import threading
import requests
from uav_downloader.core.ssl import SharedSSLAdapter, get_shared_ssl_context
try:
    from curl_cffi import requests as _cffi_requests
    _use_cffi = True
except Exception:
    _use_cffi = False
import urllib.request
import m3u8
from uav_downloader.core import config, hls_cache
from uav_downloader.core.storage import StorageWriteError, storage_open
from Crypto.Cipher import AES
from uav_downloader.core.config import headers
import concurrent.futures
import copy
import time
import subprocess
import shutil
import tempfile
import ctypes
import sys
from urllib.parse import urlsplit, urlunsplit, urljoin
from uav_downloader.core.video_identity import (
    normalize_source_subtitle_evidence,
    trusted_chinese_subtitle_evidence,
)


class MirrorsBlockedError(Exception):
    pass


class DownloadIncompleteError(Exception):
    """A resumable segment download stopped with a few chunks outstanding."""

    def __init__(self, remaining_segments, *, detail=''):
        try:
            remaining = max(1, int(remaining_segments))
        except (TypeError, ValueError):
            remaining = 1
        self.remaining_segments = remaining
        super().__init__(
            f"download incomplete ({remaining} segment(s) still unavailable; "
            "Retry resumes existing segments)" + (f"; last attempt: {detail}" if detail else ""))


request_headers = {'browser': 'firefox', 'platform': platform.system().lower()}
default_max_workers = config.DEFAULT_MAX_WORKERS_PER_VIDEO

_WINDOWS_FILENAME_TRANSLATION = str.maketrans({
    '<': '＜', '>': '＞', ':': '：', '"': '＂',
    '/': '／', '\\': '＼', '|': '｜', '?': '？', '*': '＊',
})
_WINDOWS_RESERVED_NAMES = {
    'CON', 'PRN', 'AUX', 'NUL',
    *(f'COM{i}' for i in range(1, 10)),
    *(f'LPT{i}' for i in range(1, 10)),
}


def _sanitize_filename(value):
    """Keep the source title readable while making it portable to Windows."""
    name = html.unescape(str(value or ''))
    name = re.sub(r'[\x00-\x1f\x7f]', ' ', name)
    name = name.translate(_WINDOWS_FILENAME_TRANSLATION).strip()

    trailing_dots = len(name) - len(name.rstrip('.'))
    if trailing_dots:
        name = name[:-trailing_dots] + '．' * trailing_dots

    stem = name.split('.', 1)[0].upper()
    if stem in _WINDOWS_RESERVED_NAMES:
        name = '_' + name
    return name


def _apply_filename_mode(value, mode):
    """Apply the opt-in title policy after portable-character sanitizing.

    ``code-only`` deliberately follows the reporter's cross-studio rule: keep
    everything before the first Unicode whitespace instead of guessing every
    possible JAV-code shape with a regex.  A title with no whitespace remains
    unchanged.
    """
    name = str(value or '').strip()
    if config.normalize_filename_mode(mode) != 'code-only' or not name:
        return name
    return name.split(maxsplit=1)[0]


def _apply_filename_template(value, dirname, url, template):
    """Render the allowlisted filename template without permitting paths."""
    normalized = config.normalize_filename_template(template)
    title = _sanitize_filename(value)
    first = title.split(maxsplit=1)[0] if title else ''
    code = first if re.search(r'\d', first) else str(dirname or first)
    host = (urlsplit(str(url or '')).hostname or '').lower()
    is_huangguo = host in {'huangguoai.com', 'www.huangguoai.com'}
    if is_huangguo:
        code = str(dirname or first)
    site = (
        'Huangguo' if is_huangguo else
        'MissAV' if 'missav' in host else
        'JableTV' if host in {'jable.tv', 'www.jable.tv', 'fs1.app'} else
        'SupJav' if 'supjav' in host else
        'Hanime1' if 'hanime1' in host else host
    )
    rendered = normalized.format(title=title, code=code, site=site)
    return _sanitize_filename(re.sub(r'\s+', ' ', rendered).strip())


def _utf16_units(value):
    return len(value.encode('utf-16-le')) // 2


def _portable_filename_fits(dest_folder, target_name):
    part_name = target_name + '.mp4.part'
    full_path = os.path.join(dest_folder, part_name)
    return (_utf16_units(full_path) <= 255 and
            len(part_name.encode('utf-8')) <= 255)


def _truncate_target_name(name, dest_folder, dirname):
    """Cap both Windows path units and POSIX component bytes, keeping a UID."""
    if _portable_filename_fits(dest_folder, name):
        return name

    uid = re.sub(r'[^\w]', '', dirname)[-8:] or 'video'
    suffix = '_' + uid
    if not _portable_filename_fits(dest_folder, suffix):
        raise OSError('Destination path is too long for a portable filename')

    best = suffix
    low, high = 0, len(name)
    while low <= high:
        middle = (low + high) // 2
        prefix = name[:middle].rstrip()
        candidate = prefix + suffix if prefix else suffix
        if _portable_filename_fits(dest_folder, candidate):
            best = candidate
            low = middle + 1
        else:
            high = middle - 1
    return best

_session_lock = threading.Lock()
_session = None
get_shared_ssl_context()

_active_host = {}                 # sticky per-process working host per site_key
_active_host_lock = threading.Lock()

def _swap_host(url, host):
    p = urlsplit(url)
    return urlunsplit((p.scheme or 'https', host, p.path, p.query, p.fragment))

def _is_cf_interstitial(resp):
    # Fast reject for Cloudflare block pages. NOTE: 'challenge-platform' also appears on
    # SUCCESSFUL missav pages -- never use it as a marker. Content success is decided by validate().
    # Status alone is not evidence: a proxy can refuse CONNECT, and an origin
    # behind Cloudflare can return an ordinary 403, 429, or 503 response.
    if 'challenge' in resp.headers.get('cf-mitigated', '').lower():
        return True
    head = resp.content[:3000].lower()
    return (b'just a moment' in head) or (b'cf-browser-verification' in head) or (b'cf_chl_' in head)

def fetch_with_mirrors(scraper, url, site_key, validate, timeout=15, headers_factory=None):
    """GET url, rotating host across config.MIRRORS[site_key].
    Order: original host (if allowlisted) -> sticky active host -> remaining mirrors (dedup, order-preserving).
    Per host: 1 retry on transport error; skip CF interstitials; reject redirects that land off the allowlist.
    HTTP 429 on a site listed in config.RATE_LIMIT_WAITS is waited out and retried on the same host.
    validate(resp)->bool gates each trial (including the override/plain fallback),
    not just the final response for a host. headers_factory(host)->dict gives per-host headers (e.g. Referer).
    Returns (resp, host, reason): 'ok' (validated) | 'empty' (a real non-interstitial page was seen but none validated)
    | 'blocked' (challenge evidence, without a different failure explaining it).
    Transport, HTTP, and off-allowlist redirect failures raise a sanitized
    RuntimeError instead of masquerading as Cloudflare or empty results."""
    mirrors = config.MIRRORS.get(site_key) or [urlsplit(url).netloc]
    orig = urlsplit(url).netloc
    with _active_host_lock:
        active = _active_host.get(site_key)
    order = []
    for h in [orig, active] + list(mirrors):
        if h and h in mirrors and h not in order:
            order.append(h)
    if not order:
        order = list(mirrors)
    saw_real = False
    saw_challenge = False
    saw_transport_failure = False
    saw_untrusted_redirect = False
    http_failures = set()
    for host in order:
        target = _swap_host(url, host)
        base_hdrs = dict(headers_factory(host) or {}) if headers_factory else {}
        ov = config.get_cf_override(host)
        trials = []
        if ov:
            h2 = dict(base_hdrs)
            if ov.get('ua'):
                h2['User-Agent'] = ov['ua']
            ck = {'cf_clearance': ov['cookie']} if ov.get('cookie') else None
            trials.append((h2, ck))
        trials.append((base_hdrs, None))
        rate_limit_waits = list(config.RATE_LIMIT_WAITS.get(site_key, ()))
        for hdrs, cookies in trials:
            r = None
            transport_failures = 0
            while transport_failures < 2:             # 1 retry on transport error
                try:
                    r = scraper.get(
                        target, timeout=timeout, headers=hdrs or {}, cookies=cookies,
                        **config.proxy_request_kwargs())
                except Exception:
                    r = None
                    transport_failures += 1
                    continue
                if r.status_code == 429 and rate_limit_waits:
                    time.sleep(rate_limit_waits.pop(0))   # rate limited: wait, then same host again
                    continue
                break
            if r is None:
                saw_transport_failure = True
                continue
            if _is_cf_interstitial(r):
                saw_challenge = True
                continue
            try:
                final_host = urlsplit(str(r.url)).netloc
            except Exception:
                final_host = host
            if final_host and final_host not in mirrors:  # redirected off the allowlist -> distrust
                saw_untrusted_redirect = True
                continue
            if r.status_code >= 400:
                http_failures.add(r.status_code)
                continue
            saw_real = True
            try:
                ok = validate(r)
            except Exception:
                ok = False
            if ok:
                with _active_host_lock:
                    _active_host[site_key] = host
                return r, host, 'ok'
    if saw_transport_failure or http_failures or saw_untrusted_redirect:
        # Do not interpolate exception text, proxy endpoints, request URLs,
        # response bodies, cookies, or headers: they can contain credentials.
        site_label = {'supjav': 'SupJav', 'missav': 'MissAV', 'jable': 'JableTV'}.get(
            site_key, 'Site')
        details = []
        if saw_transport_failure:
            details.append('Network/proxy connection failed; check the app proxy mode and endpoint')
        if http_failures:
            details.append('HTTP ' + '/'.join(str(code) for code in sorted(http_failures)))
        if saw_untrusted_redirect:
            details.append('untrusted redirect rejected')
        if saw_challenge:
            details.append('some attempts also encountered a site challenge')
        raise RuntimeError(f'{site_label}: ' + '; '.join(details))
    return None, None, ('empty' if saw_real or not saw_challenge else 'blocked')

# ── Global speed limiter (token bucket) ──────────────────────────
class _SpeedLimiter:
    """Thread-safe token-bucket rate limiter shared across all downloads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._changed = threading.Condition(self._lock)
        self._limit_bps = 0  # 0 = unlimited
        self._tokens = 0.0
        self._last = time.monotonic()

    @property
    def limit_bps(self) -> int:
        """Current global cap in bytes/s, or 0 when unlimited."""
        with self._lock:
            return self._limit_bps

    def set_limit(self, mbps: float) -> None:
        limit = int(config.normalize_speed_limit_mbps(mbps) * 1024 * 1024)
        with self._changed:
            if limit == self._limit_bps:
                return
            self._limit_bps = limit
            self._tokens = 0.0
            self._last = time.monotonic()
            self._changed.notify_all()

    def acquire(self, nbytes: int, cancel_check=None) -> bool:
        """Share one process-wide budget; wake on cap changes or cancellation."""
        while nbytes > 0:
            if cancel_check is not None and cancel_check():
                return False
            with self._changed:
                if self._limit_bps <= 0:
                    return True
                now = time.monotonic()
                self._tokens += (now - self._last) * self._limit_bps
                self._last = now
                self._tokens = min(self._tokens, max(1, self._limit_bps * 0.1))
                take = min(nbytes, int(self._tokens))
                if take > 0:
                    self._tokens -= take
                    nbytes -= take
                if nbytes > 0:
                    self._changed.wait(timeout=min(0.05, max(0.001, nbytes / self._limit_bps)))
        return True

speed_limiter = _SpeedLimiter()


def _is_valid_ts_segment(data):
    return bool(data and len(data) >= 188 and data[:1] == b'\x47')


def _reusable_ts(path):
    """Reject obviously incomplete cached parts, without re-reading whole videos."""
    try:
        info = os.stat(path, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode):
            raise OSError(errno.EINVAL, 'Cached segment is not a regular file')
        if info.st_size < 188:
            return False
        with open(path, 'rb', buffering=0) as part:
            return _is_valid_ts_segment(part.read(188))
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise StorageWriteError(path, exc, operation='inspect cached segment') from exc

_FFMPEG_PATH = None
_FFMPEG_RESOLVED = False

def _no_window_kwargs():
    if os.name == 'nt':
        return {'creationflags': 0x08000000}  # CREATE_NO_WINDOW
    return {}

def _ffmpeg_works(path):
    try:
        r = subprocess.run([path, '-version'], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10, **_no_window_kwargs())
        return r.returncode == 0
    except Exception:
        return False

def _companion_ffmpeg():
    """Look for ffmpeg shipped next to the app (frozen exe folder / _MEIPASS / script dir)."""
    dirs = []
    if getattr(sys, 'frozen', False):
        dirs.append(os.path.dirname(sys.executable))
        mp = getattr(sys, '_MEIPASS', None)
        if mp:
            dirs.append(mp)
    else:
        dirs.append(os.path.dirname(os.path.abspath(__file__)))
        dirs.append(os.getcwd())
    names = ('ffmpeg.exe', 'ffmpeg') if os.name == 'nt' else ('ffmpeg',)
    for d in dirs:
        for nm in names:
            p = os.path.join(d, nm)
            if os.path.isfile(p):
                return p
    return None

def locate_ffmpeg():
    global _FFMPEG_PATH, _FFMPEG_RESOLVED
    if _FFMPEG_RESOLVED:
        return _FFMPEG_PATH
    def candidates():
        c = _companion_ffmpeg()
        if c:
            yield c
        w = shutil.which('ffmpeg')
        if w:
            yield w
        try:
            import imageio_ffmpeg
            yield imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return
    chosen = None
    for c in candidates():
        if c and _ffmpeg_works(c):
            chosen = c
            break
    _FFMPEG_PATH = chosen
    _FFMPEG_RESOLVED = True
    return chosen

def _ffmpeg_safe_dir(path):
    """Return an ffmpeg-friendly (ASCII if possible) form of an EXISTING dir path."""
    if os.name != 'nt' or path.isascii():
        return path
    try:
        GetShort = ctypes.windll.kernel32.GetShortPathNameW
        buf = ctypes.create_unicode_buffer(600)
        n = GetShort(path, buf, 600)
        if n and n < 600 and buf.value:
            return buf.value
    except Exception:
        pass
    return path

# ── Resolution preference ──────────────────────────────────────────
_VALID_RESOLUTION_PREFS = {'highest', 'lowest', '1080', '720', '480', '360'}
_resolution_pref = 'highest'


def set_resolution_pref(value) -> None:
    global _resolution_pref
    pref = str(value or '').strip().lower()
    if pref in _VALID_RESOLUTION_PREFS:
        _resolution_pref = pref


def get_resolution_pref() -> str:
    return _resolution_pref


def set_prefer_lowest_res(value: bool) -> None:
    set_resolution_pref('lowest' if value else 'highest')


def get_prefer_lowest_res() -> bool:
    return _resolution_pref == 'lowest'


def _variant_height_bw(playlist):
    stream_info = getattr(playlist, 'stream_info', None)
    height = None
    resolution = getattr(stream_info, 'resolution', None) if stream_info else None
    if isinstance(resolution, (tuple, list)) and len(resolution) == 2:
        try:
            height = int(resolution[1])
        except (TypeError, ValueError):
            height = None
    try:
        bandwidth = int(getattr(stream_info, 'bandwidth', 0) or 0) if stream_info else 0
    except (TypeError, ValueError):
        bandwidth = 0
    return height, bandwidth


def select_variant(playlists, pref):
    items = [(playlist, *_variant_height_bw(playlist)) for playlist in (playlists or [])]
    if not items:
        return None

    pref = str(pref or '').strip().lower()
    if pref not in _VALID_RESOLUTION_PREFS:
        pref = 'highest'

    known = [item for item in items if item[1] is not None]
    if pref == 'lowest':
        if known:
            return min(known, key=lambda item: (item[1], item[2]))[0]
        return min(items, key=lambda item: item[2])[0]

    if pref in {'1080', '720', '480', '360'}:
        if not known:
            return max(items, key=lambda item: item[2])[0]
        target = int(pref)
        at_or_below = [item for item in known if item[1] <= target]
        if at_or_below:
            return max(at_or_below, key=lambda item: (item[1], item[2]))[0]
        return min(known, key=lambda item: (item[1], -item[2]))[0]

    if known:
        return max(known, key=lambda item: (item[1], item[2]))[0]
    return max(items, key=lambda item: item[2])[0]


def _get_session():
    global _session
    if _session is None:
        with _session_lock:
            if _session is None:
                _session = requests.Session()
                http_adapter = requests.adapters.HTTPAdapter(
                    pool_connections=32,
                    pool_maxsize=64,
                    max_retries=2,
                )
                https_adapter = SharedSSLAdapter(
                    pool_connections=32,
                    pool_maxsize=64,
                    max_retries=2,
                )
                _session.mount('http://', http_adapter)
                _session.mount('https://', https_adapter)
    return _session


_cffi_tls = threading.local()
_CDN_BLOCKED_MSG = "影片 CDN（surrit.com）被 Cloudflare 阻擋，請改用 VPN/WARP 或不同網路後重試"


def _get_cffi_session():
    session = getattr(_cffi_tls, 'session', None)
    if session is None:
        session = _cffi_requests.Session(impersonate='chrome')
        _cffi_tls.session = session
    return session


def _get_cffi_limited_session(timeout):
    from curl_cffi import CurlOpt
    session = getattr(_cffi_tls, 'limited_session', None)
    if session is None:
        session = _cffi_requests.Session(
            impersonate='chrome', cookies=_get_cffi_session().cookies.jar)
        _cffi_tls.limited_session = session
    # Intentional callback waits must not consume a total transfer deadline.
    # Keep connection and stalled-network protection, isolated from ordinary GETs.
    session.curl_options.update({
        CurlOpt.TIMEOUT_MS: 0,
        CurlOpt.CONNECTTIMEOUT_MS: int(timeout * 1000),
        CurlOpt.LOW_SPEED_LIMIT: 1,
        CurlOpt.LOW_SPEED_TIME: max(1, int(timeout)),
    })
    return session


class _MediaDownloadCancelled(Exception):
    pass


def _http_get_limited(url, headers, timeout, cancel_check):
    if cancel_check is not None and cancel_check():
        raise _MediaDownloadCancelled()
    if _use_cffi:
        from curl_cffi.curl import CURL_WRITEFUNC_ERROR
        payload = bytearray()
        callback_error = None

        def receive(chunk):
            nonlocal callback_error
            try:
                if speed_limiter.acquire(len(chunk), cancel_check=cancel_check) is False:
                    raise _MediaDownloadCancelled()
                payload.extend(chunk)
                return len(chunk)
            except Exception as exc:
                # CFFI callbacks must return libcurl's explicit abort sentinel;
                # zero/short returns are normalized to success by curl_cffi.
                callback_error = exc
                return CURL_WRITEFUNC_ERROR

        try:
            response = _get_cffi_limited_session(timeout).get(
                url, headers={k: v for k, v in dict(headers or {}).items()
                              if str(k).lower() != 'user-agent'},
                timeout=timeout, content_callback=receive,
                **config.proxy_request_kwargs())
        except Exception:
            if callback_error is not None:
                raise callback_error
            if cancel_check is not None and cancel_check():
                raise _MediaDownloadCancelled()
            # A transport failure may use the established shared-SSL fallback,
            # but partial curl bytes must never be mixed into its response.
            payload.clear()
        else:
            if callback_error is not None:
                response.close()
                raise callback_error
            if cancel_check is not None and cancel_check():
                response.close()
                raise _MediaDownloadCancelled()
            response.content = bytes(payload)
            response._uav_bandwidth_accounted = True
            return response
    return _get_session().get(
        url, headers=dict(headers or {}), timeout=timeout, stream=True,
        **config.proxy_request_kwargs())


def _is_cf_block_resp(resp):
    try:
        if getattr(resp, 'status_code', None) not in (403, 429, 503):
            return False
        resp_headers = getattr(resp, 'headers', {}) or {}
        server = resp_headers.get('Server', resp_headers.get('server', '')) if hasattr(resp_headers, 'get') else ''
        has_cf_ray = any(str(k).lower() == 'cf-ray' for k in resp_headers.keys())
        content = getattr(resp, 'content', b'') or b''
        head = content[:3000]
        if isinstance(head, str):
            head = head.encode('utf-8', errors='ignore')
        head = head.lower()
        return (
            'cloudflare' in str(server).lower()
            or has_cf_ray
            or any(marker in head for marker in (
                b'attention required',
                b'just a moment',
                b'cf_chl_',
                b'cf-error',
            ))
        )
    except Exception:
        return False


def _http_get(url, headers=None, timeout=20, stream=False, cancel_check=None):
    if stream:
        # A synchronous write callback applies backpressure inside curl itself;
        # stream=True would instead fill curl_cffi's unbounded receive queue.
        return _http_get_limited(url, headers, timeout, cancel_check)
    if _use_cffi:
        try:
            cffi_headers = {
                k: v for k, v in dict(headers or {}).items()
                if str(k).lower() != 'user-agent'
            }
            return _get_cffi_session().get(
                url, headers=cffi_headers, timeout=timeout,
                **config.proxy_request_kwargs())
        except Exception:
            pass
    return _get_session().get(
        url, headers=dict(headers or {}), timeout=timeout,
        **config.proxy_request_kwargs())


class M3U8Crawler:
    """A base class for all m3u8 crawl website tools."""
    skip_pattern = False
    segment_worker_cap = None
    respect_segment_denials = False
    segment_retry_rounds = 6
    segment_retry_base_delay = 1.5
    segment_retry_max_delay = 6.0
    max_playlist_refreshes = 2
    max_merge_repairs = 1

    @classmethod
    def validate_url(cls, url):
        if not url or url == '': return None
        result = re.match(cls.website_dirname_pattern, url, flags=re.I)
        if result: return result.group(1)
        return None

    def __init__(
            self, url, savepath="", silence=False, max_workers=None,
            resolution=None, filename_template=None):
        self.silence = silence
        self._tsList = []
        self._key_content = None   # raw bytes of AES key
        self._key_method = None    # e.g. 'AES-128'
        self._key_iv = None        # hex IV string (may be None)
        self._downloadList = []
        self._t_executor = None
        self._t_future = None
        self._t2_executor = None
        self._cancel_job = None
        self._cleanup_requested = False
        self._ffmpeg_proc = None
        self._extra_headers = {}   # subclass may set (e.g. Referer)
        self._dirName = None
        self._dest_folder = None
        self._temp_folder = None
        self._targetName = None
        self._imageUrl = None
        self._m3u8url = None
        if max_workers is None:
            max_workers = config.get_max_workers_per_video()
        normalized_workers = config.normalize_max_workers_per_video(max_workers)
        worker_cap = getattr(self, 'segment_worker_cap', None)
        if worker_cap is not None:
            try:
                normalized_workers = min(
                    normalized_workers, max(1, int(worker_cap)))
            except (TypeError, ValueError):
                pass
        self._max_workers = normalized_workers
        self._segment_retry_rounds = max(
            1, int(getattr(self, 'segment_retry_rounds', 6)))
        self._segment_retry_base_delay = max(
            0.0, float(getattr(self, 'segment_retry_base_delay', 1.5)))
        self._segment_retry_max_delay = max(
            self._segment_retry_base_delay,
            float(getattr(self, 'segment_retry_max_delay', 6.0)))
        self._filename_mode = config.get_filename_mode()
        self._filename_template = config.normalize_filename_template(
            filename_template if filename_template is not None
            else config.get_filename_template())
        requested_resolution = str(
            resolution or get_resolution_pref()).strip().lower()
        self._resolution_pref = (
            requested_resolution
            if requested_resolution in _VALID_RESOLUTION_PREFS
            else 'highest')
        self._progress_callback = None   # (downloaded, total, speed_bps) -> None
        self._speed_lock = threading.Lock()
        self._bytes_downloaded = 0
        self._speed_start = 0.0
        self._last_error = None
        self._source_subtitle_evidence = ()
        try:
            self._dirName = self.validate_url(url)
            if not self._dirName: return
            self._url = url
            if (savepath is None) or (savepath == ''):
                self._dest_folder = os.path.join(os.getcwd(), self._dirName)
            else:
                self._dest_folder = os.path.abspath(savepath)
            self._temp_folder = os.path.join(self._dest_folder, self._dirName)

            self.get_url_infos()
            self.add_source_video_metadata({'url': self._url})
            if self.is_url_vaildate():
                if self._targetName:
                    self._targetName = _sanitize_filename(self._targetName)
                    if self._filename_template == config.DEFAULT_FILENAME_TEMPLATE:
                        self._targetName = _apply_filename_mode(
                            self._targetName, self._filename_mode)
                    else:
                        self._targetName = _apply_filename_template(
                            self._targetName, self._dirName, self._url,
                            self._filename_template)
                    if len(self._dirName) > 80:
                        self._dirName = self._dirName[:80]
                        self._temp_folder = os.path.join(self._dest_folder, self._dirName)
                    if not self._targetName.strip():
                        self._targetName = (_sanitize_filename(self._dirName)
                                            or 'video')
                    self._targetName = _truncate_target_name(
                        self._targetName, self._dest_folder, self._dirName)
                if not self.silence:
                    if self._targetName: print("檔案名稱: " + self._targetName, flush=True)
                    if self._dest_folder: print("儲存位置: " + self._dest_folder, flush=True)
                    if self._imageUrl: print("縮圖: " + self._imageUrl, flush=True)

        except Exception as exc:
            self._last_error = exc
            self._targetName = self._imageUrl = self._m3u8url = None
            print(f"下載網址 {url} 錯誤!! ({exc})", flush=True)

    def get_url_infos(self): raise Exception("Must implement get_url_infos()")
    def target_name(self): return self._targetName
    def dest_folder(self): return self._dest_folder
    def is_url_vaildate(self): return True if self._m3u8url else False

    def add_source_subtitle_evidence(self, evidence):
        evidence = trusted_chinese_subtitle_evidence({
            'url': self._url,
            '_source_subtitle_evidence': evidence,
        })
        combined = set(normalize_source_subtitle_evidence(
            self._source_subtitle_evidence))
        combined.update(evidence)
        self._source_subtitle_evidence = (
            normalize_source_subtitle_evidence(combined))

    def add_source_video_metadata(self, video):
        """Attach reviewed source-version evidence supplied by a browser scan."""
        self.add_source_subtitle_evidence(
            trusted_chinese_subtitle_evidence(video))

    def source_subtitle_evidence(self):
        return tuple(self._source_subtitle_evidence)

    def _transform_segment(self, data):
        """Hook: transform raw segment bytes before AES/write. Default identity; sites may override."""
        return data

    def _create_temp_folder(self):
        if not os.path.exists(self._temp_folder):
            try:
                os.makedirs(self._temp_folder, exist_ok=True)
            except OSError as exc:
                raise StorageWriteError(self._temp_folder, exc) from exc

    def _create_dest_folder(self):
        if not os.path.exists(self._dest_folder):
            try:
                os.makedirs(self._dest_folder, exist_ok=True)
            except OSError as exc:
                raise StorageWriteError(self._dest_folder, exc) from exc

    def _get_video_savename(self):
        return os.path.join(self._dest_folder, self._targetName + ".mp4")

    def _get_image_savename(self):
        if self._imageUrl is None: return None
        return os.path.join(self._dest_folder, self._targetName + ".jpg")

    def get_url_full(self): return self._url

    def is_target_video_exist(self):
        return os.path.exists(self._get_video_savename())

    def is_target_image_exist(self):
        if self._imageUrl is None: return True
        return os.path.exists(self._get_image_savename())

    def _m3u8_headers(self):
        """Merged headers for m3u8 and segment requests."""
        return {**headers, **self._extra_headers}

    def _media_get(self, url, timeout=20, stream=False):
        """Transport hook for sites needing per-resource/redirect header scope."""
        options = {'stream': True, 'cancel_check': lambda: bool(self._cancel_job)} if stream else {}
        return _http_get(url, self._m3u8_headers(), timeout=timeout, **options)

    def _load_m3u8(self, url):
        resp = self._media_get(url, timeout=20)
        status = getattr(resp, 'status_code', 0)
        if status != 200:
            if _is_cf_block_resp(resp):
                raise MirrorsBlockedError(_CDN_BLOCKED_MSG)
            raise Exception(f"m3u8 取得失敗 (HTTP {status}): {url}")
        text = resp.text or ''
        if '#EXTM3U' not in text:
            content = getattr(resp, 'content', b'') or b''
            head = content[:3000]
            if isinstance(head, str):
                head = head.encode('utf-8', errors='ignore')
            if _is_cf_block_resp(resp) or b'cloudflare' in head.lower():
                raise MirrorsBlockedError(_CDN_BLOCKED_MSG)
            raise Exception(f"m3u8 內容無效（可能被阻擋或改版）: {url}")
        final_url = str(getattr(resp, 'url', None) or url)
        playlist = m3u8.loads(text, uri=final_url)
        # m3u8.base_uri retains only the directory. Query-only child URIs
        # need the final playlist filename as their RFC 3986 resolution base.
        playlist._uav_response_url = final_url
        return playlist

    @staticmethod
    def _playlist_base(playlist, fallback):
        return (getattr(playlist, '_uav_response_url', None)
                or getattr(playlist, 'base_uri', None) or fallback)

    def _getm3u8PlayList(self, uri, base_url=None):
        playListUrl = urljoin(base_url or self._m3u8url, uri)
        m3u8obj = self._load_m3u8(playListUrl)
        variantBase = self._playlist_base(m3u8obj, playListUrl)
        return m3u8obj, variantBase

    def _create_m3u8(self):
        m3u8obj = self._load_m3u8(self._m3u8url)
        downloadurl = self._playlist_base(m3u8obj, self._m3u8url)
        best = None
        if len(m3u8obj.playlists) > 0:
            # Pick variant based on resolution preference
            best = select_variant(m3u8obj.playlists, self._resolution_pref)
            if best:
                m3u8obj, downloadurl = self._getm3u8PlayList(best.uri, downloadurl)

        # Per HLS: a key with no explicit IV uses an implicit IV = the segment's MEDIA
        # SEQUENCE number, which begins at #EXT-X-MEDIA-SEQUENCE (may be non-zero), not 0.
        self._media_sequence = getattr(m3u8obj, 'media_sequence', 0) or 0
        # Build segment URL list
        self._tsList = []
        # EXT-X-KEY applies from its declaration to the next declaration,
        # not to every segment in the playlist. Never share a CBC cipher
        # between worker threads or carry keys across playlist loads.
        key_cache = {}
        self._segment_crypto = []
        for seg in m3u8obj.segments:
            key = seg.key
            material, iv = None, None
            if key is not None and key.method != 'NONE':
                if (key.method != 'AES-128' or not key.uri or
                        getattr(key, 'keyformat', None) not in (None, 'identity')):
                    raise ValueError("Unsupported HLS encryption (expected identity AES-128)")
                uri = urljoin(downloadurl, key.uri)
                iv = key.iv
                if iv is not None and not re.fullmatch(r'0[xX][0-9a-fA-F]{1,32}', iv):
                    raise ValueError("Invalid HLS AES-128 IV")
                if uri not in key_cache:
                    resp = self._media_get(uri, timeout=15)
                    try:
                        if _is_cf_block_resp(resp):
                            raise MirrorsBlockedError(_CDN_BLOCKED_MSG)
                        if resp.status_code != 200 or len(resp.content) != 16:
                            raise ValueError("AES 金鑰取得失敗 (expected a 16-byte AES-128 key)")
                        key_cache[uri] = resp.content
                    finally:
                        close = getattr(resp, 'close', None)
                        if callable(close):
                            close()
                material = key_cache[uri]
            self._segment_crypto.append((material, iv))
            self._tsList.append(urljoin(downloadurl, seg.uri))
        if not self._tsList:
            raise Exception("m3u8 無有效片段（可能被阻擋或改版）")
        self._key_content, self._key_iv = self._segment_crypto[0]
        self._key_method = 'AES-128' if self._key_content else None
        self._playlist_fingerprint = hls_cache.fingerprint(self, m3u8obj, downloadurl, best)

    def _snapshot_playlist_state(self):
        return {
            '_m3u8url': getattr(self, '_m3u8url', None),
            '_targetName': getattr(self, '_targetName', None),
            '_imageUrl': getattr(self, '_imageUrl', None),
            '_extra_headers': dict(getattr(self, '_extra_headers', None) or {}),
            '_tsList': list(getattr(self, '_tsList', None) or []),
            '_segment_crypto': list(getattr(self, '_segment_crypto', None) or []),
            '_key_content': getattr(self, '_key_content', None),
            '_key_iv': getattr(self, '_key_iv', None),
            '_key_method': getattr(self, '_key_method', None),
            '_media_sequence': getattr(self, '_media_sequence', 0),
            '_playlist_fingerprint': getattr(self, '_playlist_fingerprint', None),
        }

    def _restore_playlist_state(self, snapshot):
        for attr, value in snapshot.items():
            setattr(self, attr, value)

    def _refresh_source_info(self):
        has_custom = (
            type(self).get_url_infos is not M3U8Crawler.get_url_infos
            or 'get_url_infos' in getattr(self, '__dict__', {})
        )
        if getattr(self, '_url', None) and has_custom:
            self.get_url_infos()

    def _refresh_playlist_urls(self):
        """Re-fetch signed playlist/segment URLs when mid-download tokens expire.

        Accepts the refreshed playlist only when it preserves the exact timeline
        fingerprint and segment count so two timelines are never mixed.
        """
        if self._cancel_job or not getattr(self, '_tsList', None):
            return False
        snapshot = self._snapshot_playlist_state()
        try:
            self._refresh_source_info()
            self._targetName = snapshot['_targetName']
            self._imageUrl = snapshot['_imageUrl']
            if self._cancel_job or not getattr(self, '_m3u8url', None):
                self._restore_playlist_state(snapshot)
                return False
            self._create_m3u8()
            old_fp = snapshot['_playlist_fingerprint']
            new_fp = getattr(self, '_playlist_fingerprint', None)
            if (len(self._tsList) != len(snapshot['_tsList'])
                    or not old_fp or new_fp != old_fp):
                self._restore_playlist_state(snapshot)
                return False
            with self._speed_lock:
                self._pending_set = {
                    (idx, self._tsList[idx])
                    for idx, _ in self._pending_set
                }
            return True
        except StorageWriteError:
            raise
        except Exception:
            self._restore_playlist_state(snapshot)
            return False

    def _make_cipher(self, seq_num=0):
        """Create a fresh AES cipher for one segment (thread-safe)."""
        segment_crypto = getattr(self, '_segment_crypto', None)
        if segment_crypto is not None:
            material, iv = segment_crypto[seq_num]
        else:
            material, iv = self._key_content, getattr(self, '_key_iv', None)
        if not material:
            return None
        if iv:
            iv_hex = iv.replace("0x", "").replace("0X", "")
            iv_bytes = bytes.fromhex(iv_hex.zfill(32))
        else:
            # Default IV = this segment's media-sequence number (base + playlist index),
            # as a 16-byte big-endian value.
            iv_bytes = (seq_num + getattr(self, '_media_sequence', 0)).to_bytes(16, 'big')
        return AES.new(material, AES.MODE_CBC, iv_bytes)

    def _seg_savename(self, index):
        """Per-segment temp file named by playlist INDEX, not URL basename. Two segment
        URLs can share a basename (e.g. seg.ts?n=1 vs seg.ts?n=2, or same-named files in
        different path dirs); basename naming collided them into one file — the second was
        skipped as 'already done' and the first was read twice at merge, silently
        corrupting the output. Index naming is unique and keeps resume correct."""
        return os.path.join(self._temp_folder, f"{index:06d}.mp4")

    def _deleteMp4Chunks(self):
        for i in range(len(self._tsList)):
            saveName = self._seg_savename(i)
            if os.path.exists(saveName):
                try: os.remove(saveName)
                except OSError: pass

    def _cancellable_move(self, src, dst):
        """Move src->dst honoring cancel. Fast same-volume rename, else chunked copy."""
        try:
            os.replace(src, dst)   # same volume: instant + atomic
            return True
        except OSError as exc:
            import errno
            if exc.errno != errno.EXDEV:
                raise StorageWriteError(dst, exc) from exc
        try:
            with storage_open(src, 'rb') as fi, storage_open(dst, 'wb') as fo:
                while True:
                    if self._cancel_job:
                        break
                    buf = fi.read(4 * 1024 * 1024)
                    if not buf:
                        try: os.remove(src)
                        except OSError: pass
                        return True
                    fo.write(buf)
            try: os.remove(dst)      # cancelled mid-copy
            except OSError: pass
            return False
        except StorageWriteError:
            raise
        except Exception:
            return False

    def _missing_segment_indices(self):
        try:
            ordinary = hls_cache.plain_dir(self._temp_folder)
        except OSError as exc:
            raise StorageWriteError(
                self._temp_folder, exc, operation='inspect cached segment'
            ) from exc
        if not ordinary:
            raise StorageWriteError(
                self._temp_folder,
                OSError(errno.EINVAL, 'Unsafe segment cache directory'),
                operation='inspect cached segment',
            )
        missing = []
        for idx in range(len(self._tsList)):
            seg = self._seg_savename(idx)
            try:
                info = os.stat(seg, follow_symlinks=False)
            except FileNotFoundError:
                missing.append(idx)
                continue
            except OSError as exc:
                raise StorageWriteError(
                    seg, exc, operation='inspect cached segment') from exc
            if not stat.S_ISREG(info.st_mode):
                raise StorageWriteError(
                    seg,
                    OSError(errno.EINVAL, 'Cached segment is not a regular file'),
                    operation='inspect cached segment',
                )
            if info.st_size <= 0:
                missing.append(idx)
        return missing

    def _mergeMp4Chunks(self):
        start_time = time.time()
        self._missing_merge_segments = []
        missing = self._missing_segment_indices()
        if missing:
            self._missing_merge_segments = missing
            if not self._cancel_job:
                print(
                    f"\n片段 {missing[0]} 遺失 (共缺 {len(missing)} 個片段), 合成失敗!!!",
                    flush=True,
                )
            return 0
        saveName = self._get_video_savename()
        part = saveName + '.part'
        for p in (saveName, part):
            if os.path.exists(p):
                try: os.remove(p)
                except OSError: pass
        n = len(self._tsList)
        print(f'開始合成影片...共有 {n} 個片段', flush=True)

        # Keep the full-size merge and remux copies on the selected download
        # volume.  Windows' default temp directory normally lives on C:, and
        # using it here could consume almost two extra copies of a video after
        # the segment progress had already reached 100%.
        try:
            workdir = tempfile.mkdtemp(
                prefix='uav-remux-', dir=self._dest_folder)
        except OSError as exc:
            raise StorageWriteError(self._dest_folder, exc) from exc
        merged = os.path.join(workdir, 'merged.ts')
        out_mp4 = os.path.join(workdir, 'out.mp4')
        published = False
        try:
            remaining = n
            with storage_open(merged, 'wb') as out:
                for idx, ts_url in enumerate(self._tsList):
                    if self._cancel_job:
                        return 0
                    seg = self._seg_savename(idx)
                    if not os.path.exists(seg):
                        missing = self._missing_segment_indices()
                        if idx not in missing:
                            missing.append(idx)
                        self._missing_merge_segments = sorted(missing)
                        if not self._cancel_job:
                            print(f"\n片段 {idx} 遺失, 合成失敗!!!", flush=True)
                        return 0
                    try:
                        with storage_open(seg, 'rb') as f:
                            shutil.copyfileobj(f, out, 1024 * 1024)
                    except StorageWriteError as exc:
                        if isinstance(exc.__cause__, FileNotFoundError):
                            missing = self._missing_segment_indices()
                            if idx not in missing:
                                missing.append(idx)
                            self._missing_merge_segments = sorted(missing)
                            if not self._cancel_job:
                                print(f"\n片段 {idx} 遺失, 合成失敗!!!", flush=True)
                            return 0
                        raise
                    remaining -= 1
                    print(f'\r合成影片中, 剩餘 {remaining} 個片段', end="")
            print()
            if self._cancel_job:
                return 0

            ok = self._remux_to_mp4(merged, out_mp4, workdir)
            if self._cancel_job:
                return 0
            if ok:
                moved = self._cancellable_move(out_mp4, part)
            else:
                print('[合成] ffmpeg 無法使用或重新封裝失敗，改用原始合併（檔案可播放，但部分播放器/NAS 拖曳進度可能異常）', flush=True)
                moved = self._cancellable_move(merged, part)
            if self._cancel_job or not moved:
                if os.path.exists(part):
                    try: os.remove(part)
                    except OSError: pass
                return 0
            try:
                os.replace(part, saveName)
            except OSError as exc:
                raise StorageWriteError(saveName, exc) from exc
            published = True
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
            if not published and os.path.exists(part):
                try: os.remove(part)
                except OSError: pass

        spent_time = time.time() - start_time
        print(f'\n合成完成，花費 {spent_time:.1f} 秒', flush=True)
        self._deleteMp4Chunks()
        if self._temp_folder != self._dest_folder:
            try: os.rmdir(self._temp_folder)
            except OSError: pass
        return spent_time

    def _remux_to_mp4(self, merged_ts, out_mp4, workdir):
        ffmpeg = locate_ffmpeg()
        if not ffmpeg:
            print('[合成] 找不到 ffmpeg，略過重新封裝', flush=True)
            return False
        ff_dir = _ffmpeg_safe_dir(workdir)
        in_arg = os.path.join(ff_dir, os.path.basename(merged_ts))
        out_arg = os.path.join(ff_dir, os.path.basename(out_mp4))
        log_path = os.path.join(workdir, 'ffmpeg.log')
        cmd = [ffmpeg, '-y', '-hide_banner', '-loglevel', 'error',
               '-fflags', '+genpts', '-i', in_arg,
               '-c', 'copy', '-movflags', '+faststart',
               '-avoid_negative_ts', 'make_zero', out_arg]
        print('正在重新封裝為可正常拖曳的 MP4 ...', flush=True)
        try:
            with storage_open(log_path, 'wb') as errf:
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=errf,
                                        **_no_window_kwargs())
                self._ffmpeg_proc = proc
                try:
                    while True:
                        try:
                            proc.wait(timeout=0.3); break
                        except subprocess.TimeoutExpired:
                            if self._cancel_job:
                                proc.kill(); proc.wait(); return False
                finally:
                    self._ffmpeg_proc = None
        except StorageWriteError:
            raise
        except Exception as e:
            print(f'[合成] ffmpeg 執行錯誤: {e}', flush=True)
            return False
        if self._cancel_job:
            return False
        try:
            if proc.returncode == 0 and os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 0:
                return True
        except OSError as exc:
            raise StorageWriteError(out_mp4, exc) from exc
        tail = ''
        try:
            with storage_open(log_path, 'r', encoding='utf-8', errors='replace') as f:
                tail = f.read()[-800:]
        except StorageWriteError:
            raise
        except Exception:
            pass
        storage_failure = re.search(
            r'no space left|disk (?:is )?full|input/output error|'
            r'i/o error|device (?:is )?not ready|no such device|'
            r'device not connected|error (?:writing|closing)|'
            r'failed to (?:write|flush)', tail, re.IGNORECASE)
        if storage_failure:
            raise StorageWriteError(out_mp4, OSError(tail.strip()))
        print(f'[合成] ffmpeg 重新封裝失敗 rc={proc.returncode}: {tail}', flush=True)
        return False

    def _failed_segment(self, index, reason):
        # Only fixed, program-generated categories go here, never exception
        # strings, response bodies, request URLs, keys or filesystem paths.
        reasons = getattr(self, '_round_failures', None)
        if reasons is not None:
            with self._speed_lock:
                if (self.respect_segment_denials and reason == 'HTTP 403' and
                        hasattr(self, '_denied_indices')):
                    self._denied_indices.add(index)
                count, earliest = reasons.get(reason, (0, index))
                reasons[reason] = (count + 1, min(earliest, index))
        return False

    def _scrape(self, task):
        """Download and decrypt one segment. task=(seq_num, url)"""
        if self._cancel_job or getattr(self, '_storage_error', None):
            return False
        seq_num, url = task
        saveName = self._seg_savename(seq_num)
        try:
            reusable = _reusable_ts(saveName)
        except StorageWriteError as exc:
            self._storage_error = exc
            raise
        if reusable:
            # Segment already on disk (e.g. from a resumed job) — drop from pending
            with self._speed_lock:
                self._pending_set.discard((seq_num, url))
            return True

        response = None
        failure_stage = 'transport failure'
        try:
            throttled = speed_limiter.limit_bps > 0
            options = {'stream': True} if throttled else {}
            response = self._media_get(url, timeout=25, **options)
            if self._cancel_job:
                return False
            if response.status_code != 200:
                status = response.status_code
                reason = f'HTTP {status}' if type(status) is int and 100 <= status <= 599 else 'HTTP error'
                return self._failed_segment(seq_num, reason)
            if getattr(response, '_uav_bandwidth_accounted', False):
                content_ts = response.content
            elif throttled:
                payload = bytearray()
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if self._cancel_job:
                        return False
                    if chunk:
                        if speed_limiter.acquire(len(chunk), cancel_check=lambda: bool(self._cancel_job)) is False:
                            return False
                        payload.extend(chunk)
                content_ts = bytes(payload)
            else:
                content_ts = response.content
                if speed_limiter.acquire(len(content_ts), cancel_check=lambda: bool(self._cancel_job)) is False:
                    return False
            if self._cancel_job or getattr(self, '_storage_error', None):
                return False
            if not content_ts:
                return self._failed_segment(seq_num, 'empty response')
            failure_stage = 'decryption failure'
            cipher = self._make_cipher(seq_num)
            if cipher is not None:
                content_ts = cipher.decrypt(content_ts)
            # Provider wrappers/TS headers belong to the plaintext stream.
            # LUC encrypts the whole segment, so stripping its ciphertext
            # before AES decryption would discard every valid segment.
            failure_stage = 'invalid media'
            content_ts = self._transform_segment(content_ts)
            if not _is_valid_ts_segment(content_ts):
                return self._failed_segment(seq_num, failure_stage)
            # Remove valid CBC padding only when doing so restores the TS
            # packet boundary. Some providers already supply unpadded TS.
            if cipher is not None and len(content_ts) % 188:
                tail = content_ts[-1]
                if (1 <= tail <= 16 and (len(content_ts) - tail) % 188 == 0
                        and content_ts.endswith(bytes([tail]) * tail)):
                    content_ts = content_ts[:-tail]
            if self._cancel_job or getattr(self, '_storage_error', None):
                return False
            # Publish only fully written segments. A disk error must not
            # leave a truncated .ts looking resumable on the next run.
            part = saveName + '.part'
            with storage_open(part, 'wb') as f:
                f.write(content_ts)
            try:
                os.replace(part, saveName)
            except OSError as exc:
                raise StorageWriteError(saveName, exc) from exc
            observer = getattr(self, '_partial_segment_written', None)
            if callable(observer):
                try:
                    observer(seq_num, content_ts)
                except Exception:
                    pass  # Optional export metadata cannot fail a valid transfer.
            with self._speed_lock:
                self._pending_set.discard((seq_num, url))
                self._bytes_downloaded += len(content_ts)
                remain = len(self._pending_set)
                elapsed = time.time() - self._speed_start
                speed = self._bytes_downloaded / elapsed if elapsed > 0 else 0
                done = self._job_total - remain
                remain_time = (remain * elapsed / done) if done > 0 else 0
                if remain_time > 60:
                    rem_str = f"{remain_time//60:.0f}分 {remain_time%60:.0f}秒"
                else:
                    rem_str = f"{remain_time:.0f}秒"
                speed_str = f"{speed/1024:.0f} KB/s" if speed < 1024*1024 else f"{speed/1024/1024:.1f} MB/s"
                cached = getattr(self, '_cached_at_start', 0)
                print(f'\r下載中: {cached + done}/{cached + self._job_total} 片段 | {speed_str} | 剩餘 {rem_str}  ', end='', flush=True)
                if self._progress_callback:
                    self._progress_callback(cached + done, cached + self._job_total, speed)
            return True
        except StorageWriteError as exc:
            self._storage_error = exc
            raise
        except Exception as exc:
            status = getattr(exc, 'status_code', None)
            if failure_stage == 'transport failure' and type(status) is int and 100 <= status <= 599:
                return self._failed_segment(seq_num, f'HTTP {status}')
            return self._failed_segment(seq_num, failure_stage)

        finally:
            close = getattr(response, 'close', None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass  # Cleanup must not replace the download outcome.

    def _run_segment_round(self, tasks):
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=self._max_workers)
        try:
            with executor:
                self._t2_executor = executor
                if self._cancel_job:
                    # Stop may have run just before the pool became visible.
                    # Do not allocate one cancelled/no-op future per segment.
                    if self._storage_error is not None:
                        raise self._storage_error
                    return
                try:
                    # map submits eagerly on supported Python versions. Stop can
                    # shut down this pool before its last submit has happened.
                    results = executor.map(self._scrape, tasks, timeout=None)
                except RuntimeError as exc:
                    if not (self._cancel_job and type(exc) is RuntimeError
                            and exc.args == ('cannot schedule new futures after shutdown',)):
                        raise
                else:
                    # Worker exceptions belong to the result iterator, not to
                    # submission; never mistake one for an expected shutdown.
                    for _ in results:
                        pass
        except concurrent.futures.CancelledError:
            if self._storage_error is None and not self._cancel_job:
                raise
        finally:
            # __exit__ has joined active writers, including a writer whose
            # on-disk error was recorded after another future was cancelled.
            if self._t2_executor is executor:
                self._t2_executor = None
        if self._storage_error is not None:
            raise self._storage_error

    def _startCrawl(self):
        self._storage_error = None
        self._progress_unit = 'segments'
        self._speed_start = time.time()
        self._bytes_downloaded = 0
        total = len(self._tsList)
        self._job_total = len(self._pending_set)
        print(f'共 {total} 片段，已完成 {total - self._job_total}，剩餘 {self._job_total}...', flush=True)

        max_rounds = max(1, int(getattr(
            self, '_segment_retry_rounds',
            getattr(self, 'segment_retry_rounds', 6))))
        retry_base_delay = max(0.0, float(getattr(
            self, '_segment_retry_base_delay',
            getattr(self, 'segment_retry_base_delay', 1.5))))
        retry_max_delay = max(retry_base_delay, float(getattr(
            self, '_segment_retry_max_delay',
            getattr(self, 'segment_retry_max_delay', 6.0))))
        self._denied_indices = set()
        self._denial_deferred = 0
        self._cached_at_start = total - self._job_total if self.respect_segment_denials else 0
        max_playlist_refreshes = max(0, int(getattr(
            self, '_max_playlist_refreshes',
            getattr(self, 'max_playlist_refreshes', 2))))
        playlist_refreshes = 0
        if self._cached_at_start and getattr(self, '_progress_callback', None):
            self._progress_callback(self._cached_at_start, total, 0)
        for round_num in range(1, max_rounds + 1):
            if not self._pending_set or self._cancel_job:
                break
            tasks = [t for t in self._pending_set if t[0] not in self._denied_indices]
            if not tasks:
                break
            self._round_failures = {}
            if self.respect_segment_denials:
                tasks.sort(key=lambda task: task[0])
                if round_num == 1 and self._cached_at_start:
                    # On resume, do not spend a whole batch before learning
                    # whether the first missing segment is still refused.
                    first = tasks[0]
                    self._scrape(first)
                    tasks = tasks[1:]
                    if first[0] in self._denied_indices:
                        self._denial_deferred = len(tasks)
                        break
            self._run_segment_round(tasks)
            still_pending = len(self._pending_set)
            if self._denial_deferred or still_pending == len(self._denied_indices):
                break
            if (not self._cancel_job and still_pending > 0 and round_num < max_rounds
                    and not self.respect_segment_denials
                    and playlist_refreshes < max_playlist_refreshes
                    and any(code in self._round_failures for code in ('HTTP 403', 'HTTP 410'))):
                playlist_refreshes += 1
                if self._refresh_playlist_urls():
                    print('\n[下載] 偵測到片段授權可能過期，已重新整理播放清單...', flush=True)
            if round_num < max_rounds:
                print(f'\n重試第 {round_num} 次，剩餘 {still_pending} 片段...', flush=True)
                if not self._cancel_job:
                    delay = min(
                        retry_base_delay * round_num,
                        retry_max_delay)
                    if delay > 0:
                        time.sleep(delay)

        spent = time.time() - self._speed_start
        if not self._cancel_job:
            final_pending = len(self._pending_set)
            if final_pending == 0:
                print(f'\n爬取完成！花費 {spent/60:.1f} 分鐘', flush=True)
            else:
                print(f'\n爬取結束，{final_pending} 個片段失敗', flush=True)

    def _prepareCrawl(self):
        self._pending_set = set()
        for i, url in enumerate(self._tsList):
            saveName = self._seg_savename(i)
            if not _reusable_ts(saveName):
                self._pending_set.add((i, url))
        if self._pending_set:
            self._startCrawl()

    def download_image(self):
        if not self.is_target_image_exist():
            self._create_dest_folder()
            try:
                response = self._media_get(self._imageUrl, timeout=15)
                if response.status_code != 200:
                    return None
                with storage_open(self._get_image_savename(), 'wb') as fs:
                    fs.write(response.content)
            except StorageWriteError:
                raise
            except Exception:
                return None
        return self._get_image_savename()

    def _retire_cache(self):
        """Owner only, inside the output lease, after all segment writers exit."""
        try:
            temp = getattr(self, '_temp_folder', None)
            dest = getattr(self, '_dest_folder', None)
            if (not temp or not dest or os.path.dirname(os.path.abspath(temp)) != os.path.abspath(dest)
                    or not hls_cache.plain_dir(temp)
                    or os.path.basename(temp) != hls_cache.cache_name(
                        self._dirName, self._targetName, self._playlist_fingerprint)):
                return
            for index in range(len(self._tsList)):
                for file in (self._seg_savename(index), self._seg_savename(index) + '.part'):
                    try: os.remove(file)
                    except FileNotFoundError: pass
            os.rmdir(temp)  # Never remove the destination or an unrelated file.
        except OSError:
            pass

    def cleanup_temp(self):
        # Requests from the UI (including a late cancellation) must never
        # touch the filesystem. Only the current owner can retire its cache.
        self._cleanup_requested = True

    def start_download(self):
        if self._cancel_job:
            return False
        self._progress_unit = 'preparing'
        self._create_dest_folder()
        with hls_cache.output_lease(self._dest_folder, self._targetName):
            return self._start_owned_download()

    def _start_owned_download(self):
        if self._cancel_job:
            return False
        self.download_image()
        if not self.is_target_video_exist():
            self._create_m3u8()
            self._temp_folder = hls_cache.select_cache(
                self._dest_folder, self._dirName, self._targetName,
                self._playlist_fingerprint, len(self._tsList))
            # A true disk failure must propagate and preserve the cache, even
            # when a cancel request arrived while the last writer was retiring.
            result = self._transfer_segments()
            if self._cancel_job and getattr(self, '_cleanup_requested', False):
                self._retire_cache()
            return result
        else:
            print("檔案已存在!!", flush=True)
        return not self._cancel_job

    def _transfer_segments(self):
        if not self._cancel_job:
            self._prepareCrawl()
        merge_repairs = 0
        max_merge_repairs = max(0, int(getattr(
            self, '_max_merge_repairs',
            getattr(self, 'max_merge_repairs', 1))))
        while not self._cancel_job and not getattr(self, '_pending_set', None):
            self._missing_merge_segments = []
            self._progress_unit = 'postprocess'
            merged = self._mergeMp4Chunks()
            if merged or self._cancel_job:
                break
            missing = list(getattr(self, '_missing_merge_segments', ()) or ())
            if not missing:
                raise Exception("merge/publish failed")
            if merge_repairs < max_merge_repairs:
                merge_repairs += 1
                print(
                    f'\n[合成] 偵測到 {len(missing)} 個片段遺失，嘗試重新下載補齊...',
                    flush=True,
                )
                self._pending_set = {(idx, self._tsList[idx]) for idx in missing}
                self._startCrawl()
                continue
            self._round_failures = {
                'missing before merge': (len(missing), min(missing)),
            }
            self._pending_set = {(idx, self._tsList[idx]) for idx in missing}
            break
        if not self._cancel_job and getattr(self, '_pending_set', None):
            pending = len(self._pending_set)
            reasons = sorted(getattr(self, '_round_failures', {}).items(),
                             key=lambda item: (-item[1][0], item[0]))
            denied = getattr(self, '_denied_indices', ())
            if denied:
                reasons = [('HTTP 403', (len(denied), min(denied)))] + [
                    pair for pair in reasons if pair[0] != 'HTTP 403']
            detail = ', '.join(f'{reason} ×{n} (e.g. segment {i + 1})'
                               for reason, (n, i) in reasons[:6])
            if denied:
                if self._denial_deferred:
                    detail += f'; {self._denial_deferred} not requested in this round'
                detail += '; access denied; cache retained; retry manually later'
            raise DownloadIncompleteError(pending, detail=detail)
        return not self._cancel_job

    def cancel_download(self, cleanup=True):
        print("\n取消下載....", flush=True)
        if cleanup:
            self._cleanup_requested = True
        self._cancel_job = True
        segment_executor = self._t2_executor
        if segment_executor is not None:
            try: segment_executor.shutdown(wait=False, cancel_futures=True)
            except TypeError: segment_executor.shutdown(wait=False)
            # The owner clears the reference after all active writers retire.
        if self._t_executor:
            try: self._t_executor.shutdown(wait=False, cancel_futures=True)
            except TypeError: self._t_executor.shutdown(wait=False)
            self._t_executor = None
        proc = getattr(self, '_ffmpeg_proc', None)
        if proc is not None:
            try: proc.kill()
            except Exception: pass
        print("\n下載已取消", flush=True)

    def begin_concurrent_download(self):
        self._t_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self._t_future = self._t_executor.submit(self.start_download)

    def is_concurrent_dowload_completed(self):
        if not self._t_future or not self._t_future.done():
            return False
        self._t_future = None
        return True

    def end_concurrent_download(self):
        if self._t_executor:
            self._t_executor.shutdown(wait=False)
            self._t_executor = None


class SiteUrlList_M3U8:
    def getLinks(self): return self.links
    def getLinkDescs(self): return self.linkDescriptions
    def getListType(self): return self.listType
    def getTotalLinks(self): return self.totalLinks
    def getTotalPages(self): return self.totalPages
    def getCurrentPage(self): return self.currentPage
    def getSortType(self): return self.sortType
    def isVaildLinks(self): return False if self.islist is None else True
