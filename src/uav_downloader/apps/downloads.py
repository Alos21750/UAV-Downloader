"""Testable download-workflow helpers shared by the desktop UI.

This module deliberately has no Tk dependency.  Queue import/export, filtering,
error classification and storage checks can therefore be verified without
constructing a window and can later be reused by another UI.
"""

from __future__ import annotations

import csv
import errno
import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from uav_downloader.core.video_identity import huangguo_video_code


URL_RE = re.compile(
    r"https?://[^\s<>'\"\u2018-\u201f\u2026\u3000-\u303f\uff00-\uffef]+",
    re.IGNORECASE)
# Full-width and CJK punctuation is never part of a supported video URL, but
# people routinely paste links inside Chinese sentences or brackets. Stop the
# match there instead of letting a trailing "。" or "，" invalidate the URL.
_TRAILING_URL_PUNCTUATION = ".,;:!?)]}'\""
TERMINAL_STATES = frozenset({
    '已下載', '未偵測到日語語音', '已取消', '網址錯誤',
})
ACTIVE_STATES = frozenset({
    '準備中', '下載中', '字幕準備中', '字幕模型準備中',
    '字幕辨識中', '字幕翻譯中',
})
QUEUED_STATES = frozenset({'等待中', '等待重試', '已排程'})
FAILED_STATES = frozenset({'未完成', '封鎖/解析失敗', '網址錯誤'})
DONE_STATES = frozenset({'已下載', '未偵測到日語語音'})
PAUSED_STATES = frozenset({'已暫停', '已取消'})


@dataclass(frozen=True)
class QueueAddSummary:
    """Outcome shown after adding or starting a batch."""

    requested: int = 0
    added: int = 0
    duplicates: int = 0
    unsupported: int = 0
    started: int = 0


@dataclass(frozen=True)
class StoragePreflight:
    ok: bool
    path: str
    free_bytes: int = 0
    error: str = ''


@dataclass(frozen=True)
class DownloadProblem:
    code: str
    retryable: bool


def extract_urls(text: object, *, max_urls: int = 5000) -> list[str]:
    """Extract unique HTTP(S) URLs while preserving user-visible order."""
    seen: set[str] = set()
    urls: list[str] = []
    for match in URL_RE.finditer(str(text or '')):
        url = match.group(0).rstrip(_TRAILING_URL_PUNCTUATION)
        if len(url) > 2048 or url in seen:
            continue
        seen.add(url)
        urls.append(url)
        if len(urls) >= max_urls:
            break
    return urls


def normalize_url_input(text: object) -> str:
    """Return the single URL a person typed or pasted into a one-line field.

    Surrounding text and message punctuation such as “下載這個：URL。” are
    common in chat copy; when exactly one URL is present, validate that URL.
    Text with no URL or with several URLs stays unchanged so callers keep
    reporting it as unsupported instead of silently picking one.
    """
    raw = str(text or '').strip()
    if not raw:
        return ''
    urls = extract_urls(raw, max_urls=2)
    return urls[0] if len(urls) == 1 else raw


def load_url_file(path: str, *, max_urls: int = 5000) -> list[str]:
    """Read URLs from UTF-8 text, CSV, or JSON exports."""
    source = Path(path)
    if source.stat().st_size > 16 * 1024 * 1024:
        raise ValueError('URL import file is too large')
    suffix = source.suffix.lower()
    if suffix == '.json':
        raw = json.loads(source.read_text(encoding='utf-8-sig'))
        if isinstance(raw, dict):
            raw = raw.get('items', raw.get('urls', []))
        values = []
        for item in raw if isinstance(raw, list) else []:
            values.append(item.get('url', '') if isinstance(item, dict) else item)
        return extract_urls('\n'.join(str(value) for value in values),
                            max_urls=max_urls)
    if suffix == '.csv':
        with source.open('r', encoding='utf-8-sig', newline='') as handle:
            values = []
            for row in csv.DictReader(handle):
                lowered = {str(key or '').strip().lower(): value
                           for key, value in row.items()}
                values.append(
                    lowered.get('url') or lowered.get('網址') or
                    lowered.get('source url') or '')
                if len(values) >= max_urls:
                    break
        return extract_urls('\n'.join(str(value) for value in values),
                            max_urls=max_urls)
    return extract_urls(
        source.read_text(encoding='utf-8-sig'), max_urls=max_urls)


def site_name(url: str) -> str:
    host = (urlsplit(str(url or '')).hostname or '').lower()
    if 'missav' in host:
        return 'MissAV'
    if host in {'jable.tv', 'www.jable.tv', 'fs1.app', 'www.fs1.app'}:
        return 'JableTV'
    if 'supjav' in host:
        return 'SupJav'
    if 'hanime1' in host:
        return 'Hanime1'
    if host in {'huangguoai.com', 'www.huangguoai.com'}:
        return 'Huangguo'
    return host or 'Local'


def video_code(url: str, title: str = '') -> str:
    """Return a concise code for secondary row metadata."""
    if site_name(url) == 'Huangguo':
        return huangguo_video_code(url)
    first = str(title or '').strip().split(maxsplit=1)
    if first and re.search(r'\d', first[0]):
        return first[0]
    path = urlsplit(str(url or '')).path.rstrip('/').rsplit('/', 1)[-1]
    return path or str(url or '')


def filter_items(items, filter_name: str, query: str = ''):
    key = str(filter_name or 'all').strip().lower()
    states = {'active': ACTIVE_STATES, 'queued': QUEUED_STATES, 'failed': FAILED_STATES,
              'done': DONE_STATES, 'paused': PAUSED_STATES}.get(key)
    terms = query.casefold().split()
    results = []
    for item in items:
        if states and item.state not in states:
            continue
        if terms:
            text = f'{item.site} {item.name} {item.url}'.casefold()
            if not all(term in text for term in terms):
                continue
        results.append(item)
    return results


def storage_problem_code(error: object) -> str:
    # StorageWriteError is serialized in the queue. Match our own prefix, not
    # arbitrary digits or keywords in the destination or OS-provided details.
    tag = re.match(r'^\[Errno (\d{1,5})\] Destination storage I/O failed \[', str(error or ''))
    if not tag:
        return ''
    code = int(tag[1])
    if code == errno.ENOSPC:
        return 'disk_full'
    if code in (errno.EACCES, errno.EPERM):
        return 'permission'
    if code in (errno.ENOENT, errno.ENOTDIR):
        return 'storage_path'
    return 'storage_io'


def classify_download_problem(error: object, state: str = '') -> DownloadProblem:
    disk = storage_problem_code(error)
    if disk:
        return DownloadProblem(disk, False)
    value = str(error or '').lower()
    # This prefix is also saved in CSV, where the exception type is lost.
    # A segment-level HTTP status or example index (e.g. 404) doesn't mean
    # the *video page* is missing. Keep the normal bounded retry policy.
    if value.startswith('download incomplete (') and 'segment(s) still unavailable;' in value:
        if 'access denied; cache retained' in value:
            return DownloadProblem('segment_access_denied', False)
        return DownloadProblem('incomplete_segments', True)
    if state == '網址錯誤' or 'unsupported' in value or '不支援' in value:
        return DownloadProblem('unsupported_url', False)
    if ('no space' in value or 'disk full' in value or
            'not enough free' in value or 'enospc' in value):
        return DownloadProblem('disk_full', False)
    if ('permission' in value or 'access is denied' in value or
            'permission denied' in value):
        return DownloadProblem('permission', False)
    if ('ffmpeg' in value and ('not found' in value or 'missing' in value)):
        return DownloadProblem('ffmpeg_missing', False)
    if (state == '封鎖/解析失敗' or 'cloudflare' in value or
            'blocked' in value or '429' in value or '403' in value):
        return DownloadProblem('blocked', True)
    if ('timeout' in value or 'timed out' in value or
            'connection' in value or 'reset by peer' in value or
            'temporarily unavailable' in value):
        return DownloadProblem('network', True)
    if ('not found' in value or '404' in value or 'removed' in value):
        return DownloadProblem('video_missing', False)
    if state in FAILED_STATES or value:
        return DownloadProblem('parse_or_unknown', True)
    return DownloadProblem('', False)


def storage_preflight(
        destination: str, *, minimum_free_bytes: int = 512 * 1024 * 1024,
) -> StoragePreflight:
    """Create/check a destination before a batch is allowed to start."""
    path = os.path.abspath(destination or 'download')
    try:
        os.makedirs(path, exist_ok=True)
        if not os.path.isdir(path):
            return StoragePreflight(False, path, error='not_a_directory')
        descriptor, probe = tempfile.mkstemp(
            prefix='.uav-write-test-', dir=path)
        try:
            with os.fdopen(descriptor, 'wb') as handle:
                descriptor = -1
                handle.write(b'uav')
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            try:
                os.remove(probe)
            except FileNotFoundError:
                pass
        free = int(shutil.disk_usage(path).free)
        if free < max(0, int(minimum_free_bytes)):
            return StoragePreflight(False, path, free, 'low_space')
        return StoragePreflight(True, path, free)
    except OSError as exc:
        return StoragePreflight(False, path, error=str(exc))


def format_eta(seconds: object) -> str:
    try:
        remaining = max(0, int(float(seconds)))
    except (TypeError, ValueError, OverflowError):
        return ''
    if remaining >= 86400:
        return f'{remaining // 86400}d {(remaining % 86400) // 3600}h'
    if remaining >= 3600:
        return f'{remaining // 3600}h {(remaining % 3600) // 60}m'
    if remaining >= 60:
        return f'{remaining // 60}m {remaining % 60}s'
    return f'{remaining}s'


def next_schedule_epoch(value: object, *, now: float | None = None) -> float:
    """Return the next local HH:MM occurrence; blank means immediately."""
    raw = str(value or '').strip()
    current = time.time() if now is None else float(now)
    if not raw:
        return 0.0
    match = re.fullmatch(r'([01]?\d|2[0-3]):([0-5]\d)', raw)
    if not match:
        raise ValueError('Schedule must use HH:MM')
    local = time.localtime(current)
    candidate = time.mktime((
        local.tm_year, local.tm_mon, local.tm_mday,
        int(match.group(1)), int(match.group(2)), 0,
        local.tm_wday, local.tm_yday, local.tm_isdst,
    ))
    if candidate <= current:
        candidate += 86400
    return candidate


def export_items(items, path: str) -> None:
    """Export a user-readable queue/history snapshot to CSV or JSON."""
    fields = (
        'job_id', 'state', 'name', 'site', 'code', 'progress', 'speed',
        'eta', 'url', 'destination', 'resolution', 'filename_template',
        'error_code', 'error', 'created_at', 'updated_at',
    )
    records = []
    for item in items:
        record = {
            'job_id': getattr(item, 'job_id', ''),
            'state': getattr(item, 'state', ''),
            'name': getattr(item, 'name', ''),
            'site': getattr(item, 'site', '') or site_name(item.url),
            'code': video_code(item.url, getattr(item, 'name', '')),
            'progress': getattr(item, 'progress', 0),
            'speed': getattr(item, 'speed', ''),
            'eta': getattr(item, 'eta', ''),
            'url': getattr(item, 'url', ''),
            'destination': getattr(item, 'dest', ''),
            'resolution': getattr(item, 'resolution', ''),
            'filename_template': getattr(item, 'filename_template', ''),
            'error_code': getattr(item, 'error_code', ''),
            'error': getattr(item, 'error', ''),
            'created_at': getattr(item, 'created_at', 0),
            'updated_at': getattr(item, 'updated_at', 0),
        }
        records.append(record)
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + '.tmp')
    if destination.suffix.lower() == '.json':
        temporary.write_text(
            json.dumps({'schema': 1, 'items': records}, ensure_ascii=False,
                       indent=2),
            encoding='utf-8',
        )
    else:
        with temporary.open('w', encoding='utf-8-sig', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            # Site metadata is untrusted. Excel may evaluate a quoted CSV cell
            # as a formula, so neutralize it in the user-facing CSV export.
            # JSON remains lossless; internal queue persistence is separate.
            writer.writerows({
                key: ("'" + value if isinstance(value, str) and
                      (value[:1] in {'=', '+', '-', '@', '\t', '\r', '\n'} or
                       value.lstrip().startswith(('=', '+', '-', '@')))
                      else value)
                for key, value in record.items()
            } for record in records)
            handle.flush()
            os.fsync(handle.fileno())
    os.replace(temporary, destination)
