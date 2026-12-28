#!/usr/bin/env python
# coding: utf-8
"""UAV Browser: interactive multi-site video downloader GUI."""

import os
import sys
import re
import io
import csv
import json
import time
import shutil
import webbrowser
import threading
import queue
import concurrent.futures
import uuid
import tkinter as tk
from itertools import chain, islice
from tkinter import filedialog, messagebox
from typing import Optional
from urllib.parse import urlsplit

import customtkinter as ctk
from uav_downloader.ui.scroll import ScrollableFrame
import requests
from PIL import Image

from uav_downloader.core import config
from uav_downloader.core.storage import StorageWriteError
from uav_downloader import sites as M3U8Sites
from uav_downloader.i18n import sites as site_i18n
from uav_downloader.core import updater
from uav_downloader.core.ssl import SharedSSLAdapter, get_shared_ssl_context
from uav_downloader.sites.jabletv import JableTVBrowser
from uav_downloader.sites.missav import MissAVBrowser, SiteMissAV
from uav_downloader.core.partial_export import (
    Receipts, discard_receipt, export_prefix, receipt_binding, restore_prefix, store_prefix,
)
from uav_downloader.sites.supjav import SupJavBrowser
from uav_downloader.sites.huangguo import HuangguoBrowser
from uav_downloader.sites.hanime1 import (
    HANIME1_FILTER_TAG_GROUPS,
    Hanime1Browser,
    SiteHanime1,
)
from uav_downloader.sites.base import DownloadIncompleteError, MirrorsBlockedError, locate_ffmpeg
from uav_downloader.core.config import headers
from uav_downloader.i18n.locales import T, set_lang, get_lang, ui_font, LANGUAGES, state_label
from uav_downloader.subtitles.engine import (
    SubtitleCancelled,
    generate_subtitles,
    normalize_recognition_quality,
    normalize_subtitle_mode,
)
from uav_downloader.ui.translation_settings import (
    open_translation_settings_dialog,
    translation_failure_message,
    translation_provider_summary,
)
from uav_downloader.ui.preview import open_video_preview
from uav_downloader.core.video_identity import (
    normalize_source_subtitle_evidence,
    trusted_chinese_subtitle_evidence,
)
from uav_downloader.ui.theme import (
    ACCENT, ACCENT_HOVER, ACCENT_DIM,
    SUCCESS, SUCCESS_DIM, WARNING, WARNING_DIM, ERROR_C, ERROR_DIM,
    BG_DARK, BG_CARD, BG_CARD_HOVER, BG_INPUT, BG_HEADER, BG_SECTION,
    BG_SIDEBAR, BG_BADGE, TEXT_PRI, TEXT_SEC, TEXT_DIM, TEXT_LINK,
    BORDER, BORDER_HOVER, BORDER_CARD, WHITE, CARD_RADIUS, CONTROL_RADIUS,
    browse_columns_for_width,
)
from uav_downloader.metadata import APP_DISPLAY_NAMES, PRODUCT_NAME, VERSION
from uav_downloader.apps.downloads import (
    ACTIVE_STATES,
    DONE_STATES,
    FAILED_STATES,
    PAUSED_STATES,
    QUEUED_STATES,
    QueueAddSummary,
    classify_download_problem,
    export_items,
    extract_urls,
    filter_items,
    format_eta,
    load_url_file,
    next_schedule_epoch,
    site_name,
    storage_problem_code,
    storage_preflight,
    video_code,
)

APP_VERSION = VERSION

# issue #24: startup breadcrumbs — no-op if crashlog unavailable
try:
    from uav_downloader.core.crashlog import breadcrumb as _crumb
except Exception:
    def _crumb(msg):
        pass

DEFAULT_CONCURRENT = 2
MAX_CONCURRENT = 32
SLOW_REQUEUE_GRACE_SECONDS = 60
SLOW_REQUEUE_MAX_ATTEMPTS = 3
SETTINGS_INLINE_HELP_WRAP = 620
MAX_VISIBLE_ROWS = 200
MAX_PERSIST_ROWS = 1000
# Virtual download list geometry, in unscaled CustomTkinter units. Each row
# occupies a fixed 90-unit slot: 76-unit card inside 7 units of padding.
# Only rows intersecting the viewport (plus a small overscan) are created.
DL_ROW_HEIGHT = 90
DL_ROW_TOP_PAD = 7
DL_ROW_BOTTOM_PAD = 7
DL_ROW_INSET_X = 16
DL_ROW_OVERSCAN = 2
DL_FOOTER_TOP_PAD = 4
DL_FOOTER_HEIGHT = 40
HARD_LOAD_LIMIT = 5000
CSV_PATH = config.queue_csv_path()
ERR_BLOCKED = '__cf_blocked__'

SITES = {
    'JableTV': {'browser': JableTVBrowser},
    'MissAV': {'browser': MissAVBrowser},
    'SupJav': {'browser': SupJavBrowser},
    'Hanime1': {'browser': Hanime1Browser},
    'Huangguo': {'browser': HuangguoBrowser},
}


_STATE_PRIORITY = {
    '下載中': 0,
    '字幕準備中': 1,
    '字幕模型準備中': 1,
    '字幕辨識中': 2,
    '字幕翻譯中': 3,
    '準備中': 4,
    '等待中': 5,
    '等待重試': 5,
    '已排程': 5,
    '已暫停': 6,
    '未完成': 6,
    '封鎖/解析失敗': 7,
    '網址錯誤': 8,
    '未偵測到日語語音': 9,
    '已下載': 9,
    '已取消': 10,
}

_SUBTITLE_STATE_BY_STAGE = {
    'queued': '字幕準備中',
    'runtime': '字幕準備中',
    'model': '字幕準備中',
    'translation_model': '字幕模型準備中',
    'audio': '字幕準備中',
    'transcribe_ja': '字幕辨識中',
    'translate_en': '字幕翻譯中',
    'translate_zh': '字幕翻譯中',
}


def _visible_window(items, cap):
    if cap <= 0:
        return []
    # Stable within each priority, like the queue itself. A long history
    # never needs more than cap candidates of any one priority.
    buckets = [[] for _ in range(max(_STATE_PRIORITY.values()) + 1)]
    for item in items:
        rank = _STATE_PRIORITY.get(item.state, 8)
        bucket = buckets[rank]
        if len(bucket) < cap:
            bucket.append(item)
            if rank == 0 and len(bucket) == cap:
                return bucket
    return list(islice(chain.from_iterable(buckets), cap))


def _virtual_range(top, view_h, row_h, count, top_pad=0.0, overscan=0):
    """Index range of fixed-height rows intersecting a scroll viewport.

    ``top`` and ``view_h`` are content pixels, ``row_h`` is the scaled row
    slot, and ``top_pad`` is the scaled offset before the first slot. The range
    is clipped to ``[0, count)`` and padded by up to ``overscan`` rows.
    """
    if count <= 0 or row_h <= 0:
        return 0, 0
    view_h = max(1.0, float(view_h))
    first = int((float(top) - top_pad) // row_h) - overscan
    last = int((float(top) + view_h - top_pad) // row_h) + 1 + overscan
    first = max(0, min(first, count))
    last = max(first, min(last, count))
    return first, last


def _select_persist(items, cap):
    terminal = {'已下載', '未偵測到日語語音', '已取消', '網址錯誤'}
    resumable = [i for i in items if i.state not in terminal]
    terminal_items = [i for i in items if i.state in terminal]
    budget = max(0, cap - len(resumable))
    kept_terminal = terminal_items[-budget:] if budget > 0 else []
    keep_ids = {id(i) for i in resumable} | {id(i) for i in kept_terminal}
    return [i for i in items if id(i) in keep_ids]


def _download_row_action(item):
    """Return the primary action exposed by a download-row button."""
    if item.state in ACTIVE_STATES or item.state in QUEUED_STATES:
        return 'pause'
    if item.state == '已暫停':
        return 'resume'
    if (item.state in {'未完成', '封鎖/解析失敗', '已取消'} or
            (item.state == '已下載' and bool(item.error))):
        return 'retry'
    return ''


# ── Download Manager ────────────────────────────────────────────────
def available_prefix(item):
    if item and item.state in ('未完成', '封鎖/解析失敗', '網址錯誤'):
        return getattr(item, 'partial_prefix', None)
    return None


class DownloadItem:
    __slots__ = (
        'url', 'name', 'state', 'progress', 'speed', 'error', 'dest',
        'source_subtitle_evidence', 'local', 'auto_requeues',
        'job_id', 'site', 'resolution', 'filename_template', 'thumbnail',
        'eta', 'error_code', 'retry_count', 'next_retry_at',
        'not_before', 'created_at', 'updated_at', 'partial_prefix', 'saved_prefix',
    )

    def __init__(
            self, url: str, name: str = '', state: str = '', dest: str = '',
            source_subtitle_evidence=(), local: bool = False,
            job_id: str = '', site: str = '', resolution: str = '',
            filename_template: str = '', thumbnail: str = '',
            not_before: float = 0, created_at: float = 0):
        self.url = url
        self.name = name or url.rstrip('/').split('/')[-1]
        self.state = state
        self.progress = 0
        self.partial_prefix = self.saved_prefix = None
        self.speed = ''
        self.error = ''
        self.dest = dest or ''
        self.auto_requeues = 0
        candidate_job_id = str(job_id or '').strip()
        self.job_id = (
            candidate_job_id
            if re.fullmatch(r'[A-Za-z0-9_-]{1,80}', candidate_job_id)
            else uuid.uuid4().hex)
        self.site = str(site or site_name(url))[:80]
        candidate_resolution = str(
            resolution or config.get_resolution_pref()).strip().lower()
        self.resolution = (
            candidate_resolution
            if candidate_resolution in config.VALID_RESOLUTION_PREFS
            else config.get_resolution_pref())
        self.filename_template = config.normalize_filename_template(
            filename_template or config.get_filename_template())
        self.thumbnail = str(thumbnail or '')[:2048]
        self.eta = ''
        self.error_code = ''
        self.retry_count = 0
        self.next_retry_at = 0.0
        self.not_before = max(0.0, float(not_before or 0))
        self.created_at = float(created_at or time.time())
        self.updated_at = self.created_at
        self.source_subtitle_evidence = trusted_chinese_subtitle_evidence({
            'url': url,
            '_source_subtitle_evidence': source_subtitle_evidence,
        })
        # An existing local video queued for subtitles only: never
        # downloaded, requeued or persisted.
        self.local = local


class _DownloadTask:
    """One URL moving through the download and optional subtitle queues."""

    __slots__ = (
        'url', 'dest', 'epoch', 'job', 'subtitle_mode',
        'source_subtitle_evidence', 'cancelled',
        'download_started', 'slow_requeue_checked', 'prev_total',
        'transfer_complete', 'transferred_bytes', 'window_bytes',
        'window_started', 'last_done', 'monitor_stop', 'monitor_thread',
        'monitor_unit',
        'resolution', 'filename_template', 'retry_count', 'not_before',
        'pause_requested',
    )

    def __init__(
            self, url: str, dest: str, epoch: int,
            source_subtitle_evidence=(), resolution: str = '',
            filename_template: str = '', retry_count: int = 0,
            not_before: float = 0):
        self.url = url
        self.dest = dest
        self.epoch = epoch
        self.job = None
        self.subtitle_mode = 'none'
        self.source_subtitle_evidence = (
            normalize_source_subtitle_evidence(
                source_subtitle_evidence))
        self.cancelled = threading.Event()
        self.download_started = None
        self.slow_requeue_checked = False
        self.prev_total = None
        self.transfer_complete = False
        self.transferred_bytes = 0.0
        self.window_bytes = 0.0
        self.window_started = None
        self.last_done = 0
        self.monitor_stop = threading.Event()
        self.monitor_thread = None
        self.monitor_unit = None
        self.resolution = str(resolution or '')
        self.filename_template = str(filename_template or '')
        self.retry_count = max(0, int(retry_count or 0))
        self.not_before = max(0.0, float(not_before or 0))
        self.pause_requested = False


class _LocalSubtitleJob:
    """Job stand-in that lets an existing local video reuse _run_subtitle."""
    __slots__ = ('_path', '_cancel_job')

    def __init__(self, path: str):
        self._path = path
        self._cancel_job = False

    def _get_video_savename(self) -> str:
        return self._path


class DownloadManager:
    """Thread-safe manager with separate download and subtitle queues."""

    def __init__(self, on_update=None, max_concurrent: int = DEFAULT_CONCURRENT,
                 subtitle_mode_getter=None, slow_requeue_kbps_getter=None,
                 auto_retry_count_getter=None):
        self._on_update = on_update
        self._subtitle_mode_getter = subtitle_mode_getter or config.get_subtitle_pref
        self._slow_requeue_kbps_getter = (
            slow_requeue_kbps_getter or config.get_slow_requeue_kbps)
        self._auto_retry_count_getter = (
            auto_retry_count_getter or config.get_auto_retry_count)
        self._pending: list[_DownloadTask] = []
        self._active: dict[str, _DownloadTask] = {}
        self._subtitle_pending: list[_DownloadTask] = []
        self._subtitle_active: dict[str, _DownloadTask] = {}
        self._items: dict[str, DownloadItem] = {}
        # Active tasks requested for restart stay registered until their old
        # worker reaches _complete_download().  Only then is the replacement
        # inserted at the front of the queue, preventing two workers from
        # touching the same temporary files at once.
        self._restart_pending: dict[
            str, tuple[_DownloadTask, str, threading.Event]] = {}
        # RLock: enqueue() and cancel_all() call _set_state() while holding
        # the lock — a plain Lock would deadlock the caller (often the main
        # GUI thread, freezing the app).
        self._lock = threading.RLock()
        self._max_concurrent = max(
            1, min(int(max_concurrent), MAX_CONCURRENT))
        self._prep_sem = threading.Semaphore(1)
        self._cancel_epoch = 0
        self._schedule_timer = None
        self._schedule_deadline = 0.0
        self._saved_recovery_keys = {}

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    @max_concurrent.setter
    def max_concurrent(self, value: int):
        self._max_concurrent = max(1, min(value, MAX_CONCURRENT))
        for _ in range(self._max_concurrent):
            self._try_next()

    def add_item(
            self, url: str, name: str = '', state: str = '', dest: str = '',
            source_subtitle_evidence=(), *, resolution: str = '',
            filename_template: str = '', thumbnail: str = '',
            not_before: float = 0, job_id: str = '', site: str = '',
            created_at: float = 0):
        with self._lock:
            if url not in self._items:
                self._items[url] = DownloadItem(
                    url, name, state, dest, source_subtitle_evidence,
                    job_id=job_id, site=site, resolution=resolution,
                    filename_template=filename_template,
                    thumbnail=thumbnail, not_before=not_before,
                    created_at=created_at)
            else:
                item = self._items[url]
                before = (item.dest, item.resolution, item.filename_template)
                # Refresh stale/persisted labels from the card the user just
                # selected.  Older queue entries often contained only a code,
                # even though the current MissAV result has a useful title.
                if name:
                    item.name = name
                if dest:
                    item.dest = dest
                if resolution:
                    candidate = str(resolution).strip().lower()
                    if candidate in config.VALID_RESOLUTION_PREFS:
                        item.resolution = candidate
                if filename_template:
                    item.filename_template = config.normalize_filename_template(
                        filename_template)
                if thumbnail:
                    item.thumbnail = str(thumbnail)
                if not_before:
                    item.not_before = max(0.0, float(not_before))
                item.updated_at = time.time()
                if before != (item.dest, item.resolution, item.filename_template):
                    item.partial_prefix = item.saved_prefix = None
                evidence = set(item.source_subtitle_evidence)
                evidence.update(trusted_chinese_subtitle_evidence({
                    'url': url,
                    '_source_subtitle_evidence':
                        source_subtitle_evidence,
                }))
                item.source_subtitle_evidence = (
                    normalize_source_subtitle_evidence(evidence))
            return self._items[url]

    def contains(self, url: str) -> bool:
        with self._lock:
            return url in self._items

    def get_items(self) -> list[DownloadItem]:
        with self._lock:
            return list(self._items.values())

    def remove_item(self, url: str):
        with self._lock:
            self._items.pop(url, None)
            restart = self._restart_pending.pop(url, None)
            if restart is not None:
                restart[2].set()
            removed = [task for task in self._pending if task.url == url]
            self._pending = [task for task in self._pending if task.url != url]
            removed_subtitles = [
                task for task in self._subtitle_pending if task.url == url]
            self._subtitle_pending = [
                task for task in self._subtitle_pending if task.url != url]
            active = self._active.get(url)
            active_subtitle = self._subtitle_active.get(url)
            contexts = removed + removed_subtitles
            if active is not None:
                contexts.append(active)
            if active_subtitle is not None:
                contexts.append(active_subtitle)
            for task in contexts:
                task.cancelled.set()
            self._arm_schedule_locked()
        self._cancel_contexts(contexts)
        if removed_subtitles:
            self._try_next_subtitle()

    def restart(self, url: str, dest: str, automatic: bool = False,
                expected_task: _DownloadTask | None = None) -> bool:
        """Cancel one active video and safely put a fresh task first in line.

        `automatic` marks a self-triggered slow-download requeue; manual
        requeues (the default) reset the item's automatic-retry counter.
        """
        with self._lock:
            item = self._items.get(url)
            task = self._active.get(url)
            if item is None or task is None:
                return False

            if automatic:
                from uav_downloader.sites.base import speed_limiter
                # An asynchronous decision must never apply to a replacement
                # sharing the URL, nor to a transfer that has entered remux.
                if (task is not expected_task or
                        self._context_cancelled_locked(task) or
                        task.transfer_complete or task.monitor_stop.is_set() or
                        getattr(task.job, '_progress_unit', None) in (
                            'preparing', 'postprocess') or
                        item.state != '下載中' or
                        bool(getattr(task.job, '_storage_error', None)) or
                        speed_limiter.limit_bps > 0 or
                        not self._slow_requeue_kbps_getter()):
                    return False
                if url in self._restart_pending:
                    return False
                if item.auto_requeues >= SLOW_REQUEUE_MAX_ATTEMPTS:
                    return False
                item.auto_requeues += 1

            if not automatic:
                item.auto_requeues = 0

            restart_dest = dest or task.dest or item.dest
            existing = self._restart_pending.get(url)
            if existing is not None and existing[0] is task:
                self._restart_pending[url] = (
                    task, restart_dest, existing[2])
                return True

            item.dest = restart_dest
            cleanup_done = threading.Event()
            self._restart_pending[url] = (
                task, restart_dest, cleanup_done)
            task.cancelled.set()
            task.monitor_stop.set()
            self._set_state(url, '等待中', progress=0, error='')

        # Keep cleanup outside the manager lock.  The replacement is created
        # by _complete_download only after start_download() has returned.
        try:
            self._cancel_contexts([task], cleanup=True)
        finally:
            # The old worker can finish as soon as its cancel flag changes.
            # This gate also waits for temporary-file cleanup to finish before
            # a replacement is allowed to touch the same destination.
            cleanup_done.set()
        return True

    def enqueue(self, url: str, dest: str, not_before: float | None = None):
        start_task = None
        with self._lock:
            if self._url_inflight_locked(url):
                return False
            item = self._items.get(url)
            if item:
                if dest and item.dest and os.path.abspath(dest) != os.path.abspath(item.dest):
                    item.partial_prefix = item.saved_prefix = None
                item.dest = dest or item.dest
            else:
                self._items[url] = DownloadItem(url, dest=dest)
                item = self._items[url]
            item.auto_requeues = 0  # a fresh enqueue starts a new session
            item.retry_count = 0
            due = (
                item.not_before if not_before is None
                else max(0.0, float(not_before or 0)))
            if due <= time.time():
                due = 0.0
            item.not_before = due
            item.next_retry_at = 0.0
            task = _DownloadTask(
                url, dest, self._cancel_epoch,
                item.source_subtitle_evidence,
                resolution=item.resolution,
                filename_template=item.filename_template,
                not_before=due)
            if due:
                self._pending.append(task)
                self._set_state(url, '已排程', progress=0, error='')
                self._arm_schedule_locked()
            elif len(self._active) < self._max_concurrent:
                self._active[url] = task
                start_task = task
            else:
                self._pending.append(task)
                self._set_state(url, '等待中')
        if start_task is not None:
            self._start_download_thread(start_task)
        return True

    def pause(self, url: str) -> bool:
        """Pause one queued/active item while preserving resumable chunks."""
        contexts = []
        with self._lock:
            item = self._items.get(url)
            if item is None:
                return False
            pending = [task for task in self._pending if task.url == url]
            if pending:
                self._pending = [
                    task for task in self._pending if task.url != url]
                for task in pending:
                    task.pause_requested = True
                    task.cancelled.set()
                contexts.extend(pending)
            subtitle_pending = [
                task for task in self._subtitle_pending if task.url == url]
            if subtitle_pending:
                self._subtitle_pending = [
                    task for task in self._subtitle_pending
                    if task.url != url]
                for task in subtitle_pending:
                    task.pause_requested = True
                    task.cancelled.set()
                contexts.extend(subtitle_pending)
            active = self._active.get(url)
            if active is not None:
                active.pause_requested = True
                active.cancelled.set()
                active.monitor_stop.set()
                contexts.append(active)
            subtitle = self._subtitle_active.get(url)
            if subtitle is not None:
                subtitle.pause_requested = True
                subtitle.cancelled.set()
                contexts.append(subtitle)
            if not contexts:
                if item.state in {'已下載', '未偵測到日語語音'}:
                    return False
                self._set_state(url, '已暫停', error='')
                return True
            self._set_state(url, '已暫停', error='')
            self._arm_schedule_locked()
        self._cancel_contexts(contexts, cleanup=False)
        self._try_next()
        return True

    def resume(self, url: str, dest: str = '') -> bool:
        with self._lock:
            item = self._items.get(url)
            if item is None or item.state not in {'已暫停', '已取消'}:
                return False
            item.not_before = 0.0
            local = item.local
            item_dest = item.dest
        if local:
            return self.enqueue_local_subtitles(
                url, normalize_subtitle_mode(self._subtitle_mode_getter()))
        return bool(self.enqueue(url, dest or item_dest))

    def pause_all(self) -> int:
        with self._lock:
            urls = [
                item.url for item in self._items.values()
                if item.state in ACTIVE_STATES or item.state in QUEUED_STATES
            ]
        return sum(1 for url in urls if self.pause(url))

    def _arm_schedule_locked(self):
        deadlines = [
            task.not_before for task in self._pending
            if task.not_before > time.time() and not task.cancelled.is_set()
        ]
        deadline = min(deadlines) if deadlines else 0.0
        if self._schedule_timer is not None:
            if deadline and abs(deadline - self._schedule_deadline) < 0.5:
                return
            self._schedule_timer.cancel()
            self._schedule_timer = None
            self._schedule_deadline = 0.0
        if not deadline:
            return

        def _wake():
            with self._lock:
                self._schedule_timer = None
                self._schedule_deadline = 0.0
            for _ in range(self._max_concurrent):
                self._try_next()

        self._schedule_deadline = deadline
        self._schedule_timer = threading.Timer(
            max(0.05, deadline - time.time()), _wake)
        self._schedule_timer.daemon = True
        self._schedule_timer.start()

    def enqueue_local_subtitles(self, path: str, mode: str) -> bool:
        """Queue an existing local video for subtitle generation only."""
        mode = normalize_subtitle_mode(mode)
        if mode == 'none':
            return False
        abs_path = os.path.abspath(path)
        if not os.path.isfile(abs_path):
            return False
        with self._lock:
            if self._url_inflight_locked(abs_path):
                return False
            item = self._items.get(abs_path)
            if item is None:
                item = DownloadItem(
                    abs_path, name=os.path.basename(abs_path),
                    dest=os.path.dirname(abs_path), local=True)
                self._items[abs_path] = item
            else:
                item.local = True
            task = _DownloadTask(abs_path, item.dest, self._cancel_epoch)
            task.subtitle_mode = mode
            task.job = _LocalSubtitleJob(abs_path)
            self._subtitle_pending.append(task)
            self._set_state(abs_path, '字幕準備中', progress=0)
        self._try_next_subtitle()
        return True

    def cancel_all(self, cleanup: bool = True):
        with self._lock:
            self._cancel_epoch += 1
            if self._schedule_timer is not None:
                self._schedule_timer.cancel()
                self._schedule_timer = None
                self._schedule_deadline = 0.0
            for _task, _dest, cleanup_done in self._restart_pending.values():
                cleanup_done.set()
            self._restart_pending.clear()
            pending = list(self._pending)
            pending_subtitles = list(self._subtitle_pending)
            self._pending.clear()
            self._subtitle_pending.clear()
            active = list(self._active.values())
            active_subtitles = list(self._subtitle_active.values())
            contexts = pending + pending_subtitles + active + active_subtitles
            for task in contexts:
                task.cancelled.set()
                self._set_state(task.url, '已取消')
        self._cancel_contexts(contexts, cleanup=cleanup)

    def clear_all(self):
        self.cancel_all()
        with self._lock:
            self._items.clear()

    def _run(self, url: str, dest: str, epoch: int | None = None):
        """Compatibility entry point used by focused tests and older callers."""
        with self._lock:
            task = self._active.get(url)
            if task is None:
                item = self._items.get(url)
                task = _DownloadTask(
                    url, dest, self._cancel_epoch if epoch is None else epoch,
                    (
                        item.source_subtitle_evidence
                        if item is not None else ()))
                self._active[url] = task
        self._run_download(task)

    def _run_download(self, task: _DownloadTask):
        url = task.url
        receipts = None
        self._set_context_state(task, '準備中')
        try:
            self._prep_sem.acquire()
            try:
                if self._context_cancelled(task):
                    self._complete_download(task, '已取消')
                    return
                try:
                    job = M3U8Sites.CreateSite(
                        url, task.dest,
                        resolution=task.resolution,
                        filename_template=task.filename_template)
                except TypeError as exc:
                    # Preserve compatibility with third-party site factories
                    # that still implement the v2 positional signature.
                    if 'unexpected keyword argument' not in str(exc):
                        raise
                    job = M3U8Sites.CreateSite(url, task.dest)
                if (
                        job is not None
                        and hasattr(job, 'add_source_subtitle_evidence')):
                    job.add_source_subtitle_evidence(
                        task.source_subtitle_evidence)
                with self._lock:
                    if self._active.get(url) is task:
                        task.job = job
            finally:
                self._prep_sem.release()
            if self._context_cancelled(task):
                if job is not None:
                    try:
                        job._cancel_job = True
                    except Exception:
                        pass
                self._complete_download(task, '已取消')
                return
            if not job:
                self._complete_download(task, '網址錯誤')
                return
            if not job.is_url_vaildate():
                err = getattr(job, '_last_error', None)
                if isinstance(err, StorageWriteError):
                    raise err  # Preserve the storage-halt path, never retry I/O.
                if isinstance(err, MirrorsBlockedError):
                    error = ERR_BLOCKED
                else:
                    error = str(err) if err else T('parse_failed_short')
                if err is not None and self._schedule_transient_retry(task, error):
                    return
                self._complete_download(
                    task, '封鎖/解析失敗', error=error)
                return
            if self._context_cancelled(task):
                try:
                    job._cancel_job = True
                except Exception:
                    pass
                self._complete_download(task, '已取消')
                return
            name = job.target_name() or ''
            self._set_context_state(task, '下載中', name=name)
            job._progress_callback = (
                lambda d, t, s: self._on_context_progress(task, d, t, s))
            if self._context_cancelled(task):
                try:
                    job._cancel_job = True
                except Exception:
                    pass
                self._complete_download(task, '已取消')
                return
            self._start_slow_monitor(task)
            if isinstance(job, SiteMissAV):
                receipts = Receipts()
                job._partial_segment_written = receipts.record
            ok = job.start_download()
            task.monitor_stop.set()
            if ok is False and not job._cancel_job:
                raise Exception(T('parse_failed_short'))
            if job._cancel_job or self._context_cancelled(task):
                self._complete_download(task, '已取消')
                return
            mode = normalize_subtitle_mode(self._subtitle_mode_getter())
            if mode != 'none':
                if self._queue_subtitle(task, mode):
                    return
                if self._context_cancelled(task):
                    self._complete_download(task, '已取消')
                    return
            self._complete_download(task, '已下載', progress=100)
        except Exception as exc:
            print(f'[下載失敗] {url}\n  {exc}', flush=True)
            if isinstance(exc, DownloadIncompleteError) and receipts is not None:
                plan = receipts.plan(job._temp_folder, job._get_video_savename(), len(job._tsList))
                with self._lock:
                    item = self._items.get(url)
                    if item and not self._context_cancelled_locked(task):
                        # A retry may only request a missing tail and hence have
                        # no *new* prefix. The previous receipt remains safe:
                        # every byte is verified again at export.
                        old = item.partial_prefix
                        if plan is not None and not (
                                old and plan.cache == old.cache and plan.target == old.target
                                and plan.total == old.total and len(plan.hashes) < len(old.hashes)
                                and old.hashes[:len(plan.hashes)] == plan.hashes):
                            item.partial_prefix = plan
            # A failed retry does not invalidate earlier verified media. Export
            # rehashes every segment before FFmpeg ever sees it.
            if isinstance(exc, StorageWriteError):
                # No automatic queue advance or cleanup writes on a device
                # that has just failed. The user must explicitly retry.
                self.cancel_all(cleanup=False)
                self._complete_download(task, '已取消')
                with self._lock:
                    self._set_state(url, '未完成', error=str(exc))
                return
            if self._context_cancelled(task):
                self._complete_download(task, '已取消')
            elif isinstance(exc, MirrorsBlockedError):
                if not self._schedule_transient_retry(task, ERR_BLOCKED):
                    self._complete_download(
                        task, '封鎖/解析失敗', error=ERR_BLOCKED)
            else:
                if not self._schedule_transient_retry(task, str(exc)):
                    self._complete_download(task, '未完成', error=str(exc))
        finally:
            task.monitor_stop.set()

    def _try_next(self):
        task = None
        with self._lock:
            candidates = len(self._pending)
            while (candidates > 0 and self._pending and
                   len(self._active) < self._max_concurrent):
                candidates -= 1
                candidate = self._pending.pop(0)
                if (candidate.cancelled.is_set() or
                        candidate.epoch != self._cancel_epoch):
                    candidate.cancelled.set()
                    self._set_state(candidate.url, '已取消')
                    continue
                if candidate.not_before > time.time():
                    self._pending.append(candidate)
                    continue
                self._active[candidate.url] = candidate
                candidate.not_before = 0.0
                item = self._items.get(candidate.url)
                if item is not None:
                    item.not_before = 0.0
                    item.next_retry_at = 0.0
                task = candidate
                break
            self._arm_schedule_locked()
        if task is not None:
            self._start_download_thread(task)

    def _schedule_transient_retry(self, task: _DownloadTask, error: str) -> bool:
        problem = classify_download_problem(error, '未完成')
        with self._lock:
            item = self._items.get(task.url)
            retry_limit = max(0, int(self._auto_retry_count_getter()))
            if (not problem.retryable or item is None or
                    self._active.get(task.url) is not task or
                    task.retry_count >= retry_limit or
                    self._context_cancelled_locked(task)):
                return False
            self._active.pop(task.url, None)
            retry_count = task.retry_count + 1
            delay = min(60.0, float(2 ** retry_count))
            due = time.time() + delay
            item.retry_count = retry_count
            item.next_retry_at = due
            item.not_before = due
            replacement = _DownloadTask(
                task.url, task.dest, self._cancel_epoch,
                item.source_subtitle_evidence,
                resolution=item.resolution,
                filename_template=item.filename_template,
                retry_count=retry_count, not_before=due)
            self._pending.append(replacement)
            self._set_state(
                task.url, '等待重試', progress=0, error=error)
            self._arm_schedule_locked()
        self._try_next()
        return True

    def _queue_subtitle(self, task: _DownloadTask, mode: str) -> bool:
        with self._lock:
            if (self._active.get(task.url) is not task or
                    self._context_cancelled_locked(task)):
                return False
            task.subtitle_mode = mode
            task.monitor_stop.set()
            self._active.pop(task.url, None)
            self._subtitle_pending.append(task)
            self._set_state(task.url, '字幕準備中', progress=0)
        # The video download slot is free before any subtitle work starts.
        self._try_next()
        self._try_next_subtitle()
        return True

    def _try_next_subtitle(self):
        task = None
        with self._lock:
            if self._subtitle_active:
                return
            while self._subtitle_pending:
                candidate = self._subtitle_pending.pop(0)
                if (candidate.cancelled.is_set() or
                        candidate.epoch != self._cancel_epoch):
                    candidate.cancelled.set()
                    self._set_state(candidate.url, '已取消')
                    continue
                self._subtitle_active[candidate.url] = candidate
                task = candidate
                break
        if task is not None:
            threading.Thread(
                target=self._run_subtitle, args=(task,), daemon=True).start()

    def _run_subtitle(self, task: _DownloadTask):
        job = task.job
        warning = ''
        completion_state = '已下載'

        def _subtitle_progress(stage, percent):
            state = _SUBTITLE_STATE_BY_STAGE.get(stage)
            if state:
                self._set_context_state(
                    task, state,
                    progress=percent if percent is not None else -1)

        try:
            if self._context_cancelled(task):
                raise SubtitleCancelled()
            evidence = set(task.source_subtitle_evidence)
            evidence_getter = getattr(
                job, 'source_subtitle_evidence', None)
            if callable(evidence_getter):
                evidence.update(normalize_source_subtitle_evidence(
                    evidence_getter()))
            evidence = normalize_source_subtitle_evidence(evidence)
            subtitle_kwargs = {
                'progress_callback': _subtitle_progress,
                'cancel_check': lambda: (
                    self._context_cancelled(task) or bool(job._cancel_job)),
            }
            if evidence:
                subtitle_kwargs['source_subtitle_evidence'] = evidence
            subtitle_result = generate_subtitles(
                job._get_video_savename(), task.subtitle_mode,
                **subtitle_kwargs)
            if (
                    subtitle_result.satisfied_by_source
                    and not subtitle_result.files):
                completion_state = '已下載'
                print(T('subtitle_source_chinese_skip'), flush=True)
            elif subtitle_result.no_speech:
                completion_state = '未偵測到日語語音'
            elif (
                    not subtitle_result.files
                    and not subtitle_result.satisfied_by_source):
                completion_state = '未完成'
                warning = T(
                    'subtitle_failed', error=T('subtitle_empty_result'))
        except SubtitleCancelled:
            task.cancelled.set()
        except StorageWriteError as exc:
            self.cancel_all(cleanup=False)
            self._complete_subtitle(task, '已取消')
            with self._lock:
                self._set_state(task.url, '未完成', error=str(exc))
            return
        except Exception as exc:
            warning = T(
                'subtitle_failed',
                error=translation_failure_message(exc))

        if (task.cancelled.is_set() or self._context_cancelled(task) or
                bool(getattr(job, '_cancel_job', False))):
            self._complete_subtitle(task, '已取消')
        else:
            self._complete_subtitle(
                task, completion_state, progress=100,
                error=warning if warning else None)

    def _start_download_thread(self, task: _DownloadTask):
        threading.Thread(
            target=self._run_download, args=(task,), daemon=True).start()

    def _url_inflight_locked(self, url: str) -> bool:
        return (
            url in self._active
            or url in self._subtitle_active
            or any(task.url == url for task in self._pending)
            or any(task.url == url for task in self._subtitle_pending)
        )

    def _context_inflight_locked(self, task: _DownloadTask) -> bool:
        return (
            self._active.get(task.url) is task
            or self._subtitle_active.get(task.url) is task
            or any(candidate is task for candidate in self._pending)
            or any(candidate is task for candidate in self._subtitle_pending)
        )

    def _context_cancelled_locked(self, task: _DownloadTask) -> bool:
        return (
            task.cancelled.is_set()
            or task.epoch != self._cancel_epoch
            or not self._context_inflight_locked(task)
        )

    def _context_cancelled(self, task: _DownloadTask) -> bool:
        with self._lock:
            return self._context_cancelled_locked(task)

    def _set_context_state(self, task: _DownloadTask, state: str,
                           name: str = '', progress: int = -1, error=None):
        with self._lock:
            if self._context_cancelled_locked(task):
                return
            self._set_state(
                task.url, state, name=name, progress=progress, error=error)

    def _complete_download(self, task: _DownloadTask, state: str,
                           progress: int = -1, error=None):
        task.monitor_stop.set()
        with self._lock:
            restart = self._restart_pending.get(task.url)
            cleanup_done = (
                restart[2]
                if restart is not None and restart[0] is task
                else None)
        if cleanup_done is not None:
            cleanup_done.wait()

        with self._lock:
            if self._active.get(task.url) is not task:
                return
            restart = self._restart_pending.get(task.url)
            restart_requested = (
                restart is not None
                and restart[0] is task
                and task.epoch == self._cancel_epoch
                and task.url in self._items)
            context_cancelled = self._context_cancelled_locked(task)
            self._active.pop(task.url, None)
            if restart_requested:
                self._restart_pending.pop(task.url, None)
                item = self._items[task.url]
                replacement = _DownloadTask(
                    task.url, restart[1], self._cancel_epoch,
                    item.source_subtitle_evidence,
                    resolution=item.resolution,
                    filename_template=item.filename_template)
                self._pending.insert(0, replacement)
                self._set_state(
                    task.url, '等待中', progress=0, error='')
            else:
                self._restart_pending.pop(task.url, None)
                if task.pause_requested:
                    state, progress, error = '已暫停', -1, ''
                if context_cancelled and state != '已取消':
                    if not task.pause_requested:
                        state, progress, error = '已取消', -1, None
                self._set_state(
                    task.url, state, progress=progress, error=error)
        self._try_next()

    def _complete_subtitle(self, task: _DownloadTask, state: str,
                           progress: int = -1, error=None):
        with self._lock:
            if self._subtitle_active.get(task.url) is not task:
                return
            if task.pause_requested:
                state, progress, error = '已暫停', -1, ''
            elif self._context_cancelled_locked(task) and state != '已取消':
                state, progress, error = '已取消', -1, None
            self._set_state(
                task.url, state, progress=progress, error=error)
            self._subtitle_active.pop(task.url, None)
        self._try_next_subtitle()

    @staticmethod
    def _cancel_contexts(contexts, cleanup: bool = True):
        seen = set()
        for task in contexts:
            if id(task) in seen:
                continue
            seen.add(id(task))
            task.cancelled.set()
            task.monitor_stop.set()
            job = task.job
            if not job or not hasattr(job, 'cancel_download'):
                continue
            try:
                job.cancel_download(cleanup=cleanup)
            except TypeError:
                try:
                    job.cancel_download()
                except Exception:
                    pass
            except Exception:
                pass

    def _set_state(self, url: str, state: str, name: str = '', progress: int = -1, error=None):
        with self._lock:
            item = self._items.get(url)
            if item:
                item.state = state
                if name:
                    item.name = name
                if progress >= 0:
                    item.progress = progress
                if error is not None:
                    item.error = error
                    item.error_code = classify_download_problem(
                        error, state).code
                elif state not in ('未完成', '封鎖/解析失敗'):
                    item.error = ''
                    item.error_code = ''
                if state != '下載中':
                    item.speed = ''
                    item.eta = ''
                if state in DONE_STATES:
                    item.partial_prefix = item.saved_prefix = None
                    item.retry_count = 0
                    item.next_retry_at = 0.0
                item.updated_at = time.time()

    def _on_progress(self, url: str, done: int, total: int, speed_bps: float):
        if total <= 0:
            return
        pct = int(done * 100 / total)
        spd = (f'{speed_bps / 1024:.0f} KB/s' if speed_bps < 1024 * 1024
               else f'{speed_bps / 1024 / 1024:.1f} MB/s')
        with self._lock:
            item = self._items.get(url)
            if item:
                item.progress = pct
                item.speed = spd

    def _on_context_progress(self, task: _DownloadTask, done: int,
                             total: int, speed_bps: float):
        with self._lock:
            if (self._active.get(task.url) is not task or
                    self._context_cancelled_locked(task)):
                return
            self._on_progress(task.url, done, total, speed_bps)
            now = time.monotonic()
            if task.download_started is None:
                task.download_started = now
                task.window_started = now
            source_changed = task.prev_total is not None and (
                    total != task.prev_total or done < task.last_done)
            if source_changed:
                # HLS -> direct MP4/source fallback starts a fresh byte window.
                task.download_started = now
                task.window_started = now
                task.window_bytes = 0.0
                task.transferred_bytes = 0.0
                task.slow_requeue_checked = False
            task.prev_total = total
            task.last_done = done
            task.transfer_complete = total > 0 and done >= total
            item = self._items.get(task.url)
            transferred = done - getattr(task.job, '_cached_at_start', 0)
            if (item is not None and transferred > 0 and total > done and
                    task.download_started is not None):
                elapsed = max(0.0, now - task.download_started)
                item.eta = format_eta(elapsed * (total - done) / transferred)
            elif item is not None and total > 0 and done >= total:
                item.eta = ''
            job = task.job
            if getattr(job, '_progress_unit', None) == 'bytes':
                task.transferred_bytes = float(done)
            elif hasattr(job, '_bytes_downloaded'):
                task.transferred_bytes = float(job._bytes_downloaded)
            else:
                # Compatibility for custom download jobs with only an average
                # speed callback. Production HLS/direct jobs use exact bytes.
                task.transferred_bytes = max(
                    task.transferred_bytes,
                    speed_bps * max(0.0, now - task.download_started))
            if source_changed:
                task.window_bytes = task.transferred_bytes
            should_restart = self._check_slow_requeue_locked(task, now)
        if should_restart:
            # Never restart/cancel synchronously here: this callback runs
            # inside the crawler's own worker pool (for HLS, its segment
            # ThreadPoolExecutor), and restart() waits on that same pool's
            # cleanup — a synchronous call would deadlock it.
            threading.Thread(
                target=self._restart_slow_download, args=(task,),
                daemon=True).start()

    def _restart_slow_download(self, task: _DownloadTask) -> bool:
        accepted = self.restart(task.url, task.dest, automatic=True,
                                expected_task=task)
        if not accepted:
            with self._lock:
                # A user may switch the option off or apply a speed cap
                # between decision and cancellation. Keep monitoring this
                # transfer if that decision was superseded.
                if not self._context_cancelled_locked(task):
                    task.slow_requeue_checked = False
        return accepted

    def _start_slow_monitor(self, task: _DownloadTask):
        with self._lock:
            if self._context_cancelled_locked(task):
                return
            now = time.monotonic()
            task.download_started = task.window_started = now
            task.monitor_unit = getattr(task.job, '_progress_unit', None)
            task.monitor_thread = threading.Thread(
                target=self._monitor_slow_download, args=(task,),
                name='uav-slow-download-monitor', daemon=True)
            task.monitor_thread.start()

    def _monitor_slow_download(self, task: _DownloadTask):
        # One bounded watcher per active transfer; no manager-wide thread that
        # could keep a discarded manager alive. Completion/cancel wakes it.
        while not task.monitor_stop.wait(1.0):
            with self._lock:
                if (self._active.get(task.url) is not task or
                        self._context_cancelled_locked(task)):
                    return
                should_restart = self._check_slow_requeue_locked(
                    task, time.monotonic())
            if should_restart:
                if self._restart_slow_download(task):
                    return

    def _check_slow_requeue_locked(self, task: _DownloadTask,
                                   now: float) -> bool:
        """Evaluate successive 60-second byte windows, including no progress.

        Called under the manager lock. Callers restart outside it. The
        decision is advisory; restart rechecks identity and completion.
        """
        item = self._items.get(task.url)
        if (self._active.get(task.url) is not task or
                self._context_cancelled_locked(task) or item is None or
                item.state != '下載中' or task.transfer_complete or
                task.monitor_stop.is_set() or task.slow_requeue_checked or
                bool(getattr(task.job, '_storage_error', None))):
            return False
        unit = getattr(task.job, '_progress_unit', None)
        if unit in ('preparing', 'postprocess'):
            task.monitor_unit = unit
            task.window_started = task.download_started = None
            return False
        if unit in ('segments', 'bytes') and unit != task.monitor_unit:
            task.monitor_unit = unit
            task.window_started = task.download_started = now
            task.window_bytes = task.transferred_bytes
            return False
        if task.window_started is None:
            task.window_started = task.download_started
        if task.window_started is None:
            return False
        elapsed = now - task.window_started
        if elapsed < SLOW_REQUEUE_GRACE_SECONDS:
            return False
        speed_bps = max(
            0.0, task.transferred_bytes - task.window_bytes) / elapsed
        task.window_started = now
        task.window_bytes = task.transferred_bytes
        threshold_kbps = self._slow_requeue_kbps_getter()
        if not threshold_kbps:
            return False
        from uav_downloader.sites.base import speed_limiter
        if speed_limiter.limit_bps > 0:
            return False
        if speed_bps >= threshold_kbps * 1024:
            return False

        if item.auto_requeues < SLOW_REQUEUE_MAX_ATTEMPTS:
            task.slow_requeue_checked = True
            print(
                f'[慢速自動重排] {task.url} 速度 {speed_bps / 1024:.0f} KB/s '
                f'低於門檻 {threshold_kbps} KB/s，第 {item.auto_requeues + 1}/'
                f'{SLOW_REQUEUE_MAX_ATTEMPTS} 次自動重新排隊', flush=True)
            return True
        print(
            f'[慢速自動重排] {task.url} 已自動重試 {SLOW_REQUEUE_MAX_ATTEMPTS} '
            '次仍低速，停止自動重試並繼續下載', flush=True)
        item.error = T('slow_requeue_exhausted', n=SLOW_REQUEUE_MAX_ATTEMPTS)
        return False

    def save_csv(self, path: str):
        with self._lock:
            items = list(self._items.values())
        # Local subtitle-only rows hold file paths, not URLs: never reload them
        # as downloads.
        items = [item for item in items if not item.local]
        # Python 3.7+ dict insertion order is used as the recency proxy for
        # capped terminal history; resumable items are never dropped.
        items = _select_persist(items, MAX_PERSIST_ROWS)
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = path + '.tmp'
        keys = set()
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow([
                '狀態', '名稱', '進度', '速度', '網址', '目標',
                '字幕來源證據', '工作 ID', '網站', '解析度',
                '檔名範本', '縮圖', '錯誤', '錯誤代碼',
                '重試次數', '排程時間', '建立時間', '更新時間', '部分匯出驗證',
            ])
            for item in items:
                key = ''
                plan = item.partial_prefix
                if plan is not None:
                    identity = (os.path.abspath(path), receipt_binding(item))
                    saved = item.saved_prefix
                    if saved and saved[0] is plan and saved[1] == identity:
                        key = saved[2]
                    else:
                        key = store_prefix(path, item, plan)
                        item.saved_prefix = (plan, identity, key)
                    keys.add(key)
                w.writerow([item.state, item.name, f'{item.progress}%',
                            item.speed, item.url, item.dest,
                            '|'.join(item.source_subtitle_evidence),
                            item.job_id, item.site, item.resolution,
                            item.filename_template, item.thumbnail,
                            item.error, item.error_code, item.retry_count,
                            item.not_before, item.created_at,
                            item.updated_at, key])
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        queue = os.path.abspath(path)
        for key in self._saved_recovery_keys.get(queue, set()) - keys:
            discard_receipt(queue, key)
        self._saved_recovery_keys[queue] = keys

    def load_csv(self, path: str):
        try:
            if not os.path.exists(path):
                return
            with open(path, 'r', encoding='utf-8') as f:
                for idx, row in enumerate(csv.DictReader(f)):
                    if idx >= HARD_LOAD_LIMIT:
                        break
                    url = row.get('網址', '')
                    if url:
                        state = row.get('狀態', '')
                        if state in (
                                '下載中', '準備中', '等待中',
                                '等待重試', '已排程', '字幕準備中',
                                '字幕模型準備中', '字幕辨識中',
                                '字幕翻譯中'):
                            state = '未完成'
                        def _number(name, default=0.0):
                            try:
                                return float(row.get(name, default) or default)
                            except (TypeError, ValueError):
                                return float(default)
                        item = self.add_item(
                            url, row.get('名稱', ''), state,
                            row.get('目標', ''),
                            row.get('字幕來源證據', ''),
                            resolution=row.get('解析度', ''),
                            filename_template=row.get('檔名範本', ''),
                            thumbnail=row.get('縮圖', ''),
                            job_id=row.get('工作 ID', ''),
                            site=row.get('網站', ''),
                            created_at=_number('建立時間'))
                        progress = (row.get('進度', '') or '').rstrip('%')
                        try:
                            item.progress = int(float(progress))
                        except (TypeError, ValueError):
                            pass
                        item.speed = row.get('速度', '') or ''
                        item.error = row.get('錯誤', '') or ''
                        saved_code = row.get('錯誤代碼', '') or ''
                        # v3.8.3 used one code for refusals and transient gaps.
                        if saved_code == 'incomplete_segments':
                            if classify_download_problem(item.error, item.state).code == 'segment_access_denied':
                                saved_code = 'segment_access_denied'
                        item.error_code = (
                            storage_problem_code(item.error) or saved_code or
                            classify_download_problem(
                                item.error, item.state).code)
                        try:
                            item.retry_count = max(
                                0, int(row.get('重試次數', 0) or 0))
                        except (TypeError, ValueError):
                            item.retry_count = 0
                        item.updated_at = _number(
                            '更新時間', item.created_at)
                        key = row.get('部分匯出驗證', '')
                        if key and item.state not in DONE_STATES:
                            plan = restore_prefix(path, item, key, SiteMissAV.validate_url(url))
                            if plan is not None:
                                item.partial_prefix = plan
                                item.saved_prefix = (plan, (os.path.abspath(path), receipt_binding(item)), key)
                                self._saved_recovery_keys.setdefault(os.path.abspath(path), set()).add(key)
            # Keep load memory bounded after the safety read limit. Python 3.7+
            # dict insertion order is the recency proxy for terminal items.
            kept = _select_persist(self.get_items(), MAX_PERSIST_ROWS)
            keep_urls = {item.url for item in kept}
            with self._lock:
                for url in list(self._items.keys()):
                    if url not in keep_urls:
                        self._items.pop(url, None)
        except (OSError, UnicodeDecodeError, csv.Error):
            try:
                os.replace(path, path + '.bak')
            except Exception:
                pass

    @property
    def active_count(self) -> int:
        with self._lock:
            return len(self._active)

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._pending)

    @property
    def subtitle_active_count(self) -> int:
        with self._lock:
            return len(self._subtitle_active)

    @property
    def subtitle_pending_count(self) -> int:
        with self._lock:
            return len(self._subtitle_pending)


# ── Browse helper ────────────────────────────────────────────────────
def fetch_page_data(browser_cls, url: str, *, cancel_check=None) -> dict:
    """Fetch video list from a category/search URL. Returns dict with videos list."""
    try:
        videos = (browser_cls.fetch_page(url, cancel_check=cancel_check)
                  if browser_cls is HuangguoBrowser else browser_cls.fetch_page(url))
        return {'videos': videos}
    except (MirrorsBlockedError, concurrent.futures.CancelledError):
        raise
    except Exception as e:
        print(f'[瀏覽錯誤] {e}')
        return {'videos': [], 'error': str(e)}


# ── Thumbnail loader ────────────────────────────────────────────────
_thumb_session: Optional[requests.Session] = None
_thumb_lock = threading.Lock()
_thumb_cache: dict = {}   # url -> PIL.Image (raw, not CTkImage; Tk root needed)
_thumb_cache_lock = threading.Lock()   # guards _thumb_cache mutation across the 4 worker threads
_THUMB_SIZE = (300, 169)  # readable 16:9 cards at the default three-column layout


def _get_thumb_session() -> requests.Session:
    global _thumb_session
    if _thumb_session is None:
        with _thumb_lock:
            if _thumb_session is None:
                s = requests.Session()
                s.mount('http://', requests.adapters.HTTPAdapter(pool_connections=8,
                                                                 pool_maxsize=32))
                s.mount('https://', SharedSSLAdapter(pool_connections=8,
                                                     pool_maxsize=32))
                _thumb_session = s
    return _thumb_session


def _thumbnail_request_context(url: str, site_key: str = ''):
    """Build thumbnail headers and a domain-scoped SupJav clearance jar."""
    request_headers = dict(headers)
    cookies = None
    try:
        parsed = urlsplit(str(url or ''))
        host = (parsed.hostname or '').lower().rstrip('.')
    except (TypeError, ValueError):
        return request_headers, cookies

    trusted_supjav = (
        str(site_key or '').lower() == 'supjav'
        and parsed.scheme.lower() == 'https'
        and host in {'supjav.com', 'www.supjav.com', 'img.supjav.com'}
    )
    if not trusted_supjav:
        return request_headers, cookies

    request_headers['Referer'] = 'https://supjav.com/'
    override = config.get_cf_override('supjav.com') or {}
    if override.get('ua'):
        request_headers['User-Agent'] = override['ua']
    if override.get('cookie'):
        cookies = requests.cookies.RequestsCookieJar()
        cookies.set(
            'cf_clearance', override['cookie'], domain='.supjav.com',
            path='/', secure=True)
    return request_headers, cookies


def _fetch_thumbnail(url: str, site_key: str = '') -> Optional[Image.Image]:
    """Download and decode a thumbnail; cached per-URL."""
    if not url:
        return None
    cached = _thumb_cache.get(url)
    if cached is not None:
        return cached
    request_headers, cookies = _thumbnail_request_context(url, site_key)
    attempts = [(request_headers, cookies)]
    if request_headers != headers or cookies is not None:
        # A saved browser context can expire.  Match the listing fetcher's
        # behavior by trying one ordinary request before declaring failure.
        attempts.append((dict(headers), None))

    for attempt_headers, attempt_cookies in attempts:
        request_kwargs = {
            'headers': attempt_headers,
            'timeout': 12,
            **config.proxy_request_kwargs(),
        }
        if attempt_cookies is not None:
            request_kwargs['cookies'] = attempt_cookies
        response = None
        try:
            response = _get_thumb_session().get(url, **request_kwargs)
            if response.status_code != 200:
                continue
            img = Image.open(io.BytesIO(response.content)).convert('RGB')
            img.thumbnail(_THUMB_SIZE, Image.LANCZOS)
        except Exception:
            continue
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        with _thumb_cache_lock:
            _thumb_cache[url] = img
            # Limit cache growth — under the lock so a concurrent insert can't resize the
            # dict mid-iteration (RuntimeError: dictionary changed size during iteration).
            if len(_thumb_cache) > 200:
                for k in list(_thumb_cache.keys())[:40]:
                    _thumb_cache.pop(k, None)
        return img
    return None


# ── Main App ─────────────────────────────────────────────────────────
class ModernApp(ctk.CTk):
    def __init__(self, url: str = '', dest: str = 'download', lang: str = 'en'):
        super().__init__()
        self._is_closing = False
        self._startup_complete = False
        self._close_requested = False
        self._ui_callbacks = queue.SimpleQueue()
        self.protocol('WM_DELETE_WINDOW', self._on_close)

        get_shared_ssl_context()

        config.load_cf_overrides()
        self._lang_code_by_name = {name: code for code, name in LANGUAGES}
        self._lang_name_by_code = {code: name for code, name in LANGUAGES}
        self._theme_mode = config.get_theme()
        ctk.set_appearance_mode(self._theme_mode)
        ctk.set_default_color_theme('blue')

        stored = config.get_ui_lang()
        set_lang(stored or 'en')
        self._needs_lang_prompt = (stored is None)

        self.title(f"{APP_DISPLAY_NAMES['browse']} — {PRODUCT_NAME}")
        self.geometry('1280x820')
        self.minsize(980, 680)
        self.configure(fg_color=BG_DARK)

        self._dest = (
            config.get_download_directory()
            if dest == 'download' and config.get_download_directory()
            else dest)
        self._url_input = url
        self._rebuilding = False

        # Browse state
        self._site_key = 'JableTV'
        self._categories: list[dict] = []
        self._current_base_url = ''
        self._page = 1
        self._has_next = True
        self._videos: list[dict] = []
        self._selected_urls: set = set()
        # Keep the complete card metadata in insertion order.  A set alone
        # loses both the displayed title and the order in which pages were
        # selected, which made MissAV queues look unrelated to the grid.
        self._selected_videos: dict[str, dict] = {}
        self._selected_source_subtitle_evidence: dict[str, tuple[str, ...]] = {}
        self._select_all_running = False
        self._sidebar_expanded: dict[str, bool] = {}
        self._hanime_filter_state = {
            'query': '', 'genre': '', 'sort': '', 'date': '',
            'duration': '', 'tags': (),
        }
        self._hanime_filter_popup = None
        self._grid_gen: int = 0  # bumps on each page refresh so stale thumbs are dropped
        self._grid_columns = browse_columns_for_width(1280)
        self._resize_after_id = None
        self._page_req: int = 0
        self._build_gen: int = 0
        self._active_tab_idx: int = 0
        self._last_loaded_page: int = 1
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._card_widgets: dict = {}  # url -> {card, sel_btn}
        self._dl_rows: dict = {}   # url -> {row, state_lbl, name_lbl, pb, pct, spd, remove}
        # Only rows intersecting the download viewport are created; parked
        # rows are reused instead of destroyed. See _render_dl_viewport().
        self._dl_row_pool: dict = {}
        self._dl_virtual_items: list = []
        self._dl_hidden = 0
        self._dl_reset_scroll = False
        self._dl_layout_key = None
        self._dl_content_h = 0
        self._dl_view_top = 0.0
        self._dl_footer_sig = None
        self._dl_scroll_flush_id = None
        self._dl_sb_pending = None
        self._dl_filter = 'all'
        self._dl_query = ''
        self._dl_search_timer = None
        self._batch_was_busy = False
        self._batch_notified = True
        self._dl_empty_lbl = None
        self._dl_footer_lbl = None
        self._thumb_executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)
        self._speed_mbps = config.get_speed_limit_mbps()
        self._download_autosave_ticks = 0
        self._last_download_save_sig = None
        self._update_info = None
        self._update_checking = False
        self._update_installing = False
        self._update_prompt_shown = False
        self._update_status_text = ''
        self._update_status_color = TEXT_DIM
        self._update_badge = None
        self._update_status_lbl = None
        self._update_note_lbl = None
        self._update_check_btn = None
        self._update_now_btn = None

        # Download manager
        self._dlmgr = DownloadManager(
            max_concurrent=config.get_download_concurrency())
        if not os.path.exists(CSV_PATH):
            old_csv = os.path.join(os.getcwd(), 'JableTV.csv')
            if (os.path.exists(old_csv) and
                    os.path.abspath(old_csv) != os.path.abspath(CSV_PATH)):
                try:
                    os.makedirs(os.path.dirname(CSV_PATH), exist_ok=True)
                    shutil.copy2(old_csv, CSV_PATH)
                except Exception:
                    pass
        self._dlmgr.load_csv(CSV_PATH)

        from uav_downloader.sites.base import set_resolution_pref
        set_resolution_pref(config.get_resolution_pref())
        from uav_downloader.sites.base import speed_limiter
        speed_limiter.set_limit(self._speed_mbps)

        self._build_ui()
        self.bind('<Configure>', self._on_root_resize, add='+')
        self.protocol('WM_DELETE_WINDOW', self._on_close)
        self._startup_complete = True
        if self._close_requested:
            self._on_close()
            return
        self.after(30, self._drain_ui_callbacks)
        # Start periodic refresh for downloads
        self._refresh_downloads()
        # Start clipboard monitor (main-thread safe)
        self._clp_text = ''
        self._clipboard_poll()

        # Tk rejects worker-thread ``after`` calls before mainloop starts.  Defer
        # every worker that can complete quickly until the event loop is active.
        self.after_idle(self._start_initial_background_tasks)
        if self._needs_lang_prompt:
            self.after(250, self._first_run_language_prompt)

    def _start_initial_background_tasks(self):
        if self._is_closing:
            return
        self._start_update_check(manual=False)
        self._load_categories()

    def _ask_language_first_run(self):
        popup = None
        try:
            idx = 0 if ctk.get_appearance_mode() == 'Light' else 1
            def C(tok):                      # resolve a (light,dark) token to a single hex string
                return tok[idx] if isinstance(tok, (tuple, list)) else tok
            bg, card, fg, border, accent, cardh = (
                C(BG_DARK), C(BG_CARD), C(TEXT_PRI), C(BORDER_HOVER), C(ACCENT), C(BG_CARD_HOVER))

            popup = tk.Toplevel(self)
            popup.title(T('lang_picker_title'))
            popup.configure(bg=bg)
            popup.resizable(False, False)
            popup.transient(self)

            picker_font = 'Microsoft JhengHei'   # renders all 4 native scripts
            tk.Label(popup, text=T('lang_picker_title'), bg=bg, fg=fg,
                     font=(picker_font, 15, 'bold')).pack(padx=32, pady=(24, 14))

            def _choose(code='en'):
                config.set_ui_lang(code)
                if code != get_lang():
                    self._apply_language(code)
                try:
                    popup.destroy()
                except tk.TclError:
                    pass

            for code, name in LANGUAGES:
                tk.Button(popup, text=name, width=22,
                          bg=card, fg=fg, activebackground=accent, activeforeground='#ffffff',
                          relief='flat', bd=1, highlightbackground=border, highlightthickness=1,
                          padx=12, pady=9, font=(picker_font, 12), cursor='hand2',
                          command=lambda c=code: _choose(c)).pack(padx=32, pady=5)

            popup.protocol('WM_DELETE_WINDOW', lambda: _choose(get_lang() or 'en'))
            popup.update_idletasks()
            w = max(popup.winfo_reqwidth(), 320)
            h = max(popup.winfo_reqheight(), 280)
            x = max((self.winfo_screenwidth() - w) // 2, 0)
            y = max((self.winfo_screenheight() - h) // 3, 0)
            popup.geometry(f'{w}x{h}+{x}+{y}')
            # Force the picker visible (plain tk.Toplevel shows reliably in frozen builds)
            popup.deiconify()
            popup.lift()
            try:
                popup.attributes('-topmost', True)
                popup.after(300, lambda: popup.winfo_exists() and popup.attributes('-topmost', False))
            except tk.TclError:
                pass
            popup.update_idletasks()
            popup.focus_force()
        except Exception:
            if popup is not None:
                try:
                    popup.destroy()
                except tk.TclError:
                    pass
            try:
                config.set_ui_lang('en')
            except Exception:
                pass

    def _first_run_language_prompt(self):
        if self._is_closing:
            return
        try:
            self.deiconify()
            self.update_idletasks()
        except tk.TclError:
            pass
        self._ask_language_first_run()

    def _ui(self, fn, gen: int | None = None):
        if self._is_closing:
            return
        if gen is not None and gen != self._build_gen:
            return

        # No Tk calls from worker threads, even before mainloop or while
        # CustomTkinter processes a close event during its startup update.
        self._ui_callbacks.put((gen, fn))

    def _drain_ui_callbacks(self):
        for _ in range(64):
            if self._is_closing:
                return
            try:
                gen, fn = self._ui_callbacks.get_nowait()
            except queue.Empty:
                break
            if gen is not None and gen != self._build_gen:
                continue
            try:
                fn()
            except tk.TclError:
                pass
        try:
            if not self._is_closing:
                self.after(30, self._drain_ui_callbacks)
        except tk.TclError:
            pass

    def _short_update_note(self, info):
        notes = (info or {}).get('notes') or ''
        for line in notes.splitlines():
            line = line.strip()
            if line:
                return line[:180]
        return ''

    def _show_update_prompt(self, info):
        if self._is_closing or self._update_prompt_shown:
            return
        self._update_prompt_shown = True
        prompt = None
        try:
            prompt = ctk.CTkToplevel(self)
            prompt.title(T('update_prompt_title'))
            prompt.configure(fg_color=BG_CARD)
            prompt.resizable(False, False)
            prompt.transient(self)

            pos_width, pos_height = 420, 220
            self.update_idletasks()
            x = self.winfo_rootx() + max((self.winfo_width() - pos_width) // 2, 0)
            y = self.winfo_rooty() + 80
            x = max(min(x, self.winfo_screenwidth() - pos_width), 0)
            y = max(min(y, self.winfo_screenheight() - pos_height), 0)

            body = ctk.CTkFrame(prompt, fg_color=BG_CARD, corner_radius=0)
            body.pack(fill='both', expand=True, padx=22, pady=20)

            ctk.CTkLabel(
                body, text=T('update_prompt_title'),
                font=(ui_font(), 16, 'bold'), text_color=TEXT_PRI
            ).pack(anchor='w')

            tag = (info or {}).get('tag') or (info or {}).get('version')
            ctk.CTkLabel(
                body, text=T('update_available', version=tag),
                font=(ui_font(), 12), text_color=TEXT_SEC,
                wraplength=360, justify='left'
            ).pack(anchor='w', pady=(12, 0))

            note = self._short_update_note(info)
            if note:
                ctk.CTkLabel(
                    body, text=note, font=(ui_font(), 12),
                    text_color=TEXT_DIM, wraplength=360, justify='left'
                ).pack(anchor='w', pady=(8, 0))

            row = ctk.CTkFrame(body, fg_color='transparent')
            row.pack(fill='x', pady=(18, 0))

            def _close():
                try:
                    prompt.destroy()
                except tk.TclError:
                    pass

            def _install():
                _close()
                self._start_update_install()

            later_btn = ctk.CTkButton(
                row, text=T('update_prompt_later'), width=118, height=34,
                corner_radius=8, fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_PRI, command=_close)

            update_btn = ctk.CTkButton(
                row, text=T('update_now_btn'), width=118, height=34,
                corner_radius=8, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                text_color=('#FFFFFF', '#FFFFFF'), command=_install
            )
            update_btn.pack(side='right')
            later_btn.pack(side='right', padx=(0, 8))

            prompt.protocol('WM_DELETE_WINDOW', _close)
            prompt.bind('<Escape>', lambda _event: _close())
            prompt.update_idletasks()
            prompt.geometry(f'+{x}+{y}')
            prompt.deiconify()
            prompt.lift()
            prompt.focus_force()
            later_btn.focus_force()
        except Exception:
            if prompt is not None:
                try:
                    prompt.destroy()
                except tk.TclError:
                    pass

    def _set_update_status(self, text, color=None):
        self._update_status_text = text
        self._update_status_color = color or TEXT_DIM
        self._refresh_update_ui()

    def _refresh_update_ui(self):
        available = bool(self._update_info)
        status = self._update_status_text or T('update_idle')
        if self._update_status_lbl is not None:
            try:
                self._update_status_lbl.configure(
                    text=status, text_color=self._update_status_color)
            except tk.TclError:
                pass
        if self._update_note_lbl is not None:
            try:
                if available:
                    note = self._short_update_note(self._update_info)
                    tag = self._update_info.get('tag') or self._update_info.get('version')
                    text = T('update_available', version=tag)
                    if note:
                        text = f'{text}  {note}'
                    self._update_note_lbl.configure(text=text)
                else:
                    self._update_note_lbl.configure(text='')
            except tk.TclError:
                pass
        if self._update_check_btn is not None:
            try:
                self._update_check_btn.configure(
                    state='disabled' if self._update_checking else 'normal')
            except tk.TclError:
                pass
        if self._update_now_btn is not None:
            try:
                if available:
                    if not self._update_now_btn.winfo_manager():
                        self._update_now_btn.pack(side='left', padx=(8, 0))
                    self._update_now_btn.configure(
                        state='disabled' if self._update_installing else 'normal')
                else:
                    self._update_now_btn.configure(state='disabled')
                    self._update_now_btn.pack_forget()
            except tk.TclError:
                pass
        if self._update_badge is not None:
            try:
                if available:
                    if not self._update_badge.winfo_manager():
                        self._update_badge.pack(side='left', padx=(8, 0))
                else:
                    self._update_badge.pack_forget()
            except tk.TclError:
                pass

    def _start_update_check(self, manual=False):
        if self._is_closing or self._update_checking:
            return
        self._update_checking = True
        if manual:
            self._set_update_status(T('update_checking'), TEXT_SEC)
        else:
            self._refresh_update_ui()

        def _worker():
            info = None
            newer = False
            try:
                info = updater.check_latest()
                newer = bool(info and updater.is_newer(
                    info.get('version', ''), APP_VERSION))
            except Exception:
                info = None
                newer = False

            def _apply():
                self._update_checking = False
                if newer:
                    self._update_info = info
                    tag = info.get('tag') or info.get('version')
                    self._set_update_status(
                        T('update_available', version=tag), SUCCESS)
                    if not manual and not self._update_prompt_shown:
                        self._show_update_prompt(info)
                elif manual:
                    self._update_info = None
                    self._set_update_status(T('update_uptodate'), TEXT_SEC)
                elif info is not None:
                    self._update_info = None
                    self._refresh_update_ui()
                else:
                    if manual:
                        self._set_update_status(T('update_failed'), ERROR_C)
                    else:
                        self._refresh_update_ui()

            self._ui(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _start_update_install(self):
        info = self._update_info
        if self._is_closing or self._update_installing or not info:
            return
        if not updater.is_frozen():
            try:
                webbrowser.open(info.get('html_url') or updater.API_LATEST)
            except Exception:
                pass
            self._set_update_status(T('update_from_source'), WARNING)
            return

        name = updater.current_exe_name()
        url = updater.find_asset_url(info, 'browse')
        if not url:
            self._set_update_status(T('update_failed'), ERROR_C)
            return

        self._update_installing = True
        self._set_update_status(T('update_downloading', pct=0), TEXT_SEC)

        def _worker():
            exe_dir = os.path.dirname(sys.executable)
            new_path = os.path.join(exe_dir, name + '.new')

            def _progress(downloaded, total):
                pct = int(downloaded * 100 / total) if total else 0
                self._ui(lambda p=pct: self._set_update_status(
                    T('update_downloading', pct=p), TEXT_SEC))

            ok = updater.download_asset(url, new_path, progress_cb=_progress)
            if ok and updater.apply_update_and_restart(new_path):
                self._ui(lambda: self._set_update_status(
                    T('update_restarting'), SUCCESS))
                self._ui(self._on_close)
                return

            def _failed():
                self._update_installing = False
                self._set_update_status(T('update_failed'), ERROR_C)

            self._ui(_failed)

        threading.Thread(target=_worker, daemon=True).start()

    def _show_update_settings(self, event=None):
        self._select_tab('settings')

    # ── Build UI ─────────────────────────────────────────────────────
    def _theme_glyph(self):
        return {'system': '◐', 'light': '☀', 'dark': '☾'}.get(self._theme_mode, '◐')

    def _cycle_theme(self):
        modes = ('system', 'light', 'dark')
        try:
            idx = modes.index(self._theme_mode)
        except ValueError:
            idx = 0
        self._theme_mode = modes[(idx + 1) % len(modes)]
        ctk.set_appearance_mode(self._theme_mode)
        config.set_theme(self._theme_mode)
        self._theme_btn.configure(text=self._theme_glyph())

    def _on_root_resize(self, event):
        if event.widget is not self or self._is_closing:
            return
        try:
            logical_width = event.width / max(self._get_window_scaling(), 1.0)
        except Exception:
            logical_width = event.width
        columns = browse_columns_for_width(logical_width)
        if columns == self._grid_columns:
            return
        self._grid_columns = columns
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
        try:
            self._resize_after_id = self.after(180, self._apply_responsive_grid)
        except tk.TclError:
            self._resize_after_id = None

    def _apply_responsive_grid(self):
        self._resize_after_id = None
        if (self._is_closing or not self._videos or
                getattr(self, '_grid_scroll', None) is None):
            return
        self._refresh_grid()

    def _current_tab_index(self):
        return self._active_tab_idx

    def _set_tab_index(self, idx: int):
        idx = max(0, min(int(idx), len(self._tab_keys) - 1))
        self._select_tab(self._tab_keys[idx])

    def _select_tab(self, key):
        if key not in getattr(self, '_tab_frames', {}):
            return
        for f in self._tab_frames.values():
            f.pack_forget()
        self._tab_frames[key].pack(fill='both', expand=True)
        for k, w in self._tab_buttons.items():
            active = (k == key)
            try:
                w['lbl'].configure(
                    text_color=(TEXT_PRI if active else TEXT_SEC),
                    font=(ui_font(), 13, 'bold') if active else (ui_font(), 13))
                w['underline'].configure(fg_color=(ACCENT if active else 'transparent'))
            except tk.TclError:
                pass
        self._active_tab_idx = self._tab_keys.index(key)

    def _speed_values(self):
        return [T('unlimited'), '1 MB/s', '2 MB/s', '5 MB/s',
                '10 MB/s', '15 MB/s']

    def _speed_label(self):
        return T('unlimited') if self._speed_mbps == 0 else f'{self._speed_mbps:g} MB/s'

    def _resolution_values(self):
        return [T('resolution_highest'), '1080p', '720p', '480p', '360p',
                T('resolution_lowest')]

    def _resolution_pref_from_label(self, label):
        label = str(label or '').strip()
        if label == T('resolution_lowest'):
            return 'lowest'
        if label in {'1080p', '720p', '480p', '360p'}:
            return label[:-1]
        return 'highest'

    def _resolution_label(self):
        from uav_downloader.sites.base import get_resolution_pref
        pref = get_resolution_pref()
        if pref == 'lowest':
            return T('resolution_lowest')
        if pref in {'1080', '720', '480', '360'}:
            return f'{pref}p'
        return T('resolution_highest')

    def _filename_mode_values(self):
        return [T('filename_mode_full'), T('filename_mode_code')]

    def _filename_mode_from_label(self, label):
        if str(label or '') == T('filename_mode_code'):
            return 'code-only'
        return 'full-title'

    def _filename_mode_label(self, mode=None):
        if mode is None:
            mode = config.get_filename_mode()
        mode = config.normalize_filename_mode(mode)
        if mode == 'code-only':
            return T('filename_mode_code')
        return T('filename_mode_full')

    def _subtitle_values(self):
        return [
            T('subtitle_none'), T('subtitle_ja'), T('subtitle_en'),
            T('subtitle_zh'), T('subtitle_all'),
        ]

    def _subtitle_pref_from_label(self, label):
        return {
            T('subtitle_none'): 'none',
            T('subtitle_ja'): 'ja',
            T('subtitle_en'): 'en',
            T('subtitle_zh'): 'zh',
            T('subtitle_all'): 'all',
        }.get(str(label or ''), 'none')

    def _subtitle_label(self):
        return {
            'none': T('subtitle_none'),
            'ja': T('subtitle_ja'),
            'en': T('subtitle_en'),
            'zh': T('subtitle_zh'),
            'all': T('subtitle_all'),
        }.get(config.get_subtitle_pref(), T('subtitle_none'))

    def _recognition_quality_values(self):
        return [
            T('recognition_quality_auto'),
            T('recognition_quality_quality'),
            T('recognition_quality_balanced'),
            T('recognition_quality_fast'),
        ]

    def _recognition_quality_from_label(self, label):
        return normalize_recognition_quality({
            T('recognition_quality_auto'): 'auto',
            T('recognition_quality_quality'): 'quality',
            T('recognition_quality_balanced'): 'balanced',
            T('recognition_quality_fast'): 'fast',
        }.get(str(label or ''), 'auto'))

    def _recognition_quality_label(self, quality=None):
        quality = (
            config.get_recognition_quality()
            if quality is None else quality)
        return {
            'auto': T('recognition_quality_auto'),
            'quality': T('recognition_quality_quality'),
            'balanced': T('recognition_quality_balanced'),
            'fast': T('recognition_quality_fast'),
        }[normalize_recognition_quality(quality)]

    def _open_translation_settings(self):
        open_translation_settings_dialog(
            self, on_saved=self._refresh_translation_provider_status)

    def _refresh_translation_provider_status(self):
        label = getattr(self, '_translation_provider_status_lbl', None)
        if label is None:
            return
        try:
            label.configure(text=translation_provider_summary())
        except tk.TclError:
            pass

    def _on_lang_change(self, display_name):
        code = self._lang_code_by_name.get(display_name)
        if not code or code == get_lang():
            return
        self._apply_language(code)

    def _var_get(self, name, default=''):
        var = getattr(self, name, None)
        if var is None:
            return default
        try:
            return var.get()
        except (AttributeError, tk.TclError):
            return default

    def _apply_language(self, code):
        from uav_downloader.ui.bandwidth import commit_bandwidth_controls
        commit_bandwidth_controls(self)
        self._rebuilding = True
        from uav_downloader.sites.base import get_resolution_pref, set_resolution_pref

        try:
            snapshot = {
                'tab_idx': self._current_tab_index(),
                'dest': self._var_get('_dest_var', self._dest),
                'dl_url': self._var_get('_dl_url_var', self._url_input),
                'cf_host': self._var_get('_cf_host_var'),
                'cf_cookie': self._var_get('_cf_cookie_var'),
                'cf_ua': self._var_get('_cf_ua_var'),
                'page_jump': self._var_get('_page_jump_var'),
                'concurrency': self._dlmgr.max_concurrent,
                'max_workers_per_video': self._commit_workers_preference(),
                'slow_requeue_kbps': self._commit_slow_requeue_preference(),
                'speed_mbps': self._speed_mbps,
                'resolution_pref': get_resolution_pref(),
                'site_key': self._site_key,
            }

            set_lang(code)
            config.set_ui_lang(code)
            self._build_gen += 1
            self._page_req += 1
            self._grid_gen += 1

            for child in self.winfo_children():
                try:
                    child.destroy()
                except tk.TclError:
                    pass

            self._card_widgets = {}
            self._dl_rows = {}
            self._dl_row_pool = {}
            self._dl_virtual_items = []
            self._dl_hidden = 0
            self._dl_reset_scroll = False
            self._dl_layout_key = None
            self._dl_content_h = 0
            self._dl_view_top = 0.0
            self._dl_footer_sig = None
            self._dl_scroll_flush_id = None
            self._dl_sb_pending = None
            self._dl_footer_lbl = None
            self._categories = []
            self._selected_urls.clear()
            self._selected_videos.clear()
            self._selected_source_subtitle_evidence.clear()
            self._dl_empty_lbl = None
            self._videos = []
            self._browse_blocked = False
            self._browse_empty_message = ''
            self._cf_status_lbl = None
            self._site_menu = None
            self._cat_menu = None
            self._grid_scroll = None
            self._dl_scroll = None
            self._sidebar = None
            self._status_lbl = None

            self._dest = snapshot['dest']
            self._url_input = snapshot['dl_url']
            self._site_key = snapshot['site_key']
            self._speed_mbps = snapshot['speed_mbps']
            set_resolution_pref(snapshot['resolution_pref'])

            self._build_ui()

            self._site_key = snapshot['site_key']
            self._site_var.set(snapshot['site_key'])
            self._dest_var.set(snapshot['dest'])
            self._dl_url_var.set(snapshot['dl_url'])
            self._page_jump_var.set(snapshot['page_jump'])
            self._conc_var.set(str(snapshot['concurrency']))
            self._workers_var.set(str(snapshot['max_workers_per_video']))
            self._slow_requeue_var.set(str(snapshot['slow_requeue_kbps']))
            self._speed_var.set(self._speed_label())
            self._res_var.set(self._resolution_label())
            if snapshot['cf_host']:
                self._cf_host_var.set(snapshot['cf_host'])
            self._cf_cookie_var.set(snapshot['cf_cookie'])
            self._cf_ua_var.set(snapshot['cf_ua'])
            self._refresh_cf_status()
            self._set_tab_index(snapshot['tab_idx'])
            self._update_selection_count()
            self._rebuild_sidebar()
            self._load_categories()
        finally:
            self._rebuilding = False
        self._refresh_downloads(schedule=False)

    def _build_ui(self):
        # ── Header bar ──────────────────────────────────────────────
        header = ctk.CTkFrame(self, height=64, fg_color=BG_HEADER, corner_radius=0)
        header.pack(fill='x')
        header.pack_propagate(False)

        # Brand — stacked to keep the product name readable at compact widths.
        brand = ctk.CTkFrame(header, fg_color='transparent')
        brand.pack(side='left', padx=24, fill='y')
        ctk.CTkLabel(brand, text=APP_DISPLAY_NAMES['browse'],
                     font=(ui_font(), 17, 'bold'),
                     text_color=TEXT_PRI).pack(anchor='w', pady=(9, 0))
        ctk.CTkLabel(brand, text='UAV DOWNLOADER  /  BROWSER',
                     font=('Consolas', 9, 'bold'),
                     text_color=ACCENT).pack(anchor='w', pady=(0, 9))

        # Right info
        right_info = ctk.CTkFrame(header, fg_color='transparent')
        right_info.pack(side='right', padx=24, fill='y')
        version_box = ctk.CTkFrame(
            right_info, fg_color=BG_BADGE, corner_radius=6,
            border_width=1, border_color=BORDER)
        version_box.pack(side='right', padx=(10, 0), pady=14)
        ctk.CTkLabel(version_box, text=f'v{APP_VERSION}',
                     font=('Consolas', 10, 'bold'),
                     text_color=TEXT_SEC).pack(side='left', padx=10, pady=4)
        self._update_badge = ctk.CTkLabel(
            version_box, text=T('update_new_badge'),
            font=(ui_font(), 12, 'bold'), text_color=ACCENT)
        try:
            self._update_badge.configure(cursor='hand2')
        except Exception:
            pass
        self._update_badge.bind('<Button-1>', self._show_update_settings)
        self._theme_btn = ctk.CTkButton(
            right_info, text=self._theme_glyph(), width=36, height=36,
            corner_radius=CONTROL_RADIUS, fg_color=BG_CARD, border_width=1,
            border_color=BORDER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_SEC, font=(ui_font(), 14),
            command=self._cycle_theme)
        self._theme_btn.pack(side='right', padx=(8, 0), pady=14)
        self._lang_var = ctk.StringVar(value=self._lang_name_by_code.get(get_lang(), 'English'))
        self._lang_menu = ctk.CTkOptionMenu(
            right_info, values=[name for _, name in LANGUAGES],
            variable=self._lang_var, command=self._on_lang_change,
            width=126, height=36, corner_radius=CONTROL_RADIUS,
            fg_color=BG_INPUT, button_color=BORDER_HOVER,
            button_hover_color=ACCENT, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD, dropdown_hover_color=BG_CARD_HOVER,
            dropdown_text_color=TEXT_PRI,
            font=(ui_font(), 11), dropdown_font=(ui_font(), 11))
        self._lang_menu.pack(side='right', pady=14)

        # Header separator
        ctk.CTkFrame(self, height=1, fg_color=BORDER, corner_radius=0).pack(fill='x')

        # ── Custom underline tab bar (Studio Noir) ──────────────────
        self._tab_keys = ['browse', 'download', 'settings']
        tab_labels = {'browse': T('tab_browse'), 'download': T('tab_download'), 'settings': T('tab_settings')}

        tabbar = ctk.CTkFrame(self, height=48, fg_color=BG_HEADER, corner_radius=0)
        tabbar.pack(fill='x')
        tabbar.pack_propagate(False)
        tabbar_inner = ctk.CTkFrame(tabbar, fg_color='transparent')
        tabbar_inner.pack(side='left', padx=18, fill='y')

        self._tab_buttons = {}   # key -> {'lbl': CTkLabel, 'underline': CTkFrame}
        for key in self._tab_keys:
            holder = ctk.CTkFrame(tabbar_inner, fg_color='transparent')
            holder.pack(side='left', padx=(0, 6), fill='y')
            # underline FIRST at the bottom so it is never clipped
            underline = ctk.CTkFrame(holder, height=3, fg_color='transparent', corner_radius=2)
            underline.pack(side='bottom', fill='x', padx=4, pady=(0, 0))
            lbl = ctk.CTkLabel(holder, text=tab_labels[key],
                               font=(ui_font(), 13), text_color=TEXT_SEC, cursor='hand2')
            lbl.pack(side='top', fill='both', expand=True, padx=14)
            lbl.bind('<Button-1>', lambda e, k=key: self._select_tab(k))
            self._tab_buttons[key] = {'lbl': lbl, 'underline': underline}

        # Header separator already drawn above; add one below the tab bar
        ctk.CTkFrame(self, height=1, fg_color=BORDER, corner_radius=0).pack(fill='x')

        # Content container holding the 3 tab frames
        self._tab_container = ctk.CTkFrame(self, fg_color=BG_DARK, corner_radius=0)
        self._tab_container.pack(fill='both', expand=True)
        self._tab_frames = {}
        for key in self._tab_keys:
            self._tab_frames[key] = ctk.CTkFrame(
                self._tab_container, fg_color=BG_DARK, corner_radius=0)

        self._build_browse_tab()
        self._build_download_tab()
        self._build_settings_tab()

        self._select_tab(self._tab_keys[self._active_tab_idx])

        # ── Status bar ──────────────────────────────────────────────
        ctk.CTkFrame(self, height=1, fg_color=BORDER, corner_radius=0).pack(fill='x')
        status_bar = ctk.CTkFrame(self, height=30, fg_color=BG_HEADER, corner_radius=0)
        status_bar.pack(fill='x')
        status_bar.pack_propagate(False)
        self._status_lbl = ctk.CTkLabel(status_bar, text=T('status_ready'),
                                         font=('Consolas', 10),
                                         text_color=TEXT_SEC)
        self._status_lbl.pack(side='left', padx=16)

    # ── Browse Tab ───────────────────────────────────────────────────
    def _build_browse_tab(self):
        tab = self._tab_frames['browse']

        # ── Two-level workspace toolbar ─────────────────────────────
        top = ctk.CTkFrame(tab, fg_color=BG_SECTION, corner_radius=0)
        top.pack(fill='x')

        filters = ctk.CTkFrame(top, fg_color='transparent')
        filters.pack(fill='x', padx=20, pady=(10, 6))
        filters.grid_columnconfigure(1, weight=1)
        facets = ctk.CTkFrame(filters, fg_color='transparent')
        facets.grid(row=0, column=0, sticky='w')
        query = ctk.CTkFrame(filters, fg_color='transparent')
        query.grid(row=0, column=1, sticky='ew', padx=(10, 0))
        self._site_var = ctk.StringVar(value=self._site_key)
        self._site_menu = ctk.CTkSegmentedButton(
            facets, values=list(SITES.keys()), variable=self._site_var,
            command=self._on_site_change, height=36, corner_radius=CONTROL_RADIUS,
            fg_color=BG_INPUT, selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=BG_INPUT, unselected_hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, font=(ui_font(), 11, 'bold'))
        self._site_menu.pack(side='left')

        self._cat_var = ctk.StringVar(value=T('loading_browse'))
        self._cat_menu = ctk.CTkOptionMenu(
            facets, values=[T('loading_browse')], variable=self._cat_var,
            command=self._on_cat_change, width=190, height=36,
            fg_color=BG_INPUT, button_color=BORDER_HOVER,
            button_hover_color=ACCENT, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD, dropdown_hover_color=BG_CARD_HOVER,
            dropdown_text_color=TEXT_PRI, corner_radius=CONTROL_RADIUS,
            font=(ui_font(), 11), dropdown_font=(ui_font(), 11))
        self._cat_menu.pack(side='left', padx=(10, 0))

        self._hanime_filter_box = ctk.CTkFrame(
            facets, fg_color='transparent')
        self._hanime_filter_btn = ctk.CTkButton(
            self._hanime_filter_box, text=T('hanime_filter_button'),
            command=self._open_hanime_filters,
            width=112, height=36, corner_radius=CONTROL_RADIUS,
            fg_color='transparent', border_width=1,
            border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'))
        self._hanime_filter_btn.pack()

        self._search_var = ctk.StringVar()
        self._search_entry = ctk.CTkEntry(
            query, textvariable=self._search_var,
            placeholder_text=T('search_placeholder'), width=280, height=36,
            fg_color=BG_INPUT, border_color=BORDER, border_width=1,
            corner_radius=CONTROL_RADIUS, text_color=TEXT_PRI,
            font=(ui_font(), 11))
        self._search_entry.bind('<Return>', lambda e: self._on_search())
        ctk.CTkButton(query, text=T('search_btn'), command=self._on_search,
                      width=76, height=36, corner_radius=CONTROL_RADIUS,
                      fg_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      text_color=WHITE, font=(ui_font(), 11, 'bold')).pack(side='right')
        self._search_entry.pack(side='left', fill='x', expand=True, padx=(0, 8))

        # Use measured control widths so translations, DPI and site-specific
        # filters participate in the breakpoint without rebuilding any inputs.
        compact = None

        def reflow_filters(_event):
            nonlocal compact
            needed = (facets.winfo_reqwidth() + query.winfo_reqwidth()
                      + filters._apply_widget_scaling(10))
            stacked = filters.winfo_width() < needed
            if stacked == compact:
                return
            compact = stacked
            query.grid(row=int(stacked), column=0 if stacked else 1,
                       columnspan=2 if stacked else 1, sticky='ew',
                       padx=0 if stacked else (10, 0), pady=(6, 0) if stacked else 0)

        # CTkFrame.bind targets its drawing canvas, not the geometry container.
        tk.Misc.bind(filters, '<Configure>', reflow_filters, add='+')
        tk.Misc.bind(facets, '<Configure>', reflow_filters, add='+')
        self._sync_hanime_filter_button_visibility()

        actions = ctk.CTkFrame(top, fg_color='transparent')
        actions.pack(fill='x', padx=20, pady=(0, 10))

        self._sel_lbl = ctk.CTkLabel(
            actions, text=f'0 {T("selected")}', text_color=TEXT_SEC,
            font=(ui_font(), 11, 'bold'))
        self._sel_lbl.pack(side='left')
        ctk.CTkButton(actions, text=T('download_selected'),
                      command=lambda: self._review_selected(True),
                      width=128, height=34, corner_radius=CONTROL_RADIUS,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      text_color=WHITE, font=(ui_font(), 11, 'bold')).pack(
                          side='right', padx=(8, 0))
        ctk.CTkButton(actions, text=T('add_to_queue'),
                      command=lambda: self._review_selected(False),
                      width=104, height=34, corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER,
                      text_color=TEXT_PRI, font=(ui_font(), 11)).pack(side='right')
        ctk.CTkButton(actions, text=T('select_all_results_btn'),
                      command=self._select_all_results,
                      width=134, height=34, corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1,
                      border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER,
                      text_color=TEXT_PRI, font=(ui_font(), 12)).pack(
                          side='right', padx=(0, 8))
        ctk.CTkButton(actions, text=T('select_page_btn'), command=self._select_all_on_page,
                      width=92, height=34, corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER,
                      text_color=TEXT_PRI, font=(ui_font(), 11)).pack(
                          side='right', padx=(0, 8))
        ctk.CTkButton(actions, text=T('clear_selection_btn'),
                      command=self._clear_selection_in_place,
                      width=62, height=34, corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=0,
                      hover_color=BG_CARD_HOVER,
                      text_color=TEXT_DIM, font=(ui_font(), 12)).pack(
                          side='right', padx=(0, 4))

        # ── Content area: sidebar + grid ────────────────────────────
        content = ctk.CTkFrame(tab, fg_color=BG_DARK, corner_radius=0)
        content.pack(fill='both', expand=True)

        # Sidebar
        self._sidebar = ScrollableFrame(
            content, width=176, fg_color=BG_SIDEBAR,
            corner_radius=0, scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        self._sidebar.pack(side='left', fill='y')

        # Video grid area
        grid_area = ctk.CTkFrame(content, fg_color=BG_DARK, corner_radius=0)
        grid_area.pack(side='left', fill='both', expand=True)

        self._grid_scroll = ScrollableFrame(
            grid_area, fg_color=BG_DARK, corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        self._grid_scroll.pack(fill='both', expand=True)

        # ── Navigation bar ──────────────────────────────────────────
        nav = ctk.CTkFrame(tab, fg_color=BG_HEADER, corner_radius=0, height=44)
        nav.pack(fill='x')
        nav.pack_propagate(False)

        nav_inner = ctk.CTkFrame(nav, fg_color='transparent')
        nav_inner.pack(pady=6)

        ctk.CTkButton(nav_inner, text=T('first_page'), width=64, height=30,
                      corner_radius=8,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=lambda: self._goto_page(1)).pack(side='left', padx=3)
        ctk.CTkButton(nav_inner, text=T('prev_page'), width=74, height=30,
                      corner_radius=8,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=lambda: self._goto_page(self._page - 1)
                      ).pack(side='left', padx=3)
        self._page_lbl = ctk.CTkLabel(nav_inner, text=T('page_n', n=1), text_color=TEXT_PRI,
                                       font=(ui_font(), 12, 'bold'),
                                       width=80)
        self._page_lbl.pack(side='left', padx=10)
        ctk.CTkButton(nav_inner, text=T('next_page'), width=74, height=30,
                      corner_radius=8,
                      fg_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      text_color=('#FFFFFF', '#FFFFFF'),
                      command=lambda: self._goto_page(self._page + 1)
                      ).pack(side='left', padx=3)

        # Page jump input
        ctk.CTkFrame(nav_inner, width=1, fg_color=BORDER).pack(
            side='left', fill='y', pady=4, padx=10)
        self._page_jump_var = ctk.StringVar(value='')
        page_entry = ctk.CTkEntry(nav_inner, textvariable=self._page_jump_var,
                                   width=50, height=30, corner_radius=8,
                                   fg_color=BG_INPUT, border_color=BORDER,
                                   border_width=1, text_color=TEXT_PRI,
                                   placeholder_text='#',
                                   justify='center')
        page_entry.pack(side='left', padx=3)
        page_entry.bind('<Return>', lambda e: self._jump_to_page())
        ctk.CTkButton(nav_inner, text=T('go_btn'), width=40, height=30,
                      corner_radius=8,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=self._jump_to_page).pack(side='left', padx=3)

        self._rebuild_sidebar()

    # ── Download Tab ─────────────────────────────────────────────────
    def _build_download_tab(self):
        tab = self._tab_frames['download']

        # ── Input section ───────────────────────────────────────────
        input_frame = ctk.CTkFrame(tab, fg_color=BG_SECTION, corner_radius=0)
        input_frame.pack(fill='x')

        # Save location
        row1 = ctk.CTkFrame(input_frame, fg_color='transparent')
        row1.pack(fill='x', padx=20, pady=(14, 5))
        ctk.CTkLabel(row1, text=T('save_location'), text_color=TEXT_SEC, width=86,
                     font=(ui_font(), 11, 'bold'), anchor='w').pack(side='left')
        self._dest_var = ctk.StringVar(value=self._dest)
        ctk.CTkEntry(row1, textvariable=self._dest_var,
                     height=38, corner_radius=CONTROL_RADIUS,
                     fg_color=BG_INPUT, border_color=BORDER, border_width=1,
                     text_color=TEXT_PRI, font=(ui_font(), 11)).pack(side='left', fill='x',
                                               expand=True, padx=10)
        ctk.CTkButton(row1, text=T('browse_folder'), width=72, height=38, corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=self._pick_dest).pack(side='left')
        ctk.CTkButton(row1, text=T('open_btn'), width=60, height=38, corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=self._open_dest_folder).pack(side='left', padx=(6, 0))

        # Download URL
        row2 = ctk.CTkFrame(input_frame, fg_color='transparent')
        row2.pack(fill='x', padx=20, pady=(0, 14))
        ctk.CTkLabel(row2, text=T('url_label'), text_color=TEXT_SEC, width=86,
                     font=(ui_font(), 11, 'bold'), anchor='w').pack(side='left')
        self._dl_url_var = ctk.StringVar(value=self._url_input)
        url_entry = ctk.CTkEntry(
            row2, textvariable=self._dl_url_var, height=38,
            corner_radius=CONTROL_RADIUS, fg_color=BG_INPUT,
            border_color=BORDER, border_width=1,
            text_color=TEXT_PRI, font=(ui_font(), 12))
        ctk.CTkButton(
            row2, text=T('download_btn'), width=112, height=38,
            corner_radius=CONTROL_RADIUS, fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color=WHITE, font=(ui_font(), 11, 'bold'),
            command=self._download_url).pack(side='right')
        url_entry.pack(side='left', fill='x', expand=True, padx=10)
        url_entry.bind('<Return>', lambda _event: self._download_url())

        # Separator
        ctk.CTkFrame(tab, height=1, fg_color=BORDER, corner_radius=0).pack(fill='x')

        # ── Action bar ──────────────────────────────────────────────
        bar = ctk.CTkFrame(tab, fg_color=BG_HEADER, corner_radius=0, height=106)
        bar.pack(fill='x')
        bar.pack_propagate(False)
        bar.grid_columnconfigure(1, weight=1)

        actions_left = ctk.CTkFrame(bar, fg_color='transparent')
        actions_left.grid(row=0, column=0, padx=(16, 8), pady=10, sticky='w')
        ctk.CTkButton(actions_left, text=T('download_all_btn'), width=126, height=38,
                      corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=self._download_all).pack(side='left')
        local_actions = ctk.CTkFrame(bar, fg_color='transparent')
        local_actions.grid(row=1, column=0, columnspan=3,
                           padx=16, pady=(0, 10), sticky='w')
        ctk.CTkButton(local_actions, text=T('subtitle_local_files'), width=150, height=38,
                      corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=self._subtitle_local_files).pack(side='left')
        ctk.CTkButton(
            local_actions, text=T('import_urls'), width=112, height=38,
            corner_radius=CONTROL_RADIUS, fg_color='transparent',
            border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            command=self._import_urls_file).pack(side='left', padx=(8, 0))
        ctk.CTkButton(
            local_actions, text=T('paste_urls'), width=104, height=38,
            corner_radius=CONTROL_RADIUS, fg_color='transparent',
            border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            command=self._paste_urls).pack(side='left', padx=(8, 0))
        ctk.CTkButton(
            local_actions, text=T('export_queue'), width=92, height=38,
            corner_radius=CONTROL_RADIUS, fg_color='transparent',
            border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            command=self._export_queue).pack(side='left', padx=(8, 0))

        speed = ctk.CTkFrame(bar, fg_color='transparent')
        speed.grid(row=0, column=1, pady=10)
        ctk.CTkLabel(speed, text=T('speed_limit'), text_color=TEXT_DIM,
                     font=(ui_font(), 12)).pack(side='left', padx=(0, 8))
        self._speed_var = ctk.StringVar(value=self._speed_label())
        from uav_downloader.ui.bandwidth import BandwidthControl
        self._toolbar_bandwidth = BandwidthControl(
            speed, value=self._speed_mbps, command=self._on_speed_change)
        self._toolbar_bandwidth.pack(side='left')

        destructive = ctk.CTkFrame(bar, fg_color='transparent')
        destructive.grid(row=0, column=2, padx=(8, 16), pady=10, sticky='e')
        ctk.CTkButton(destructive, text=T('pause_all'), width=88, height=38,
                      corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1,
                      border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=WARNING,
                      command=self._dlmgr.pause_all).pack(side='left')
        ctk.CTkButton(destructive, text=T('cancel_all'), width=88, height=38,
                      corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=ERROR_C,
                      command=self._cancel_all).pack(side='left', padx=(8, 0))
        ctk.CTkButton(destructive, text=T('clear_list'), width=70, height=38,
                      corner_radius=CONTROL_RADIUS,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                      command=self._clear_queue).pack(side='left', padx=(8, 0))

        # Separator under action bar
        ctk.CTkFrame(tab, height=1, fg_color=BORDER, corner_radius=0).pack(fill='x')

        filter_bar = ctk.CTkFrame(
            tab, fg_color=BG_SECTION, corner_radius=0, height=48)
        filter_bar.pack(fill='x')
        filter_bar.pack_propagate(False)
        self._dl_filter_labels = {
            'all': T('queue_filter_all'),
            'active': T('queue_filter_active'),
            'queued': T('queue_filter_queued'),
            'failed': T('queue_filter_failed'),
            'done': T('queue_filter_done'),
            'paused': T('queue_filter_paused'),
        }
        self._dl_filter_var = ctk.StringVar(
            value=self._dl_filter_labels[self._dl_filter])
        ctk.CTkSegmentedButton(
            filter_bar, values=list(self._dl_filter_labels.values()),
            variable=self._dl_filter_var,
            command=self._on_download_filter_change,
            height=32, corner_radius=CONTROL_RADIUS,
            fg_color=BG_INPUT, selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=BG_INPUT,
            unselected_hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold')).pack(
                side='left', padx=16, pady=8)

        self._dl_search_var = ctk.StringVar(value=self._dl_query)
        self._dl_search_var.trace_add('write', self._on_queue_search)
        ctk.CTkButton(filter_bar, text='×', width=32, height=32, fg_color=BG_INPUT,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=lambda: self._dl_search_var.set('')).pack(side='right', padx=(6, 16))
        self._dl_search_entry = ctk.CTkEntry(
            filter_bar, textvariable=self._dl_search_var, width=170, height=32,
            fg_color=BG_INPUT, text_color=TEXT_PRI, border_color=BORDER)
        self._dl_search_entry.pack(side='right')
        self._dl_search_entry.bind('<Escape>', lambda _event: self._dl_search_var.set(''))
        ctk.CTkLabel(filter_bar, text=T('queue_search'), text_color=TEXT_SEC,
                     font=(ui_font(), 12)).pack(side='right', padx=8)

        # ── Download list ───────────────────────────────────────────
        self._dl_scroll = ScrollableFrame(
            tab, fg_color=BG_DARK, corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        self._dl_scroll.pack(fill='both', expand=True)
        self._bind_dl_scroll()

    def _build_update_card(self, content):
        upd = ctk.CTkFrame(content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                           border_width=1, border_color=BORDER_CARD)
        upd.pack(fill='x', pady=(0, 16))

        upd_hdr = ctk.CTkFrame(upd, fg_color='transparent')
        upd_hdr.pack(fill='x', padx=20, pady=(16, 12))
        ctk.CTkLabel(upd_hdr, text=T('update_card_title'),
                     font=(ui_font(), 15, 'bold'),
                     text_color=TEXT_PRI).pack(side='left')

        ctk.CTkFrame(upd, height=1, fg_color=BORDER).pack(fill='x', padx=20)

        row_info = ctk.CTkFrame(upd, fg_color='transparent')
        row_info.pack(fill='x', padx=20, pady=(14, 16))

        row_actions = ctk.CTkFrame(row_info, fg_color='transparent')
        row_actions.pack(side='right', anchor='e')

        left_info = ctk.CTkFrame(row_info, fg_color='transparent')
        left_info.pack(side='left', fill='x', expand=True, padx=(0, 16))
        ctk.CTkLabel(left_info, text=T('update_current', version=APP_VERSION),
                     font=(ui_font(), 12, 'bold'),
                     text_color=TEXT_PRI).pack(anchor='w')

        self._update_status_lbl = ctk.CTkLabel(
            left_info, text='', text_color=TEXT_DIM, font=(ui_font(), 11))
        self._update_status_lbl.pack(anchor='w', pady=(3, 0))

        self._update_note_lbl = ctk.CTkLabel(
            left_info, text='', text_color=TEXT_DIM, font=(ui_font(), 12),
            wraplength=620, justify='left')
        self._update_note_lbl.pack(anchor='w', pady=(1, 0))

        self._update_check_btn = ctk.CTkButton(
            row_actions, text=T('update_check_btn'), width=138, height=38,
            corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=1,
            border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI,
            command=lambda: self._start_update_check(manual=True))
        self._update_check_btn.pack(side='left')
        self._update_now_btn = ctk.CTkButton(
            row_actions, text=T('update_now_btn'), width=118, height=38,
            corner_radius=CONTROL_RADIUS, fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color=WHITE,
            command=self._start_update_install)
        self._refresh_update_ui()

    # ── Settings Tab ─────────────────────────────────────────────────
    def _build_settings_tab(self):
        tab = self._tab_frames['settings']

        outer = ScrollableFrame(
            tab, fg_color=BG_DARK, corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        outer.pack(fill='both', expand=True)

        # Content container
        content = ctk.CTkFrame(outer, fg_color='transparent')
        content.pack(fill='x', padx=64, pady=28)

        # ── Page title ──────────────────────────────────────────────
        title_row = ctk.CTkFrame(content, fg_color='transparent')
        title_row.pack(fill='x', pady=(0, 22))
        ctk.CTkLabel(title_row, text=T('settings_title'),
                     font=(ui_font(), 22, 'bold'),
                     text_color=TEXT_PRI).pack(anchor='w')
        ctk.CTkLabel(title_row, text=T('settings_desc'),
                     font=(ui_font(), 11),
                     text_color=TEXT_DIM).pack(anchor='w', pady=(4, 0))

        self._build_update_card(content)

        # ── Download Settings Card ──────────────────────────────────
        grp = ctk.CTkFrame(content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                            border_width=1, border_color=BORDER_CARD)
        grp.pack(fill='x', pady=(0, 16))

        # Card header
        grp_hdr = ctk.CTkFrame(grp, fg_color='transparent')
        grp_hdr.pack(fill='x', padx=20, pady=(16, 12))
        ctk.CTkLabel(grp_hdr, text=T('download_settings'),
                     font=(ui_font(), 15, 'bold'),
                     text_color=TEXT_PRI).pack(side='left')

        ctk.CTkFrame(grp, height=1, fg_color=BORDER).pack(fill='x', padx=20)

        # Save location
        row_dest = ctk.CTkFrame(grp, fg_color='transparent')
        row_dest.pack(fill='x', padx=20, pady=(16, 2))
        ctk.CTkLabel(row_dest, text=T('save_location_setting'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        ctk.CTkEntry(row_dest, textvariable=self._dest_var,
                     height=38, corner_radius=CONTROL_RADIUS,
                     fg_color=BG_INPUT, border_color=BORDER, border_width=1,
                     text_color=TEXT_PRI).pack(side='left', fill='x',
                                               expand=True, padx=10)
        ctk.CTkButton(row_dest, text=T('browse_folder'), width=60, height=34, corner_radius=8,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=self._pick_dest).pack(side='left')
        ctk.CTkLabel(grp, text=T('save_location_desc'),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 12)).pack(anchor='w', padx=(136, 0), pady=(0, 10))

        # Speed limit
        row_speed = ctk.CTkFrame(grp, fg_color='transparent')
        row_speed.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(row_speed, text=T('speed_limit_setting'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        from uav_downloader.ui.bandwidth import BandwidthControl
        self._bandwidth_control = BandwidthControl(
            row_speed, value=self._speed_mbps, command=self._on_speed_change)
        self._bandwidth_control.pack(side='left', padx=10)
        ctk.CTkLabel(grp, text=T('speed_limit_desc'),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 11), wraplength=560, justify='left').pack(anchor='w', padx=(136, 20), pady=(4, 14))

        # Concurrent downloads
        row_conc = ctk.CTkFrame(grp, fg_color='transparent')
        row_conc.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(row_conc, text=T('concurrent_setting'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        self._conc_var = ctk.StringVar(value=str(self._dlmgr.max_concurrent))
        self._conc_entry = ctk.CTkEntry(
            row_conc, textvariable=self._conc_var, width=80, height=34,
            corner_radius=8, fg_color=BG_INPUT,
            border_color=BORDER, border_width=1,
            text_color=TEXT_PRI, justify='center')
        self._conc_entry.pack(side='left', padx=10)
        self._conc_entry.bind('<Return>', self._on_conc_change)
        self._conc_entry.bind('<FocusOut>', self._on_conc_change)
        ctk.CTkLabel(row_conc, text=T('max_n', n=MAX_CONCURRENT),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 12)).pack(side='left')
        ctk.CTkLabel(grp, text=T('concurrent_desc'),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 12)).pack(anchor='w', padx=(136, 0), pady=(0, 10))

        # Segment workers used inside each individual video download
        row_workers = ctk.CTkFrame(grp, fg_color='transparent')
        row_workers.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_workers, text=T('max_workers_per_video_setting'),
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            width=116, anchor='w').pack(side='left')
        self._workers_var = ctk.StringVar(
            value=str(config.get_max_workers_per_video()))
        self._workers_entry = ctk.CTkEntry(
            row_workers, textvariable=self._workers_var, width=80, height=34,
            corner_radius=8, fg_color=BG_INPUT,
            border_color=BORDER, border_width=1,
            text_color=TEXT_PRI, justify='center')
        self._workers_entry.pack(side='left', padx=10)
        self._workers_entry.bind('<Return>', self._on_workers_change)
        self._workers_entry.bind('<FocusOut>', self._on_workers_change)
        ctk.CTkLabel(
            row_workers,
            text=T('max_n', n=config.MAX_WORKERS_PER_VIDEO),
            text_color=TEXT_DIM, font=(ui_font(), 12)).pack(side='left')
        ctk.CTkLabel(
            grp,
            text=T(
                'max_workers_per_video_desc',
                n=config.MAX_WORKERS_PER_VIDEO),
            text_color=TEXT_DIM, font=(ui_font(), 12),
            wraplength=SETTINGS_INLINE_HELP_WRAP,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 10))

        # Automatic requeue of downloads stuck below a speed threshold
        row_slow_requeue = ctk.CTkFrame(grp, fg_color='transparent')
        row_slow_requeue.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_slow_requeue, text=T('slow_requeue_setting'),
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            width=116, anchor='w').pack(side='left')
        self._slow_requeue_var = ctk.StringVar(
            value=str(config.get_slow_requeue_kbps()))
        self._slow_requeue_entry = ctk.CTkEntry(
            row_slow_requeue, textvariable=self._slow_requeue_var, width=80,
            height=34, corner_radius=8, fg_color=BG_INPUT,
            border_color=BORDER, border_width=1,
            text_color=TEXT_PRI, justify='center')
        self._slow_requeue_entry.pack(side='left', padx=10)
        self._slow_requeue_entry.bind('<Return>', self._on_slow_requeue_change)
        self._slow_requeue_entry.bind('<FocusOut>', self._on_slow_requeue_change)
        ctk.CTkLabel(
            row_slow_requeue, text=T('slow_requeue_unit'),
            text_color=TEXT_DIM, font=(ui_font(), 12)).pack(side='left')
        ctk.CTkLabel(
            grp,
            text=T(
                'slow_requeue_desc',
                grace=SLOW_REQUEUE_GRACE_SECONDS,
                n=SLOW_REQUEUE_MAX_ATTEMPTS),
            text_color=TEXT_DIM, font=(ui_font(), 12),
            wraplength=SETTINGS_INLINE_HELP_WRAP,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 10))

        # Resolution preference
        row_res = ctk.CTkFrame(grp, fg_color='transparent')
        row_res.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(row_res, text=T('resolution_setting'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        self._res_var = ctk.StringVar(value=self._resolution_label())
        ctk.CTkOptionMenu(row_res,
                          values=self._resolution_values(),
                          variable=self._res_var,
                          command=self._on_res_change, width=180, height=34,
                          corner_radius=8,
                          fg_color=BG_INPUT, button_color=BORDER_HOVER,
                          button_hover_color=ACCENT, text_color=TEXT_PRI,
                          dropdown_fg_color=BG_CARD, dropdown_hover_color=BG_CARD_HOVER,
                          dropdown_text_color=TEXT_PRI).pack(side='left', padx=10)
        ctk.CTkLabel(grp, text=T('resolution_desc'),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 12)).pack(anchor='w', padx=(136, 0), pady=(0, 10))

        # Shared output filename policy (Browser and Watcher).
        row_filename = ctk.CTkFrame(grp, fg_color='transparent')
        row_filename.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_filename, text=T('filename_mode_setting'),
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            width=116, anchor='w').pack(side='left')
        self._filename_mode_var = ctk.StringVar(
            value=self._filename_mode_label())
        ctk.CTkOptionMenu(
            row_filename, values=self._filename_mode_values(),
            variable=self._filename_mode_var,
            command=self._on_filename_mode_change, width=230, height=34,
            corner_radius=8, fg_color=BG_INPUT,
            button_color=BORDER_HOVER, button_hover_color=ACCENT,
            text_color=TEXT_PRI, dropdown_fg_color=BG_CARD,
            dropdown_hover_color=BG_CARD_HOVER,
            dropdown_text_color=TEXT_PRI).pack(side='left', padx=10)
        ctk.CTkLabel(
            grp, text=T('filename_mode_desc'), text_color=TEXT_DIM,
            font=(ui_font(), 12), wraplength=620,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 10))

        row_template = ctk.CTkFrame(grp, fg_color='transparent')
        row_template.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_template, text=T('filename_template_setting'),
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            width=116, anchor='w').pack(side='left')
        self._filename_template_var = ctk.StringVar(
            value=config.get_filename_template())
        template_entry = ctk.CTkEntry(
            row_template, textvariable=self._filename_template_var,
            height=34, corner_radius=8, fg_color=BG_INPUT,
            border_color=BORDER, text_color=TEXT_PRI)
        template_entry.pack(side='left', fill='x', expand=True, padx=10)
        template_entry.bind('<Return>', self._on_filename_template_change)
        template_entry.bind('<FocusOut>', self._on_filename_template_change)
        ctk.CTkLabel(
            grp, text=T('filename_template_desc'), text_color=TEXT_DIM,
            font=(ui_font(), 12), wraplength=620,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 10))

        row_schedule = ctk.CTkFrame(grp, fg_color='transparent')
        row_schedule.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_schedule, text=T('download_schedule_setting'),
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            width=116, anchor='w').pack(side='left')
        self._download_schedule_var = ctk.StringVar(
            value=config.get_download_schedule())
        schedule_entry = ctk.CTkEntry(
            row_schedule, textvariable=self._download_schedule_var,
            width=100, height=34, corner_radius=8, fg_color=BG_INPUT,
            border_color=BORDER, text_color=TEXT_PRI,
            placeholder_text='HH:MM', justify='center')
        schedule_entry.pack(side='left', padx=10)
        schedule_entry.bind('<Return>', self._on_download_schedule_change)
        schedule_entry.bind('<FocusOut>', self._on_download_schedule_change)
        ctk.CTkLabel(
            grp, text=T('download_schedule_desc'), text_color=TEXT_DIM,
            font=(ui_font(), 12), wraplength=620,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 10))

        row_safety = ctk.CTkFrame(grp, fg_color='transparent')
        row_safety.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_safety, text=T('minimum_free_setting'),
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            width=116, anchor='w').pack(side='left')
        self._minimum_free_var = ctk.StringVar(
            value=str(config.get_minimum_free_gb()))
        minimum_entry = ctk.CTkEntry(
            row_safety, textvariable=self._minimum_free_var,
            width=80, height=34, corner_radius=8, fg_color=BG_INPUT,
            border_color=BORDER, text_color=TEXT_PRI, justify='center')
        minimum_entry.pack(side='left', padx=10)
        minimum_entry.bind('<Return>', self._on_minimum_free_change)
        minimum_entry.bind('<FocusOut>', self._on_minimum_free_change)
        ctk.CTkLabel(
            row_safety, text='GB', text_color=TEXT_DIM,
            font=(ui_font(), 12)).pack(side='left')
        ctk.CTkLabel(
            grp, text=T('minimum_free_desc'), text_color=TEXT_DIM,
            font=(ui_font(), 12), wraplength=620,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 10))

        row_retry = ctk.CTkFrame(grp, fg_color='transparent')
        row_retry.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_retry, text=T('auto_retry_setting'), text_color=TEXT_PRI,
            font=(ui_font(), 12, 'bold'), width=116,
            anchor='w').pack(side='left')
        self._auto_retry_var = ctk.StringVar(
            value=str(config.get_auto_retry_count()))
        retry_entry = ctk.CTkEntry(
            row_retry, textvariable=self._auto_retry_var,
            width=80, height=34, corner_radius=8, fg_color=BG_INPUT,
            border_color=BORDER, text_color=TEXT_PRI, justify='center')
        retry_entry.pack(side='left', padx=10)
        retry_entry.bind('<Return>', self._on_auto_retry_change)
        retry_entry.bind('<FocusOut>', self._on_auto_retry_change)
        ctk.CTkLabel(
            grp, text=T('auto_retry_desc'), text_color=TEXT_DIM,
            font=(ui_font(), 12), wraplength=620,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 10))

        row_notify = ctk.CTkFrame(grp, fg_color='transparent')
        row_notify.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_notify, text=T('notify_complete_setting'),
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            width=116, anchor='w').pack(side='left')
        self._notify_complete_var = ctk.BooleanVar(
            value=config.get_notify_on_complete())
        ctk.CTkSwitch(
            row_notify, text='', variable=self._notify_complete_var,
            command=self._on_notify_complete_change,
            progress_color=ACCENT).pack(side='left', padx=10)
        ctk.CTkLabel(
            grp, text=T('notify_complete_desc'), text_color=TEXT_DIM,
            font=(ui_font(), 12), wraplength=SETTINGS_INLINE_HELP_WRAP,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 10))

        # Selectable sidecar subtitles generated after each completed video
        row_subtitle = ctk.CTkFrame(grp, fg_color='transparent')
        row_subtitle.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(row_subtitle, text=T('subtitle_setting'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        self._subtitle_var = ctk.StringVar(value=self._subtitle_label())
        ctk.CTkOptionMenu(
            row_subtitle, values=self._subtitle_values(),
            variable=self._subtitle_var, command=self._on_subtitle_change,
            width=230, height=34, corner_radius=8,
            fg_color=BG_INPUT, button_color=BORDER_HOVER,
            button_hover_color=ACCENT, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD, dropdown_hover_color=BG_CARD_HOVER,
            dropdown_text_color=TEXT_PRI).pack(side='left', padx=10)

        row_recognition = ctk.CTkFrame(grp, fg_color='transparent')
        row_recognition.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_recognition, text=T('recognition_quality_setting'),
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            width=116, anchor='w').pack(side='left')
        self._recognition_quality_var = ctk.StringVar(
            value=self._recognition_quality_label())
        ctk.CTkOptionMenu(
            row_recognition, values=self._recognition_quality_values(),
            variable=self._recognition_quality_var,
            command=self._on_recognition_quality_change,
            width=230, height=34, corner_radius=8,
            fg_color=BG_INPUT, button_color=BORDER_HOVER,
            button_hover_color=ACCENT, text_color=TEXT_PRI,
            dropdown_fg_color=BG_CARD,
            dropdown_hover_color=BG_CARD_HOVER,
            dropdown_text_color=TEXT_PRI).pack(side='left', padx=10)
        ctk.CTkLabel(
            grp, text=T('recognition_quality_desc'),
            text_color=TEXT_DIM, font=(ui_font(), 11),
            wraplength=SETTINGS_INLINE_HELP_WRAP,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 4))

        row_translation = ctk.CTkFrame(grp, fg_color='transparent')
        row_translation.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(
            row_translation, text=T('translation_provider_setting'),
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            width=116, anchor='w').pack(side='left')
        self._translation_provider_status_lbl = ctk.CTkLabel(
            row_translation, text=translation_provider_summary(),
            text_color=TEXT_SEC, font=(ui_font(), 12),
            anchor='w')
        self._translation_provider_status_lbl.pack(
            side='left', fill='x', expand=True, padx=10)
        ctk.CTkButton(
            row_translation, text=T('translation_provider_configure'),
            width=86, height=34, corner_radius=8,
            fg_color='transparent', border_width=1,
            border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, font=(ui_font(), 12, 'bold'),
            command=self._open_translation_settings).pack(side='right')
        ctk.CTkLabel(
            grp, text=T('subtitle_desc'), text_color=TEXT_DIM,
            font=(ui_font(), 12),
            wraplength=SETTINGS_INLINE_HELP_WRAP,
            justify='left', anchor='w').pack(
                anchor='w', padx=(136, 20), pady=(0, 22))

        # App-scoped network proxy
        proxy = ctk.CTkFrame(content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                             border_width=1, border_color=BORDER_CARD)
        proxy.pack(fill='x', pady=(0, 16))

        proxy_hdr = ctk.CTkFrame(proxy, fg_color='transparent')
        proxy_hdr.pack(fill='x', padx=20, pady=(16, 4))
        ctk.CTkLabel(proxy_hdr, text=T('proxy_card_title'),
                     font=(ui_font(), 15, 'bold'),
                     text_color=TEXT_PRI).pack(side='left')
        ctk.CTkLabel(proxy, text=T('proxy_card_desc'),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 12)).pack(anchor='w', padx=20, pady=(0, 12))

        ctk.CTkFrame(proxy, height=1, fg_color=BORDER).pack(fill='x', padx=20)

        self._proxy_var = ctk.StringVar(value=config.get_proxy_url())
        row_proxy = ctk.CTkFrame(proxy, fg_color='transparent')
        row_proxy.pack(fill='x', padx=20, pady=(16, 2))
        ctk.CTkLabel(row_proxy, text=T('proxy_url_label'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        ctk.CTkEntry(
            row_proxy, textvariable=self._proxy_var,
            placeholder_text=T('proxy_url_placeholder'),
            height=34, corner_radius=8,
            fg_color=BG_INPUT, border_color=BORDER, border_width=1,
            text_color=TEXT_PRI).pack(side='left', fill='x', expand=True, padx=10)

        proxy_actions = ctk.CTkFrame(proxy, fg_color='transparent')
        proxy_actions.pack(fill='x', padx=20, pady=(10, 2))
        ctk.CTkButton(
            proxy_actions, text=T('proxy_save'), width=70, height=34,
            corner_radius=8, fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color=WHITE, command=self._on_proxy_save).pack(
                side='left', padx=(126, 6))
        ctk.CTkButton(
            proxy_actions, text=T('proxy_windows'), width=86, height=34,
            corner_radius=8, fg_color='transparent', border_width=1,
            border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI,
            command=self._on_proxy_windows).pack(side='left', padx=(0, 6))
        ctk.CTkButton(
            proxy_actions, text=T('proxy_clear'), width=70, height=34,
            corner_radius=8, fg_color='transparent', border_width=1,
            border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI, command=self._on_proxy_clear).pack(side='left')
        self._proxy_status_lbl = ctk.CTkLabel(
            proxy_actions, text='', text_color=TEXT_SEC, font=(ui_font(), 12))
        self._proxy_status_lbl.pack(side='left', padx=12)
        self._refresh_proxy_status()

        ctk.CTkLabel(proxy, text=T('proxy_help'),
                     text_color=TEXT_DIM, font=(ui_font(), 11),
                     wraplength=720, justify='left').pack(
                         anchor='w', padx=20, pady=(6, 18))

        # Cloudflare bypass
        cf = ctk.CTkFrame(content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                          border_width=1, border_color=BORDER_CARD)
        cf.pack(fill='x', pady=(0, 16))

        cf_hdr = ctk.CTkFrame(cf, fg_color='transparent')
        cf_hdr.pack(fill='x', padx=20, pady=(16, 4))
        ctk.CTkLabel(cf_hdr, text=T('cf_card_title'),
                     font=(ui_font(), 15, 'bold'),
                     text_color=TEXT_PRI).pack(side='left')
        ctk.CTkLabel(cf, text=T('cf_card_desc'),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 12)).pack(anchor='w', padx=20, pady=(0, 12))

        ctk.CTkFrame(cf, height=1, fg_color=BORDER).pack(fill='x', padx=20)

        hosts = sorted({h for mirrors in config.MIRRORS.values() for h in mirrors})
        default_host = hosts[0] if hosts else ''
        self._cf_host_var = ctk.StringVar(value=default_host)
        self._cf_cookie_var = ctk.StringVar()
        self._cf_ua_var = ctk.StringVar()

        row_host = ctk.CTkFrame(cf, fg_color='transparent')
        row_host.pack(fill='x', padx=20, pady=(16, 2))
        ctk.CTkLabel(row_host, text=T('cf_host_label'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        ctk.CTkOptionMenu(row_host, values=hosts,
                          variable=self._cf_host_var,
                          command=self._on_cf_host_change, width=220, height=34,
                          corner_radius=8,
                          fg_color=BG_INPUT, button_color=BORDER_HOVER,
                          button_hover_color=ACCENT, text_color=TEXT_PRI,
                          dropdown_fg_color=BG_CARD, dropdown_hover_color=BG_CARD_HOVER,
                          dropdown_text_color=TEXT_PRI).pack(side='left', padx=10)

        row_cookie = ctk.CTkFrame(cf, fg_color='transparent')
        row_cookie.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(row_cookie, text=T('cf_cookie_label'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        ctk.CTkEntry(row_cookie, textvariable=self._cf_cookie_var,
                     height=34, corner_radius=8,
                     fg_color=BG_INPUT, border_color=BORDER, border_width=1,
                     text_color=TEXT_PRI).pack(side='left', fill='x',
                                               expand=True, padx=10)

        row_ua = ctk.CTkFrame(cf, fg_color='transparent')
        row_ua.pack(fill='x', padx=20, pady=(8, 2))
        ctk.CTkLabel(row_ua, text=T('cf_ua_label'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        ctk.CTkEntry(row_ua, textvariable=self._cf_ua_var,
                     height=34, corner_radius=8,
                     fg_color=BG_INPUT, border_color=BORDER, border_width=1,
                     text_color=TEXT_PRI).pack(side='left', fill='x',
                                               expand=True, padx=10)

        row_actions = ctk.CTkFrame(cf, fg_color='transparent')
        row_actions.pack(fill='x', padx=20, pady=(10, 2))
        ctk.CTkButton(row_actions, text=T('cf_save'), width=70, height=34, corner_radius=8,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      text_color=WHITE,
                      command=self._on_cf_save).pack(side='left', padx=(126, 6))
        ctk.CTkButton(row_actions, text=T('cf_clear'), width=70, height=34, corner_radius=8,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=self._on_cf_clear).pack(side='left')

        self._cf_status_lbl = ctk.CTkLabel(cf, text='', text_color=TEXT_SEC,
                                           font=(ui_font(), 12))
        self._cf_status_lbl.pack(anchor='w', padx=(146, 20), pady=(6, 4))

        ctk.CTkLabel(cf, text=T('cf_help'),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 11),
                     wraplength=720,
                     justify='left').pack(anchor='w', padx=20, pady=(4, 18))

        self._on_cf_host_change(default_host)
        self._refresh_cf_status()

        # Saved download queue
        queue = ctk.CTkFrame(content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                             border_width=1, border_color=BORDER_CARD)
        queue.pack(fill='x', pady=(0, 16))

        queue_hdr = ctk.CTkFrame(queue, fg_color='transparent')
        queue_hdr.pack(fill='x', padx=20, pady=(16, 4))
        ctk.CTkLabel(queue_hdr, text=T('queue_card_title'),
                     font=(ui_font(), 15, 'bold'),
                     text_color=TEXT_PRI).pack(side='left')
        ctk.CTkLabel(queue, text=T('queue_card_desc'),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 12)).pack(anchor='w', padx=20, pady=(0, 12))

        ctk.CTkFrame(queue, height=1, fg_color=BORDER).pack(fill='x', padx=20)

        row_queue_path = ctk.CTkFrame(queue, fg_color='transparent')
        row_queue_path.pack(fill='x', padx=20, pady=(16, 2))
        ctk.CTkLabel(row_queue_path, text=T('queue_path_label'), text_color=TEXT_PRI,
                     font=(ui_font(), 12, 'bold'), width=116,
                     anchor='w').pack(side='left')
        queue_path_entry = ctk.CTkEntry(
            row_queue_path, height=34, corner_radius=8,
            fg_color=BG_INPUT, border_color=BORDER, border_width=1,
            text_color=TEXT_PRI)
        queue_path_entry.pack(side='left', fill='x', expand=True, padx=10)
        queue_path_entry.insert(0, config.queue_csv_path())
        queue_path_entry.configure(state='readonly')

        row_queue_actions = ctk.CTkFrame(queue, fg_color='transparent')
        row_queue_actions.pack(fill='x', padx=20, pady=(10, 18))
        ctk.CTkButton(row_queue_actions, text=T('open_queue_folder'),
                      width=110, height=34, corner_radius=8,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                      command=self._open_queue_folder).pack(side='left', padx=(126, 6))
        ctk.CTkButton(row_queue_actions, text=T('clear_saved_queue'),
                      width=140, height=34, corner_radius=8,
                      fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                      hover_color=BG_CARD_HOVER, text_color=ERROR_C,
                      command=self._clear_saved_queue).pack(side='left')

        # ── About Card ──────────────────────────────────────────────
        about = ctk.CTkFrame(content, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                              border_width=1, border_color=BORDER_CARD)
        about.pack(fill='x', pady=(0, 16))

        about_hdr = ctk.CTkFrame(about, fg_color='transparent')
        about_hdr.pack(fill='x', padx=20, pady=(16, 12))
        ctk.CTkLabel(about_hdr, text=T('about'),
                     font=(ui_font(), 15, 'bold'),
                     text_color=TEXT_PRI).pack(side='left')

        ctk.CTkFrame(about, height=1, fg_color=BORDER).pack(fill='x', padx=20)

        about_body = ctk.CTkFrame(about, fg_color='transparent')
        about_body.pack(fill='x', padx=20, pady=16)

        ctk.CTkLabel(about_body, text=PRODUCT_NAME,
                     text_color=TEXT_PRI,
                     font=(ui_font(), 15, 'bold')).pack(anchor='w')
        ctk.CTkLabel(
            about_body,
            text='UAV Browser  ·  ' + ' / '.join(SITES),
                     text_color=ACCENT,
                     font=(ui_font(), 12)).pack(anchor='w', pady=(6, 0))

        # Version badge
        ver_badge = ctk.CTkFrame(about_body, fg_color=BG_BADGE, corner_radius=4)
        ver_badge.pack(anchor='w', pady=(10, 0))
        ctk.CTkLabel(ver_badge, text=f'v{APP_VERSION}',
                     text_color=TEXT_SEC,
                     font=('Consolas', 10)).pack(padx=10, pady=4)

        ctk.CTkLabel(about_body, text=T('disclaimer'),
                     text_color=TEXT_DIM,
                     font=(ui_font(), 12)).pack(anchor='w', pady=(10, 0))

    # ── Browse logic ─────────────────────────────────────────────────
    def _load_categories(self):
        if self._is_closing:
            return
        _crumb("load_categories: site=%s" % self._site_key)
        self._page_req += 1
        my_req = self._page_req
        my_gen = self._build_gen
        site_key = self._site_key
        browser = SITES[site_key]['browser']
        missav_lang = T('missav_lang')
        supjav_lang = T('supjav_lang')

        def _fetch():
            failed = False
            try:
                if site_key == 'MissAV':
                    cats = browser.fetch_categories(lang=missav_lang)
                elif site_key == 'SupJav':
                    cats = browser.fetch_categories(lang=supjav_lang)
                else:
                    cats = browser.fetch_categories()
            except Exception:
                failed = True
                cats = []
            if not cats and hasattr(browser, 'HOMEPAGE_SECTIONS'):
                cats = [{'name': site_i18n.loc(site_i18n.CATEGORY_I18N, url, name),
                         'url': url, 'count': 0, 'section': True}
                        for name, url in browser.HOMEPAGE_SECTIONS]

            def _apply():
                if self._is_closing or my_req != self._page_req or my_gen != self._build_gen:
                    return
                self._categories = cats
                if cats and not failed:
                    self._current_base_url = cats[0]['url']
                    self._page = 1
                    self._last_loaded_page = 1
                    self._has_next = True
                    self._browse_blocked = False
                    self._browse_empty_message = ''
                    self._update_cat_menu([c['name'] for c in cats])
                    self._load_page()
                    return
                if cats:
                    self._current_base_url = cats[0]['url']
                    self._update_cat_menu([c['name'] for c in cats])
                else:
                    self._current_base_url = ''
                    self._cat_menu.configure(values=[])
                    self._cat_var.set('')
                self._videos = []
                self._has_next = False
                self._browse_blocked = False
                self._browse_empty_message = T('category_load_failed')
                self._status_lbl.configure(text=T('category_load_failed'))
                self._refresh_grid()

            self._ui(_apply, gen=my_gen)

        threading.Thread(target=_fetch, daemon=True).start()

    def _update_cat_menu(self, names: list[str]):
        self._cat_menu.configure(values=names)
        if names:
            self._cat_var.set(names[0])

    def _load_page(self):
        if not self._current_base_url:
            return
        if getattr(self, '_status_lbl', None) is not None:
            self._status_lbl.configure(text=T('loading_browse'))
        self._page_req += 1
        my_req = self._page_req
        my_gen = self._build_gen
        site_key = self._site_key
        browser = SITES[site_key]['browser']
        base = self._current_base_url
        page_snapshot = self._page
        if site_key == 'JableTV':
            if '?' in base:
                url = f'{base}&from={page_snapshot}'
            else:
                url = f'{base.rstrip("/")}/?from={page_snapshot}'
        else:
            url = browser.page_url(base, page_snapshot)

        def _fetch():
            blocked = False
            try:
                data = fetch_page_data(browser, url, cancel_check=lambda: (
                    self._is_closing or my_req != self._page_req
                    or my_gen != self._build_gen))
                videos = data.get('videos', [])
                error = data.get('error', '')
            except concurrent.futures.CancelledError:
                return
            except MirrorsBlockedError:
                blocked = True
                videos = []
                error = ''
            self._ui(
                lambda: self._apply_page(
                    my_req, videos, page_snapshot, blocked, my_gen, error),
                gen=my_gen)

        threading.Thread(target=_fetch, daemon=True).start()

    def _apply_page(self, req: int, videos: list[dict], page_snapshot: int,
                    blocked: bool = False, gen: int | None = None,
                    error: str = ''):
        if self._is_closing or req != self._page_req:
            return
        if gen is not None and gen != self._build_gen:
            return
        if error:
            self._page = self._last_loaded_page
            self._has_next = False
            self._browse_blocked = False
            self._browse_empty_message = f'{T("fetch_error")} · {error[:160]}'
            # Replace stale CF placeholders, but keep successfully loaded cards
            # when only the next-page request failed.
            if not self._videos:
                self._refresh_grid()
            self._page_lbl.configure(text=T('page_n', n=self._page))
            self._status_lbl.configure(text=self._browse_empty_message)
            return
        if not videos and page_snapshot > 1 and not blocked:
            self._page = self._last_loaded_page
            self._has_next = False
            self._page_lbl.configure(text=T('page_n', n=self._page))
            return
        self._videos = videos
        self._browse_blocked = blocked
        self._browse_empty_message = (
            f'{T("fetch_error")} · {error[:160]}' if error
            else '')
        self._has_next = bool(videos) and getattr(videos, 'has_next', True)
        if videos:
            self._last_loaded_page = page_snapshot
            self._page = page_snapshot
        _crumb("apply_page: %d videos -> refresh_grid" % len(videos))
        self._refresh_grid()
        _crumb("apply_page: grid refreshed")
        self._page_lbl.configure(text=T('page_n', n=self._page))
        self._status_lbl.configure(
            text=(T('mirrors_blocked') if blocked else
                  self._browse_empty_message or T('status_ready')))

    def _video_version_badge(self, url: str, title: str):
        url_l = (url or '').lower()
        title_l = (title or '').lower()
        path = url_l.split('?', 1)[0].rstrip('/')
        if ('uncensored-leak' in url_l or '無碼' in title_l or
                '无码' in title_l or 'uncensored' in title_l):
            return '無碼', '#C2410C'
        if ('chinese-subtitle' in url_l or path.endswith('-c') or
                '-c/' in url_l or '中文字幕' in title_l or '中字' in title_l):
            return '中字', '#0E7490'
        return None

    def _refresh_grid(self):
        try:
            for w in self._grid_scroll.winfo_children():
                w.destroy()
        except (AttributeError, tk.TclError):
            return
        self._card_widgets = {}
        self._grid_gen += 1
        gen = self._grid_gen
        build_gen = self._build_gen

        if not self._videos:
            if self._browse_blocked:
                msg = T('mirrors_blocked')
            else:
                msg = self._browse_empty_message or T('no_results')
            ctk.CTkLabel(self._grid_scroll, text=msg,
                         text_color=TEXT_DIM,
                         font=(ui_font(), 14)).pack(pady=40)
            return

        # Responsive card density: 2 compact / 3 default / 4 wide.
        columns = max(2, self._grid_columns)
        try:
            logical_width = self.winfo_width() / max(self._get_window_scaling(), 1.0)
        except Exception:
            logical_width = self.winfo_width()
        estimated_card_width = max(
            240, int((max(logical_width, 980) - 240) / columns) - 24)
        title_wrap = max(180, min(330, estimated_card_width - 34))
        row_frame = None
        for i, v in enumerate(self._videos):
            if i % columns == 0:
                row_frame = ctk.CTkFrame(self._grid_scroll, fg_color='transparent')
                row_frame.pack(fill='x', padx=14, pady=7)

            url = v.get('url', '')
            title = v.get('title', '')
            dur = v.get('duration', '')
            thumb_url = v.get('thumbnail', '')
            is_sel = url in self._selected_urls

            card = ctk.CTkFrame(row_frame, fg_color=ACCENT_DIM if is_sel else BG_CARD,
                                corner_radius=CARD_RADIUS,
                                border_width=2 if is_sel else 1,
                                border_color=ACCENT if is_sel else BORDER_CARD)
            card.pack(side='left', padx=7, pady=7, fill='x', expand=True)

            # Thumbnail placeholder (16:9)
            thumb_holder = ctk.CTkFrame(card, fg_color=BG_SIDEBAR,
                                         height=_THUMB_SIZE[1], corner_radius=6)
            thumb_holder.pack(fill='x', padx=10, pady=(10, 0))
            thumb_holder.pack_propagate(False)
            thumb_lbl = ctk.CTkLabel(thumb_holder, text=T('loading_browse'),
                                      text_color=TEXT_DIM,
                                      fg_color='transparent',
                                      font=(ui_font(), 11))
            thumb_lbl.pack(expand=True)

            # Duration badge
            if dur:
                dur_lbl = ctk.CTkLabel(thumb_holder, text=f' {dur} ',
                                        text_color='#FFFFFF',
                                        fg_color='#000000',
                                        corner_radius=4,
                                        font=('Consolas', 9, 'bold'))
                dur_lbl.place(relx=1.0, rely=1.0, anchor='se', x=-6, y=-6)

            # Title
            title_text = title[:72] + '...' if len(title) > 72 else title
            title_row = ctk.CTkFrame(card, fg_color='transparent')
            title_row.pack(fill='x', padx=12, pady=(10, 5))
            version_badge = self._video_version_badge(url, title)
            wrap = title_wrap - 44 if version_badge else title_wrap
            if version_badge:
                badge_text, badge_color = version_badge
                ctk.CTkLabel(title_row, text=badge_text,
                             text_color='#FFFFFF', fg_color=badge_color,
                             corner_radius=4, width=34, height=18,
                             font=(ui_font(), 11, 'bold')).pack(
                    side='left', padx=(0, 6), anchor='n')
            ctk.CTkLabel(title_row, text=title_text, text_color=TEXT_PRI,
                         font=(ui_font(), 11),
                         wraplength=wrap, justify='left').pack(
                side='left', fill='x', expand=True, anchor='w')

            # Bottom row
            bottom = ctk.CTkFrame(card, fg_color='transparent')
            bottom.pack(fill='x', padx=12, pady=(0, 12))

            sel_text = ('✓ ' + T('selected')) if is_sel else T('select')
            sel_btn = ctk.CTkButton(
                bottom, text=sel_text, width=76, height=30,
                corner_radius=CONTROL_RADIUS,
                fg_color=ACCENT if is_sel else 'transparent',
                border_width=0 if is_sel else 1,
                border_color=BORDER_HOVER,
                hover_color=ACCENT_HOVER if is_sel else BG_CARD_HOVER,
                text_color=('#FFFFFF', '#FFFFFF') if is_sel else TEXT_PRI,
                font=(ui_font(), 12, 'bold') if is_sel else (ui_font(), 10),
                command=lambda u=url: self._toggle_select(u)
            )
            sel_btn.pack(side='right')

            ctk.CTkButton(
                bottom, text=T('preview_browser'), width=112, height=30,
                corner_radius=CONTROL_RADIUS, fg_color='transparent',
                border_width=1, border_color=BORDER_HOVER,
                hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
                font=(ui_font(), 12),
                command=lambda u=url: self._preview_video(u),
            ).pack(side='right', padx=(0, 6))

            self._card_widgets[url] = {'card': card, 'sel_btn': sel_btn}

            # Clickable card
            def _bind_click(widget, video_url=url):
                widget.bind('<Button-1>', lambda e, u=video_url: self._toggle_select(u))
                widget.configure(cursor='hand2')
            _bind_click(card)
            _bind_click(thumb_holder)
            _bind_click(thumb_lbl)

            # Background thumbnail load
            if thumb_url:
                self._load_thumb_async(
                    thumb_url, thumb_lbl, gen, build_gen, self._site_key)
            else:
                thumb_lbl.configure(text=T('no_thumbnail'))

    def _load_thumb_async(self, thumb_url: str, label: ctk.CTkLabel,
                          gen: int, build_gen: int, site_key: str = ''):
        """Fetch thumbnail in a background thread; marshal result back to the
        main thread via .after() so Tk widget updates stay thread-safe.
        The gen counter prevents stale thumbs from polluting a newer page."""
        def _worker():
            if self._is_closing or gen != self._grid_gen or build_gen != self._build_gen:
                return
            img = _fetch_thumbnail(thumb_url, site_key)
            if img is None:
                def _apply_missing():
                    if (self._is_closing or gen != self._grid_gen or
                            build_gen != self._build_gen):
                        return
                    try:
                        if label.winfo_exists():
                            label.configure(text=T('no_thumbnail'), image=None)
                    except Exception:
                        pass
                self._ui(_apply_missing, gen=build_gen)
                return
            # Only apply if this label is still part of the current page.
            def _apply():
                if self._is_closing or gen != self._grid_gen or build_gen != self._build_gen:
                    return
                try:
                    if not label.winfo_exists():
                        return
                    ctk_img = ctk.CTkImage(light_image=img, dark_image=img,
                                            size=img.size)
                    label.configure(image=ctk_img, text='')
                    # Keep a reference on the widget so GC doesn't reclaim it
                    label._ctk_img_ref = ctk_img
                except Exception:
                    pass
            self._ui(_apply, gen=build_gen)
        try:
            self._thumb_executor.submit(_worker)
        except RuntimeError:
            pass

    def _source_subtitle_evidence_for_video(self, video: dict):
        candidate = dict(video or {})
        candidate['_site'] = self._site_key
        candidate['_source_listing_url'] = self._current_base_url
        return trusted_chinese_subtitle_evidence(candidate)

    def _preview_video(self, url: str):
        """Preview through the source site's browser player, without queuing."""
        try:
            opened = open_video_preview(url)
        except Exception:
            opened = False
        self._status_lbl.configure(
            text=T('preview_opened' if opened else 'preview_failed'))

    def _toggle_select(self, url: str):
        if url in self._selected_urls:
            self._selected_urls.discard(url)
            self._selected_videos.pop(url, None)
            self._selected_source_subtitle_evidence.pop(url, None)
        else:
            self._selected_urls.add(url)
            video = next(
                (item for item in self._videos
                if item.get('url', '') == url),
                {'url': url},
            )
            self._selected_videos[url] = dict(video)
            evidence = self._source_subtitle_evidence_for_video(video)
            if evidence:
                self._selected_source_subtitle_evidence[url] = evidence
        # Update the specific card in-place (no full grid rebuild)
        w = self._card_widgets.get(url)
        if w:
            is_sel = url in self._selected_urls
            try:
                w['card'].configure(
                    fg_color=ACCENT_DIM if is_sel else BG_CARD,
                    border_width=2 if is_sel else 1,
                    border_color=ACCENT if is_sel else BORDER_CARD)
                w['sel_btn'].configure(
                    text=('✓ ' + T('selected')) if is_sel else T('select'),
                    fg_color=ACCENT if is_sel else 'transparent',
                    border_width=0 if is_sel else 1,
                    hover_color=ACCENT_HOVER if is_sel else BG_CARD_HOVER,
                    text_color=WHITE if is_sel else TEXT_PRI,
                    font=(ui_font(), 12, 'bold') if is_sel else (ui_font(), 10))
            except Exception:
                pass
        self._update_selection_count()

    def _update_selection_count(self):
        n = len(self._selected_urls)
        page_selected = sum(
            1 for video in self._videos
            if video.get('url', '') in self._selected_urls)
        self._sel_lbl.configure(
            text=T('selection_count', selected=n, page=page_selected),
            text_color=ACCENT if n else TEXT_SEC)

    def _set_card_selected(self, url: str, is_sel: bool):
        w = self._card_widgets.get(url)
        if not w:
            return
        try:
            w['card'].configure(
                fg_color=ACCENT_DIM if is_sel else BG_CARD,
                border_width=2 if is_sel else 1,
                border_color=ACCENT if is_sel else BORDER_CARD)
            w['sel_btn'].configure(
                text=('✓ ' + T('selected')) if is_sel else T('select'),
                fg_color=ACCENT if is_sel else 'transparent',
                border_width=0 if is_sel else 1,
                hover_color=ACCENT_HOVER if is_sel else BG_CARD_HOVER,
                text_color=WHITE if is_sel else TEXT_PRI,
                font=(ui_font(), 12, 'bold') if is_sel else (ui_font(), 10))
        except Exception:
            pass

    def _clear_selection_in_place(self):
        scan = getattr(self, '_selection_scan_cancel', None)
        if scan is not None:
            scan.set()
        selected = list(self._selected_urls)
        self._selected_urls.clear()
        self._selected_videos.clear()
        self._selected_source_subtitle_evidence.clear()
        for url in selected:
            self._set_card_selected(url, False)
        self._update_selection_count()

    def _goto_page(self, p: int):
        if p < 1:
            return
        if p > self._page and not self._has_next:
            return
        self._page = p
        self._load_page()

    def _jump_to_page(self):
        """Jump to page number entered in the page-jump field."""
        try:
            p = int(self._page_jump_var.get().strip())
            if p >= 1 and not (p > self._page and not self._has_next):
                self._goto_page(p)
        except (ValueError, TypeError):
            pass
        self._page_jump_var.set('')

    def _select_all_on_page(self):
        """Select all videos currently displayed on the page."""
        for v in self._videos:
            url = v.get('url', '')
            if url:
                self._selected_urls.add(url)
                # Assignment refreshes metadata without changing the original
                # insertion order when a selected card is visited again.
                self._selected_videos[url] = dict(v)
                evidence = self._source_subtitle_evidence_for_video(v)
                if evidence:
                    self._selected_source_subtitle_evidence[url] = evidence
                self._set_card_selected(url, True)
        self._update_selection_count()

    def _select_all_results(self):
        """Fetch and select every unique result from the current listing."""
        if self._select_all_running or not self._current_base_url:
            return
        self._select_all_running = True
        site_key = self._site_key
        browser = SITES[site_key]['browser']
        base_url = self._current_base_url
        build_gen = self._build_gen
        cancel = threading.Event()
        self._selection_scan_cancel = cancel

        def _cancelled():
            return (cancel.is_set() or self._is_closing or
                    build_gen != self._build_gen or
                    self._site_key != site_key or
                    self._current_base_url != base_url)

        def _page_url(page):
            if site_key == 'JableTV':
                if page <= 1:
                    return base_url
                if '?' in base_url:
                    return f'{base_url}&from={page}'
                return f'{base_url.rstrip("/")}/?from={page}'
            return browser.page_url(base_url, page)

        def _worker():
            selected: dict[str, dict] = {}
            evidence: dict[str, tuple[str, ...]] = {}
            page = 1
            reason = ''
            fingerprints = set()
            while not _cancelled():
                try:
                    videos = (browser.fetch_page(_page_url(page), cancel_check=_cancelled)
                              if site_key == 'Huangguo'
                              else browser.fetch_page(_page_url(page)))
                except concurrent.futures.CancelledError:
                    reason = T('selection_scan_cancelled')
                    break
                except MirrorsBlockedError:
                    reason = T('mirrors_blocked')
                    break
                except Exception as exc:
                    print(f'[select all results] page {page}: {exc}', flush=True)
                    reason = T('fetch_error')
                    break
                if not videos:
                    break
                fingerprint = frozenset(
                    str(video.get('url', '')) for video in videos)
                if fingerprint in fingerprints:
                    reason = T('selection_scan_repeated')
                    break
                fingerprints.add(fingerprint)
                before = len(selected)
                for video in videos:
                    url = video.get('url', '')
                    if not url or not M3U8Sites.VaildateUrl(url):
                        continue
                    selected.setdefault(url, dict(video))
                    candidate = dict(video)
                    candidate['_site'] = site_key
                    candidate['_source_listing_url'] = base_url
                    source = trusted_chinese_subtitle_evidence(candidate)
                    if source:
                        evidence[url] = source
                count = len(selected)
                self._ui(lambda p=page, n=count: self._status_lbl.configure(
                    text=T('selecting_all_results', page=p, count=n)),
                    gen=build_gen)
                if len(selected) == before:
                    reason = T('selection_scan_repeated')
                    break
                if not getattr(videos, 'has_next', True):
                    break
                page += 1
                # Small, cancelable listing pacing; no arbitrary page ceiling.
                for _ in range(3):
                    if _cancelled():
                        break
                    time.sleep(0.1)

            if _cancelled():
                reason = T('selection_scan_cancelled')
            self._select_all_running = False

            def _apply():
                if (self._is_closing or build_gen != self._build_gen or
                        getattr(self, '_selection_scan_cancel', None) is not cancel or
                        self._site_key != site_key or
                        self._current_base_url != base_url):
                    return
                # Clear selection cancels the scan, not merely its display.
                for url, video in (() if cancel.is_set() else selected.items()):
                    self._selected_urls.add(url)
                    self._selected_videos[url] = video
                    if url in evidence:
                        self._selected_source_subtitle_evidence[url] = evidence[url]
                    self._set_card_selected(url, True)
                self._update_selection_count()
                self._status_lbl.configure(
                    text=(T('selection_all_partial', count=len(selected), reason=reason)
                          if reason else
                          T('selection_all_done', count=len(selected))))

            self._ui(_apply, gen=build_gen)

        threading.Thread(target=_worker, daemon=True).start()

    def _hanime_filters_active(self) -> bool:
        return any(
            self._hanime_filter_state.get(key)
            for key in ('query', 'genre', 'sort', 'date', 'duration', 'tags')
        )

    def _refresh_hanime_filter_button(self):
        button = getattr(self, '_hanime_filter_btn', None)
        if button is None:
            return
        active = self._hanime_filters_active()
        try:
            button.configure(
                text=(T('hanime_filter_active') if active else
                      T('hanime_filter_button')),
                fg_color=ACCENT_DIM if active else 'transparent',
                border_color=ACCENT if active else BORDER_HOVER,
                text_color=ACCENT if active else TEXT_PRI,
            )
        except tk.TclError:
            pass

    def _sync_hanime_filter_button_visibility(self):
        box = getattr(self, '_hanime_filter_box', None)
        if box is None:
            return
        try:
            if self._site_key == 'Hanime1':
                if not box.winfo_manager():
                    box.pack(side='left', padx=(10, 0))
                self._refresh_hanime_filter_button()
            else:
                box.pack_forget()
        except tk.TclError:
            pass

    def _reset_hanime_filter_state(self):
        self._hanime_filter_state = {
            'query': '', 'genre': '', 'sort': '', 'date': '',
            'duration': '', 'tags': (),
        }
        self._refresh_hanime_filter_button()

    def _apply_hanime_filter_state(self):
        state = self._hanime_filter_state
        self._current_base_url = Hanime1Browser.filter_url(
            query=state.get('query', ''),
            genre=state.get('genre', ''),
            sort=state.get('sort', ''),
            date=state.get('date', ''),
            duration=state.get('duration', ''),
            tags=state.get('tags', ()),
        )
        self._page = 1
        self._last_loaded_page = 1
        self._has_next = True
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._selected_urls.clear()
        self._selected_videos.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        self._search_var.set(state.get('query', ''))
        self._cat_var.set(T('hanime_filter_result'))
        self._refresh_hanime_filter_button()
        self._load_page()

    def _open_hanime_filters(self):
        if self._site_key != 'Hanime1':
            return
        existing = self._hanime_filter_popup
        try:
            if existing is not None and existing.winfo_exists():
                existing.focus_force()
                return
        except tk.TclError:
            pass

        catalog = Hanime1Browser.filter_catalog()
        popup = ctk.CTkToplevel(self)
        self._hanime_filter_popup = popup
        popup.title(T('hanime_filter_title'))
        popup.geometry('900x720')
        popup.minsize(760, 560)
        popup.transient(self)
        popup.configure(fg_color=BG_DARK)
        popup.grid_columnconfigure(0, weight=1)
        popup.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(popup, fg_color=BG_CARD, corner_radius=0)
        header.grid(row=0, column=0, sticky='ew')
        ctk.CTkLabel(
            header, text=T('hanime_filter_title'), text_color=TEXT_PRI,
            font=(ui_font(), 18, 'bold')).pack(
                anchor='w', padx=22, pady=(18, 4))
        ctk.CTkLabel(
            header, text=T('hanime_filter_desc'), text_color=TEXT_DIM,
            font=(ui_font(), 12), justify='left', wraplength=840).pack(
                anchor='w', padx=22, pady=(0, 16))

        fields = ctk.CTkFrame(
            popup, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD)
        fields.grid(row=1, column=0, padx=18, pady=(16, 6), sticky='ew')
        for column in (1, 3):
            fields.grid_columnconfigure(column, weight=1)

        any_value = T('hanime_filter_any')
        state = self._hanime_filter_state
        query_var = tk.StringVar(
            value=state.get('query') or self._search_var.get().strip())
        genre_var = tk.StringVar(value=state.get('genre') or any_value)
        sort_var = tk.StringVar(value=state.get('sort') or any_value)
        date_var = tk.StringVar(value=state.get('date') or any_value)
        duration_var = tk.StringVar(value=state.get('duration') or any_value)

        def add_entry(row, column, label_key, variable):
            ctk.CTkLabel(
                fields, text=T(label_key), text_color=TEXT_SEC,
                font=(ui_font(), 12, 'bold'), anchor='w').grid(
                    row=row, column=column, padx=(14, 8), pady=7,
                    sticky='w')
            entry = ctk.CTkEntry(
                fields, textvariable=variable, height=34,
                corner_radius=CONTROL_RADIUS, fg_color=BG_INPUT,
                border_color=BORDER, border_width=1,
                text_color=TEXT_PRI, font=(ui_font(), 12))
            entry.grid(
                row=row, column=column + 1, padx=(0, 14), pady=7,
                sticky='ew')
            return entry

        def add_menu(row, column, label_key, variable, values):
            ctk.CTkLabel(
                fields, text=T(label_key), text_color=TEXT_SEC,
                font=(ui_font(), 12, 'bold'), anchor='w').grid(
                    row=row, column=column, padx=(14, 8), pady=7,
                    sticky='w')
            menu = ctk.CTkOptionMenu(
                fields, variable=variable, values=[any_value, *values],
                height=34, corner_radius=CONTROL_RADIUS,
                fg_color=BG_INPUT, button_color=BORDER_HOVER,
                button_hover_color=ACCENT, text_color=TEXT_PRI,
                dropdown_fg_color=BG_CARD,
                dropdown_hover_color=BG_CARD_HOVER,
                dropdown_text_color=TEXT_PRI,
                font=(ui_font(), 11), dropdown_font=(ui_font(), 11))
            menu.grid(
                row=row, column=column + 1, padx=(0, 14), pady=7,
                sticky='ew')
            return menu

        query_entry = add_entry(
            0, 0, 'hanime_filter_query', query_var)
        add_menu(0, 2, 'hanime_filter_genre', genre_var,
                 list(catalog['genres']))
        add_menu(1, 0, 'hanime_filter_sort', sort_var,
                 list(catalog['sorts']))
        add_menu(1, 2, 'hanime_filter_date', date_var,
                 list(catalog['dates']))
        add_menu(2, 0, 'hanime_filter_duration', duration_var,
                 list(catalog['durations']))

        tags_card = ctk.CTkFrame(
            popup, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
            border_width=1, border_color=BORDER_CARD)
        tags_card.grid(row=2, column=0, padx=18, pady=6, sticky='nsew')
        tags_card.grid_columnconfigure(0, weight=1)
        tags_card.grid_rowconfigure(1, weight=1)

        tags_header = ctk.CTkFrame(tags_card, fg_color='transparent')
        tags_header.grid(row=0, column=0, padx=12, pady=(10, 6), sticky='ew')
        ctk.CTkLabel(
            tags_header, text=T('hanime_filter_tags'), text_color=TEXT_PRI,
            font=(ui_font(), 12, 'bold')).pack(side='left')
        selected_count = ctk.CTkLabel(
            tags_header, text='', text_color=ACCENT,
            font=(ui_font(), 11, 'bold'))
        selected_count.pack(side='left', padx=(10, 0))
        tag_search_var = tk.StringVar()
        ctk.CTkEntry(
            tags_header, textvariable=tag_search_var,
            placeholder_text=T('hanime_filter_tag_search'), width=260,
            height=32, corner_radius=CONTROL_RADIUS, fg_color=BG_INPUT,
            border_color=BORDER, border_width=1, text_color=TEXT_PRI,
            font=(ui_font(), 12)).pack(side='right')

        tag_scroll = ScrollableFrame(
            tags_card, fg_color='transparent', corner_radius=0,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=BORDER_HOVER)
        tag_scroll.grid(row=1, column=0, padx=8, pady=(0, 8), sticky='nsew')

        selected_tags = set(state.get('tags') or ())
        tag_vars = {
            tag: tk.BooleanVar(value=tag in selected_tags)
            for tag in catalog['tags']
        }
        group_key = {
            'features': 'st_hanime_tags_features',
            'relationships': 'st_hanime_tags_relationships',
            'roles': 'st_hanime_tags_roles',
            'characters': 'st_hanime_tags_characters',
            'appearance': 'st_hanime_tags_appearance',
            'clothing': 'st_hanime_tags_clothing',
            'locations': 'st_hanime_tags_locations',
            'themes': 'st_hanime_tags_themes',
            'acts': 'st_hanime_tags_acts',
        }
        grouped_names = {
            tag for _group, tags in HANIME1_FILTER_TAG_GROUPS for tag in tags
        }
        tag_groups = list(HANIME1_FILTER_TAG_GROUPS)
        extra_tags = tuple(
            tag for tag in catalog['tags'] if tag not in grouped_names)
        if extra_tags:
            tag_groups.append(('other', extra_tags))
        render_after = [None]

        def update_selected_count():
            count = sum(var.get() for var in tag_vars.values())
            selected_count.configure(
                text=T('hanime_filter_selected_tags', count=count))

        def render_tags(*_args):
            render_after[0] = None
            needle = tag_search_var.get().strip().casefold()
            for child in tag_scroll.winfo_children():
                child.destroy()
            for group_id, tags in tag_groups:
                visible = [
                    tag for tag in tags
                    if tag in tag_vars and
                    (not needle or needle in tag.casefold())
                ]
                if not visible:
                    continue
                group = ctk.CTkFrame(
                    tag_scroll, fg_color=BG_SECTION, corner_radius=8,
                    border_width=1, border_color=BORDER_CARD)
                group.pack(fill='x', padx=3, pady=4)
                ctk.CTkLabel(
                    group,
                    text=(T(group_key[group_id]) if group_id in group_key
                          else T('hanime_filter_other_tags')),
                    text_color=TEXT_SEC,
                    font=(ui_font(), 12, 'bold')).pack(
                        anchor='w', padx=10, pady=(8, 4))
                grid = ctk.CTkFrame(group, fg_color='transparent')
                grid.pack(fill='x', padx=8, pady=(0, 8))
                for column in range(3):
                    grid.grid_columnconfigure(column, weight=1)
                for index, tag in enumerate(visible):
                    ctk.CTkCheckBox(
                        grid, text=tag, variable=tag_vars[tag],
                        height=26, checkbox_width=17, checkbox_height=17,
                        corner_radius=4, border_width=1,
                        fg_color=ACCENT, hover_color=ACCENT_HOVER,
                        border_color=BORDER_HOVER, checkmark_color=WHITE,
                        text_color=TEXT_SEC, font=(ui_font(), 11),
                        command=update_selected_count).grid(
                            row=index // 3, column=index % 3, sticky='w',
                            padx=6, pady=2)

        def schedule_render(*_args):
            if render_after[0] is not None:
                try:
                    popup.after_cancel(render_after[0])
                except tk.TclError:
                    pass
            render_after[0] = popup.after(120, render_tags)

        tag_search_var.trace_add('write', schedule_render)
        render_tags()
        update_selected_count()

        footer = ctk.CTkFrame(popup, fg_color=BG_CARD, corner_radius=0)
        footer.grid(row=3, column=0, sticky='ew')

        def close_popup():
            try:
                popup.destroy()
            except tk.TclError:
                pass
            self._hanime_filter_popup = None

        def clear_form():
            query_var.set('')
            genre_var.set(any_value)
            sort_var.set(any_value)
            date_var.set(any_value)
            duration_var.set(any_value)
            tag_search_var.set('')
            for variable in tag_vars.values():
                variable.set(False)
            update_selected_count()

        def selected_value(variable):
            value = variable.get().strip()
            return '' if value == any_value else value

        def apply_filter():
            self._hanime_filter_state = {
                'query': query_var.get().strip(),
                'genre': selected_value(genre_var),
                'sort': selected_value(sort_var),
                'date': selected_value(date_var),
                'duration': selected_value(duration_var),
                'tags': tuple(
                    tag for tag, variable in tag_vars.items()
                    if variable.get()),
            }
            close_popup()
            self._apply_hanime_filter_state()

        ctk.CTkButton(
            footer, text=T('hanime_filter_apply'), width=116, height=38,
            corner_radius=CONTROL_RADIUS, fg_color=ACCENT,
            hover_color=ACCENT_HOVER, text_color=WHITE,
            font=(ui_font(), 12, 'bold'), command=apply_filter).pack(
                side='right', padx=(8, 18), pady=12)
        ctk.CTkButton(
            footer, text=T('hanime_filter_reset'), width=92, height=38,
            corner_radius=CONTROL_RADIUS, fg_color='transparent',
            border_width=1, border_color=BORDER_HOVER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_PRI,
            font=(ui_font(), 12), command=clear_form).pack(
                side='right', pady=12)
        ctk.CTkButton(
            footer, text=T('st_calendar_cancel'), width=92, height=38,
            corner_radius=CONTROL_RADIUS, fg_color='transparent',
            border_width=1, border_color=BORDER,
            hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
            font=(ui_font(), 12), command=close_popup).pack(
                side='right', padx=(0, 8), pady=12)

        popup.protocol('WM_DELETE_WINDOW', close_popup)
        query_entry.focus_set()
        popup.update_idletasks()
        x = self.winfo_rootx() + max(
            0, (self.winfo_width() - popup.winfo_width()) // 2)
        y = self.winfo_rooty() + max(
            0, (self.winfo_height() - popup.winfo_height()) // 3)
        popup.geometry(f'+{x}+{y}')

    def _on_site_change(self, val):
        self._site_key = val
        self._reset_hanime_filter_state()
        self._sync_hanime_filter_button_visibility()
        self._categories.clear()
        self._selected_urls.clear()
        self._selected_videos.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        self._rebuild_sidebar()
        self._load_categories()

    def _on_cat_change(self, val):
        idx = next((i for i, c in enumerate(self._categories)
                    if c['name'] == val), -1)
        if idx < 0:
            return
        if self._site_key == 'Hanime1':
            self._reset_hanime_filter_state()
        self._current_base_url = self._categories[idx]['url']
        self._page = 1
        self._last_loaded_page = 1
        self._has_next = True
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._selected_urls.clear()
        self._selected_videos.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        self._load_page()

    def _on_search(self):
        q = self._search_var.get().strip()
        if not q:
            return
        from urllib.parse import quote
        if self._site_key == 'JableTV':
            # JableTV does not expose language-specific listing/search variants.
            self._current_base_url = f'https://jable.tv/search/?q={quote(q, safe="")}'
        elif self._site_key == 'SupJav':
            self._current_base_url = SupJavBrowser.search_url(q, lang=T('supjav_lang'))
        elif self._site_key == 'Hanime1':
            self._hanime_filter_state['query'] = q
            self._apply_hanime_filter_state()
            return
        elif self._site_key == 'Huangguo':
            self._current_base_url = HuangguoBrowser.search_url(q)
        else:
            lang = T('missav_lang')
            eq = quote(q, safe='')
            if lang:
                self._current_base_url = f'https://missav.ai/{lang}/search/{eq}'
            else:
                self._current_base_url = f'https://missav.ai/search/{eq}'
        self._page = 1
        self._last_loaded_page = 1
        self._has_next = True
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._selected_urls.clear()
        self._selected_videos.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        self._load_page()

    def _on_tag_click(self, url: str, name: str):
        self._current_base_url = url
        self._page = 1
        self._last_loaded_page = 1
        self._has_next = True
        self._browse_blocked = False
        self._browse_empty_message = ''
        self._selected_urls.clear()
        self._selected_videos.clear()
        self._selected_source_subtitle_evidence.clear()
        self._update_selection_count()
        self._cat_var.set(f'🏷 {name}')
        self._load_page()

    # ── Sidebar ──────────────────────────────────────────────────────
    def _rebuild_sidebar(self):
        for w in self._sidebar.winfo_children():
            w.destroy()

        ctk.CTkLabel(self._sidebar, text=T('sidebar_title'),
                     text_color=ACCENT,
                     font=(ui_font(), 14, 'bold')).pack(
            anchor='w', padx=14, pady=(14, 10))

        # Subtle divider
        ctk.CTkFrame(self._sidebar, height=1,
                     fg_color=BORDER).pack(fill='x', padx=8, pady=(0, 6))

        if self._site_key != 'JableTV':
            ctk.CTkLabel(self._sidebar, text=T('tags_jable_only'),
                         text_color=TEXT_DIM,
                         font=(ui_font(), 12)).pack(pady=20)
            return

        tags = JableTVBrowser.SIDEBAR_TAGS
        for group_name, tag_list in tags.items():
            expanded = self._sidebar_expanded.get(group_name, False)
            display_group_name = site_i18n.loc(site_i18n.TAG_GROUPS, group_name, group_name)

            # Group header button
            arrow = '▾' if expanded else '▸'
            hdr = ctk.CTkButton(
                self._sidebar,
                text=f'{arrow} {display_group_name} ({len(tag_list)})',
                fg_color='transparent', hover_color=BG_CARD_HOVER,
                text_color=TEXT_SEC, anchor='w',
                font=(ui_font(), 12, 'bold'),
                height=30, corner_radius=8,
                command=lambda g=group_name: self._toggle_group(g))
            hdr.pack(fill='x', padx=6, pady=1)

            if expanded:
                for name, slug in tag_list:
                    tag_url = JableTVBrowser.tag_url(slug)
                    display_name = site_i18n.loc(site_i18n.TAGS, slug, name)
                    btn = ctk.CTkButton(
                        self._sidebar, text=display_name,
                        fg_color='transparent', hover_color=BG_CARD_HOVER,
                        text_color=TEXT_SEC, anchor='w',
                        font=(ui_font(), 12),
                        height=26, corner_radius=8,
                        command=lambda u=tag_url, n=display_name: self._on_tag_click(u, n))
                    btn.pack(fill='x', padx=(18, 6), pady=0)

    def _toggle_group(self, group: str):
        self._sidebar_expanded[group] = not self._sidebar_expanded.get(group, False)
        self._rebuild_sidebar()

    # ── Download actions ─────────────────────────────────────────────
    def _review_selected(self, start_download: bool = False):
        ordered = list(self._selected_videos) or list(self._selected_urls)
        if not ordered:
            self._status_lbl.configure(text=T('selection_preview_empty'))
            return
        popup = ctk.CTkToplevel(self)
        popup.title(T('selection_preview_title'))
        popup.geometry('760x620')
        popup.minsize(620, 460)
        popup.transient(self)
        popup.configure(fg_color=BG_DARK)

        header = ctk.CTkFrame(popup, fg_color=BG_SECTION, corner_radius=0)
        header.pack(fill='x')
        ctk.CTkLabel(
            header, text=T('selection_preview_title'), text_color=TEXT_PRI,
            font=(ui_font(), 17, 'bold')).pack(
                anchor='w', padx=20, pady=(16, 2))
        ctk.CTkLabel(
            header, text=T('selection_preview_desc', count=len(ordered)),
            text_color=TEXT_DIM, font=(ui_font(), 12)).pack(
                anchor='w', padx=20, pady=(0, 14))

        options = ctk.CTkFrame(popup, fg_color=BG_CARD)
        options.pack(fill='x', padx=16, pady=12)
        resolution_var = ctk.StringVar(value=self._resolution_label())
        template_var = ctk.StringVar(value=config.get_filename_template())
        ctk.CTkLabel(
            options, text=T('selection_preview_resolution'),
            text_color=TEXT_SEC, font=(ui_font(), 12, 'bold')).grid(
                row=0, column=0, padx=(14, 8), pady=12, sticky='w')
        ctk.CTkOptionMenu(
            options, values=self._resolution_values(),
            variable=resolution_var, width=140, height=32,
            fg_color=BG_INPUT, button_color=BORDER_HOVER,
            button_hover_color=ACCENT,
            dropdown_fg_color=BG_CARD).grid(
                row=0, column=1, padx=(0, 18), pady=12, sticky='w')
        ctk.CTkLabel(
            options, text=T('selection_preview_template'),
            text_color=TEXT_SEC, font=(ui_font(), 12, 'bold')).grid(
                row=0, column=2, padx=(0, 8), pady=12, sticky='w')
        template_entry = ctk.CTkEntry(
            options, textvariable=template_var, height=32,
            fg_color=BG_INPUT, border_color=BORDER,
            text_color=TEXT_PRI)
        template_entry.grid(
            row=0, column=3, padx=(0, 14), pady=12, sticky='ew')
        options.grid_columnconfigure(3, weight=1)

        listing = ScrollableFrame(
            popup, fg_color=BG_DARK, corner_radius=0,
            scrollbar_button_color=BORDER)
        listing.pack(fill='both', expand=True, padx=16)
        choices = {
            url: ctk.BooleanVar(value=True) for url in ordered
        }
        for url in ordered[:200]:
            video = self._selected_videos.get(url, {})
            enabled = choices[url]
            row = ctk.CTkFrame(
                listing, fg_color=BG_CARD, corner_radius=8,
                border_width=1, border_color=BORDER_CARD)
            row.pack(fill='x', pady=4)
            ctk.CTkCheckBox(
                row, text='', variable=enabled, width=24,
                fg_color=ACCENT, hover_color=ACCENT_HOVER).pack(
                    side='left', padx=(12, 6), pady=10)
            labels = ctk.CTkFrame(row, fg_color='transparent')
            labels.pack(side='left', fill='x', expand=True, pady=8)
            title = str(video.get('title') or url.rstrip('/').split('/')[-1])
            ctk.CTkLabel(
                labels, text=title, text_color=TEXT_PRI,
                font=(ui_font(), 12, 'bold'), anchor='w').pack(fill='x')
            ctk.CTkLabel(
                labels,
                text=f'{site_name(url)} · {video_code(url, title)} · {url}',
                text_color=TEXT_DIM, font=('Consolas', 8),
                anchor='w').pack(fill='x', pady=(2, 0))
        if len(ordered) > 200:
            ctk.CTkLabel(
                listing,
                text=T('selection_preview_more', count=len(ordered) - 200),
                text_color=TEXT_DIM, font=(ui_font(), 12)).pack(
                    anchor='w', padx=12, pady=10)

        footer = ctk.CTkFrame(popup, fg_color=BG_HEADER, corner_radius=0)
        footer.pack(fill='x', pady=(12, 0))

        def _commit(download):
            keep = {url for url, variable in choices.items() if variable.get()}
            for url in list(self._selected_urls):
                if url not in keep:
                    self._selected_urls.discard(url)
                    self._selected_videos.pop(url, None)
                    self._selected_source_subtitle_evidence.pop(url, None)
            if not keep:
                popup.destroy()
                self._update_selection_count()
                return
            if download and not self._preflight_download_destination():
                return
            resolution = self._resolution_pref_from_label(
                resolution_var.get())
            template = config.normalize_filename_template(
                template_var.get())
            due = next_schedule_epoch(config.get_download_schedule())
            if download:
                self._download_selected(
                    resolution, template, not_before=due)
            else:
                self._add_selected_to_queue(resolution, template)
            popup.destroy()

        ctk.CTkButton(
            footer, text=T('selection_preview_cancel'), width=96,
            height=36, fg_color='transparent', border_width=1,
            border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_SEC, command=popup.destroy).pack(
                side='left', padx=16, pady=12)
        secondary_text = (
            T('selection_preview_add') if start_download
            else T('selection_preview_download'))
        secondary_action = (False if start_download else True)
        ctk.CTkButton(
            footer, text=secondary_text, width=132, height=36,
            fg_color='transparent', border_width=1,
            border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRI,
            command=lambda: _commit(secondary_action)).pack(
                side='right', padx=(0, 8), pady=12)
        primary_text = (
            T('selection_preview_download') if start_download
            else T('selection_preview_add'))
        ctk.CTkButton(
            footer, text=primary_text, width=142, height=36,
            fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color=WHITE,
            command=lambda: _commit(start_download)).pack(
                side='right', padx=(0, 8), pady=12)
        popup.grab_set()
        popup.focus_force()

    def _preflight_download_destination(self) -> bool:
        minimum = config.get_minimum_free_gb()
        result = storage_preflight(
            self._dest_var.get() or 'download',
            minimum_free_bytes=int(minimum * 1024 ** 3))
        if result.ok:
            config.set_download_directory(result.path)
            return True
        if result.error == 'low_space':
            message = T(
                'disk_low_space', free=f'{result.free_bytes / 1024 ** 3:.2f}',
                minimum=f'{minimum:.2f}')
        else:
            message = T('disk_preflight_failed', error=result.error)
        self._status_lbl.configure(text=message)
        messagebox.showerror(T('open_folder_failed_title'), message)
        return False

    def _queue_selected(
            self, *, start_download: bool, resolution: str = '',
            filename_template: str = '', not_before: float = 0):
        dest = self._dest_var.get() or 'download'
        requested = added = duplicates = unsupported = started = 0
        ordered = list(self._selected_videos) or list(self._selected_urls)
        for url in ordered:
            requested += 1
            if M3U8Sites.VaildateUrl(url):
                video = self._selected_videos.get(url, {})
                contains = getattr(self._dlmgr, 'contains', None)
                existed = bool(contains(url)) if callable(contains) else False
                self._dlmgr.add_item(
                    url, name=str(video.get('title') or ''),
                    state='等待中', dest=dest,
                    source_subtitle_evidence=(
                        self._selected_source_subtitle_evidence.get(
                            url, ())),
                    resolution=resolution,
                    filename_template=filename_template,
                    thumbnail=str(video.get('thumbnail') or ''),
                    site=self._site_key)
                if existed:
                    duplicates += 1
                else:
                    added += 1
                if start_download:
                    try:
                        accepted = self._dlmgr.enqueue(
                            url, dest, not_before=not_before)
                    except TypeError:
                        accepted = self._dlmgr.enqueue(url, dest)
                    if accepted is not False:
                        started += 1
            else:
                unsupported += 1
                print(f'[queue] unsupported selected URL: {url}')
        self._clear_selection_in_place()
        return QueueAddSummary(
            requested=requested, added=added, duplicates=duplicates,
            unsupported=unsupported, started=started)

    def _show_queue_summary(self, summary: QueueAddSummary, started=False):
        key = 'queue_started_summary' if started else 'queue_summary'
        text = T(
            key, added=summary.added, started=summary.started,
            duplicates=summary.duplicates,
            unsupported=summary.unsupported)
        label = getattr(self, '_status_lbl', None)
        if label is not None:
            try:
                label.configure(text=text)
            except Exception:
                pass
        print(text, flush=True)

    def _add_selected_to_queue(
            self, resolution: str = '', filename_template: str = ''):
        summary = ModernApp._queue_selected(
            self, start_download=False, resolution=resolution,
            filename_template=filename_template)
        ModernApp._show_queue_summary(self, summary, started=False)
        return summary

    def _download_selected(
            self, resolution: str = '', filename_template: str = '',
            not_before: float = 0):
        summary = ModernApp._queue_selected(
            self, start_download=True, resolution=resolution,
            filename_template=filename_template, not_before=not_before)
        ModernApp._show_queue_summary(self, summary, started=True)
        return summary

    def _download_url(self):
        url = self._dl_url_var.get().strip()
        if not url:
            return
        if not self._preflight_download_destination():
            return
        resolution = config.get_resolution_pref()
        filename_template = config.get_filename_template()
        due = next_schedule_epoch(config.get_download_schedule())
        # Direct video URL
        if M3U8Sites.VaildateUrl(url):
            dest = self._dest_var.get() or 'download'
            self._dlmgr.add_item(
                url, state='等待中', dest=dest, resolution=resolution,
                filename_template=filename_template)
            self._dlmgr.enqueue(url, dest, not_before=due)
            self._dl_url_var.set('')
            return
        # Listing / actress / category URL — crawl all videos
        if self._is_listing_url(url):
            self._dl_url_var.set('')
            self._status_lbl.configure(text=T('crawling_url'))
            dest = self._dest_var.get() or 'download'
            threading.Thread(
                target=self._crawl_listing,
                args=(url, dest, resolution, filename_template, due),
                daemon=True).start()
            return
        self._status_lbl.configure(text=T('url_not_supported'))
        print(T('url_not_supported') + f': {url}')

    def _is_listing_url(self, url: str) -> bool:
        """Check if URL is a supported listing/category/actress page."""
        if HuangguoBrowser.is_listing_url(url):
            return True
        if re.match(r'https://(?:www\.)?supjav\.com/(?:(?:zh|ja)/)?\d+\.html$', url):
            return False
        if SiteHanime1.validate_url(url):
            return False
        return (bool(re.match(r'https://(?:www\.)?(?:jable\.tv|fs1\.app)/', url)) or
                bool(re.match(r'https://(?:www\.)?(?:missav\.(?:ai|ws|live)|missav123\.com)/', url)) or
                bool(re.match(r'https://(?:www\.)?supjav\.com/', url)) or
                bool(re.match(r'https://(?:www\.)?hanime1\.me/', url)))

    def _crawl_listing(
            self, url: str, dest: str, resolution: str = '',
            filename_template: str = '', not_before: float = 0):
        """Crawl a listing URL across all pages; add every video to the queue."""
        gen = self._build_gen
        seen: set[str] = set()
        is_jable = bool(re.match(r'https://(?:www\.)?(?:jable\.tv|fs1\.app)/', url))
        is_supjav = bool(re.match(r'https://(?:www\.)?supjav\.com/', url))
        is_hanime1 = bool(re.match(r'https://(?:www\.)?hanime1\.me/', url))
        is_huangguo = HuangguoBrowser.is_listing_url(url)
        epoch = self._dlmgr._cancel_epoch
        fingerprints = set()
        reason = ''
        page = 1

        def _cancelled():
            return (self._is_closing or gen != self._build_gen or
                    epoch != self._dlmgr._cancel_epoch)

        while not _cancelled():
            try:
                if is_jable:
                    if page == 1:
                        page_url = url
                    elif '?' in url:
                        page_url = f'{url}&from={page}'
                    else:
                        page_url = f'{url.rstrip("/")}/?from={page}'
                    videos = JableTVBrowser.fetch_page(page_url)
                elif is_supjav:
                    page_url = SupJavBrowser.page_url(url, page)
                    videos = SupJavBrowser.fetch_page(page_url)
                elif is_hanime1:
                    page_url = Hanime1Browser.page_url(url, page)
                    videos = Hanime1Browser.fetch_page(page_url)
                elif is_huangguo:
                    page_url = HuangguoBrowser.page_url(url, page)
                    videos = HuangguoBrowser.fetch_page(page_url, cancel_check=_cancelled)
                else:
                    page_url = MissAVBrowser.page_url(url, page)
                    videos = MissAVBrowser.fetch_page(page_url)
            except concurrent.futures.CancelledError:
                reason = T('selection_scan_cancelled')
                break
            except MirrorsBlockedError as e:
                print(f'[crawl] page {page} blocked: {e}')
                reason = T('mirrors_blocked')
                break
            except Exception as e:
                print(f'[crawl] page {page} error: {e}')
                reason = T('fetch_error')
                break

            if _cancelled():
                break
            if not videos:
                if page == 1:
                    print(f'[crawl] No videos found on first page: {url}')
                break
            fingerprint = frozenset(str(v.get('url', '')) for v in videos)
            if fingerprint in fingerprints:
                reason = T('selection_scan_repeated')
                break
            fingerprints.add(fingerprint)

            new_count = 0
            for v in videos:
                if _cancelled():
                    break
                video_url = v.get('url', '')
                if video_url and video_url not in seen and M3U8Sites.VaildateUrl(video_url):
                    seen.add(video_url)
                    new_count += 1
                    name = v.get('title', '')
                    candidate = dict(v)
                    candidate['_site'] = (
                        'JableTV' if is_jable
                        else 'SupJav' if is_supjav
                        else 'Hanime1' if is_hanime1
                        else 'Huangguo' if is_huangguo
                        else 'MissAV')
                    candidate['_source_listing_url'] = url
                    self._dlmgr.add_item(
                        video_url, name=name, state='等待中', dest=dest,
                        source_subtitle_evidence=(
                            trusted_chinese_subtitle_evidence(candidate)),
                        resolution=resolution,
                        filename_template=filename_template,
                        thumbnail=str(v.get('thumbnail') or ''),
                        site=candidate['_site'])
                    self._dlmgr.enqueue(
                        video_url, dest, not_before=not_before)

            if new_count == 0:
                reason = T('selection_scan_repeated')
                break  # No new videos on this page, stop

            self._ui(lambda n=len(seen): self._status_lbl.configure(
                text=T('crawling_url') + f' ({n})'), gen=gen)
            if not getattr(videos, 'has_next', True):
                break
            page += 1
            for _ in range(3):
                if _cancelled():
                    break
                time.sleep(0.1)

        n = len(seen)
        if _cancelled():
            reason = T('selection_scan_cancelled')
        self._ui(lambda: self._status_lbl.configure(
            text=(T('selection_all_partial', count=n, reason=reason)
                  if reason else T('crawl_added', n=n))), gen=gen)

    def _download_all(self):
        if not self._preflight_download_destination():
            return
        resolution = config.get_resolution_pref()
        filename_template = config.get_filename_template()
        due = next_schedule_epoch(config.get_download_schedule())
        # If the URL field has a listing URL, crawl it first
        url = self._dl_url_var.get().strip()
        if url:
            if M3U8Sites.VaildateUrl(url):
                dest = self._dest_var.get() or 'download'
                self._dlmgr.add_item(
                    url, state='等待中', dest=dest, resolution=resolution,
                    filename_template=filename_template)
                self._dlmgr.enqueue(url, dest, not_before=due)
                self._dl_url_var.set('')
            elif self._is_listing_url(url):
                self._dl_url_var.set('')
                self._status_lbl.configure(text=T('crawling_url'))
                dest = self._dest_var.get() or 'download'
                threading.Thread(
                    target=self._crawl_listing,
                    args=(url, dest, resolution, filename_template, due),
                    daemon=True).start()
                return
        dest = self._dest_var.get() or 'download'
        count = 0
        for item in self._dlmgr.get_items():
            # Local subtitle-only rows are not downloads.
            if item.local:
                continue
            # Skip items that are already active or completed; queued ('等待中')
            # items still need enqueue() to (re)start them.
            if item.state in (
                    '已下載', '未偵測到日語語音', '下載中', '準備中'):
                continue
            if self._dlmgr.enqueue(
                    item.url, item.dest or dest, not_before=due):
                count += 1
        if count:
            print(f'已加入 {count} 個下載任務')

    def _import_urls(self, urls) -> QueueAddSummary:
        dest = self._dest_var.get() or 'download'
        requested = added = duplicates = unsupported = 0
        for url in urls:
            requested += 1
            if not M3U8Sites.VaildateUrl(url):
                unsupported += 1
                continue
            if self._dlmgr.contains(url):
                duplicates += 1
                continue
            self._dlmgr.add_item(
                url, state='等待中', dest=dest,
                resolution=config.get_resolution_pref(),
                filename_template=config.get_filename_template(),
                site=site_name(url))
            added += 1
        summary = QueueAddSummary(
            requested=requested, added=added, duplicates=duplicates,
            unsupported=unsupported)
        text = T(
            'import_complete', added=added, duplicates=duplicates,
            unsupported=unsupported)
        self._status_lbl.configure(text=text)
        self._refresh_downloads(schedule=False)
        return summary

    def _import_urls_file(self):
        path = filedialog.askopenfilename(filetypes=[
            ('URL files', '*.txt *.csv *.json'),
            ('Text', '*.txt'), ('CSV', '*.csv'), ('JSON', '*.json'),
            ('All files', '*.*'),
        ])
        if not path:
            return
        try:
            self._import_urls(load_url_file(path))
        except (OSError, UnicodeError, ValueError, csv.Error, json.JSONDecodeError) as exc:
            messagebox.showerror(T('import_failed'), str(exc))

    def _paste_urls(self):
        try:
            text = self.clipboard_get()
        except tk.TclError as exc:
            messagebox.showerror(T('import_failed'), str(exc))
            return
        self._import_urls(extract_urls(text))

    def _export_queue(self):
        path = filedialog.asksaveasfilename(
            defaultextension='.csv',
            filetypes=[('CSV', '*.csv'), ('JSON', '*.json')],
            initialfile='uav-downloads.csv')
        if not path:
            return
        try:
            export_items(self._dlmgr.get_items(), path)
            self._status_lbl.configure(text=T('export_complete'))
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror(T('export_failed'), str(exc))

    def _subtitle_local_files(self):
        """Generate subtitles for videos that are already on disk."""
        mode = normalize_subtitle_mode(config.get_subtitle_pref())
        if mode == 'none':
            self._status_lbl.configure(text=T('subtitle_local_need_mode'))
            return
        paths = filedialog.askopenfilenames(
            filetypes=[
                (T('subtitle_local_video_filter'),
                 '*.mp4 *.mkv *.ts *.mov *.m4v *.webm *.avi'),
                (T('subtitle_local_all_filter'), '*.*'),
            ])
        if not paths:
            return
        count = sum(
            1 for path in paths
            if self._dlmgr.enqueue_local_subtitles(path, mode))
        self._refresh_downloads(schedule=False)
        self._status_lbl.configure(
            text=T('subtitle_local_added', n=count))

    def _export_partial(self, url: str):
        item = next((i for i in self._dlmgr.get_items() if i.url == url), None)
        plan = available_prefix(item)
        if not plan:
            return
        if getattr(self, '_partial_stop', None) is not None:
            messagebox.showinfo(PRODUCT_NAME, T('partial_busy'), parent=self)
            return
        if not messagebox.askyesno(PRODUCT_NAME, T(
                'partial_confirm', count=len(plan.hashes), total=plan.total), parent=self):
            return
        stop = self._partial_stop = threading.Event()
        future = concurrent.futures.Future()

        def worker():
            try:
                future.set_result(export_prefix(plan, locate_ffmpeg(), stop.is_set))
            except Exception as exc:
                future.set_exception(exc)

        def poll():
            if self._is_closing:
                return
            if not future.done():
                self.after(200, poll)
                return
            self._partial_stop = None
            try:
                path = future.result()
            except Exception as exc:
                messagebox.showerror(PRODUCT_NAME, T('partial_error') + '\n' + str(exc), parent=self)
            else:
                messagebox.showinfo(PRODUCT_NAME, str(path), parent=self)

        threading.Thread(target=worker, name='uav-partial-export', daemon=False).start()
        self.after(200, poll)

    def _retry_download(self, url: str):
        item = next((i for i in self._dlmgr.get_items() if i.url == url), None)
        if item is None:
            return
        if item.local:
            mode = normalize_subtitle_mode(config.get_subtitle_pref())
            if mode == 'none':
                self._status_lbl.configure(text=T('subtitle_local_need_mode'))
                return
            if not self._dlmgr.enqueue_local_subtitles(url, mode):
                self._status_lbl.configure(
                    text=T('subtitle_local_missing', path=url))
            return
        dest = item.dest or self._dest_var.get() or 'download'
        restart = getattr(self._dlmgr, 'restart', None)
        if callable(restart) and restart(url, dest):
            return
        item.progress = 0
        item.speed = ''
        item.error = ''
        item.auto_requeues = 0
        item.retry_count = 0
        self._dlmgr.enqueue(url, dest)

    def _handle_download_action(self, url: str):
        item = next((i for i in self._dlmgr.get_items() if i.url == url), None)
        if item is None:
            return
        action = _download_row_action(item)
        if action == 'pause':
            self._dlmgr.pause(url)
        elif action == 'resume':
            self._dlmgr.resume(url, item.dest or self._dest_var.get())
        elif action == 'retry':
            self._retry_download(url)

    def _on_download_filter_change(self, label):
        reverse = {value: key for key, value in self._dl_filter_labels.items()}
        self._dl_filter = reverse.get(label, 'all')
        self._refresh_queue_filter()

    def _on_queue_search(self, *_):
        self._dl_query = self._dl_search_var.get()
        if self._dl_search_timer is not None:
            self.after_cancel(self._dl_search_timer)
        self._dl_search_timer = self.after(180, self._refresh_queue_filter)

    def _refresh_queue_filter(self):
        if self._dl_search_timer is not None:
            self.after_cancel(self._dl_search_timer)
            self._dl_search_timer = None
        if self._is_closing or self._rebuilding:
            return
        self._dl_reset_scroll = True
        self._refresh_downloads(schedule=False)

    def _filtered_download_items(self, items):
        if self._dl_filter == 'all' and not self._dl_query:
            return items  # Already a private list snapshot from get_items().
        return filter_items(items, self._dl_filter, self._dl_query)

    def _notify_batch_complete(self):
        if not config.get_notify_on_complete() or self._is_closing:
            return
        try:
            self._status_lbl.configure(text=T('batch_complete'))
        except (AttributeError, tk.TclError):
            pass
        try:
            if os.name == 'nt':
                import winsound
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            else:
                self.bell()
        except Exception:
            pass

    def _cancel_all(self):
        if ((self._dlmgr.active_count or self._dlmgr.pending_count or
             self._dlmgr.subtitle_active_count or
             self._dlmgr.subtitle_pending_count) and
                not messagebox.askyesno(
                    T('cancel_all'), T('cancel_all_confirm'))):
            return
        self._dlmgr.cancel_all()

    def _clear_queue(self):
        if self._dlmgr.get_items() and not messagebox.askyesno(
                T('clear_list'), T('clear_queue_confirm')):
            return
        self._dlmgr.clear_all()
        self._last_download_save_sig = None
        try:
            self._dlmgr.save_csv(CSV_PATH)
        except Exception as e:
            print(f'[clear queue save failed] {e}', flush=True)
        self._refresh_downloads(schedule=False)

    def _on_cf_host_change(self, host):
        ov = config.get_cf_override(host) or {}
        self._cf_cookie_var.set(ov.get('cookie', ''))
        self._cf_ua_var.set(ov.get('ua', ''))

    def _refresh_proxy_status(self, saved=False):
        mode = config.get_proxy_mode()
        if mode == 'manual' and config.get_proxy_url():
            text, color = T('proxy_enabled'), SUCCESS
        elif mode == 'system':
            _display_url, status = config.refresh_system_proxy()
            if status == 'detected':
                text, color = T('proxy_windows_enabled'), SUCCESS
            elif status == 'pac':
                text, color = T('proxy_windows_pac'), WARNING
            elif status == 'invalid':
                text, color = T('proxy_windows_invalid'), ERROR_C
            else:
                text, color = T('proxy_windows_missing'), WARNING
        else:
            text, color = T('proxy_disabled'), TEXT_DIM
        if saved:
            text = f"{T('proxy_saved')} · {text}"
        self._proxy_status_lbl.configure(text=text, text_color=color)

    def _on_proxy_save(self):
        try:
            value = config.set_proxy_url(self._proxy_var.get())
        except (OSError, ValueError):
            self._proxy_status_lbl.configure(
                text=T('proxy_invalid'), text_color=ERROR_C)
            return
        self._proxy_var.set(value)
        self._refresh_proxy_status(saved=True)

    def _on_proxy_windows(self):
        try:
            config.set_proxy_mode('system')
        except OSError:
            self._proxy_status_lbl.configure(
                text=T('proxy_invalid'), text_color=ERROR_C)
            return
        self._refresh_proxy_status(saved=True)

    def _on_proxy_clear(self):
        try:
            config.set_proxy_url('')
        except OSError:
            self._proxy_status_lbl.configure(
                text=T('proxy_invalid'), text_color=ERROR_C)
            return
        self._proxy_var.set('')
        self._refresh_proxy_status()

    def _on_cf_save(self):
        host = self._cf_host_var.get()
        config.set_cf_override(host, self._cf_cookie_var.get(), self._cf_ua_var.get())
        self._refresh_cf_status()
        current = self._cf_status_lbl.cget('text')
        self._cf_status_lbl.configure(text=f"{T('cf_saved')} | {current}")

    def _on_cf_clear(self):
        host = self._cf_host_var.get()
        config.clear_cf_override(host)
        self._cf_cookie_var.set('')
        self._cf_ua_var.set('')
        self._refresh_cf_status()

    def _refresh_cf_status(self):
        hosts = config.cf_override_hosts()
        if hosts:
            self._cf_status_lbl.configure(text=T('cf_status', hosts=', '.join(hosts)))
        else:
            self._cf_status_lbl.configure(text=T('cf_status_none'))

    def _on_speed_change(self, val):
        from uav_downloader.sites.base import speed_limiter
        from uav_downloader.ui.bandwidth import parse_bandwidth
        val = str(val)
        try:
            mbps = 0.0 if val == T('unlimited') else parse_bandwidth(val.split()[0])
        except (ValueError, IndexError):
            return
        self._speed_mbps = mbps
        speed_limiter.set_limit(mbps)
        config.set_speed_limit_mbps(mbps)
        if hasattr(self, '_speed_var'):
            self._speed_var.set(self._speed_label())
        for name in ('_bandwidth_control', '_toolbar_bandwidth'):
            control = getattr(self, name, None)
            if control is not None:
                control.set_value(mbps)

    def _on_res_change(self, val):
        from uav_downloader.sites.base import set_resolution_pref
        pref = self._resolution_pref_from_label(val)
        set_resolution_pref(pref)
        config.set_resolution_pref(pref)

    def _on_filename_mode_change(self, val):
        mode = config.set_filename_mode(
            self._filename_mode_from_label(val))
        self._filename_mode_var.set(self._filename_mode_label(mode))

    def _on_filename_template_change(self, _event=None):
        value = config.set_filename_template(
            self._filename_template_var.get())
        self._filename_template_var.set(value)

    def _on_download_schedule_change(self, _event=None):
        try:
            value = config.set_download_schedule(
                self._download_schedule_var.get())
        except ValueError:
            value = config.get_download_schedule()
        self._download_schedule_var.set(value)

    def _on_minimum_free_change(self, _event=None):
        value = config.set_minimum_free_gb(
            self._minimum_free_var.get())
        self._minimum_free_var.set(str(value))

    def _on_auto_retry_change(self, _event=None):
        value = config.set_auto_retry_count(
            self._auto_retry_var.get())
        self._auto_retry_var.set(str(value))

    def _on_notify_complete_change(self):
        config.set_notify_on_complete(
            self._notify_complete_var.get())

    def _on_subtitle_change(self, val):
        config.set_subtitle_pref(self._subtitle_pref_from_label(val))

    def _on_recognition_quality_change(self, val):
        quality = self._recognition_quality_from_label(val)
        quality = config.set_recognition_quality(quality)
        self._recognition_quality_var.set(
            self._recognition_quality_label(quality))

    def _on_conc_change(self, _event=None):
        try:
            requested = int(self._conc_var.get().strip())
        except (AttributeError, TypeError, ValueError):
            self._conc_var.set(str(self._dlmgr.max_concurrent))
            return
        value = config.set_download_concurrency(requested)
        self._dlmgr.max_concurrent = value
        self._conc_var.set(str(value))

    def _commit_workers_preference(self):
        current = config.get_max_workers_per_video()
        var = self.__dict__.get('_workers_var')
        if var is None:
            return current
        try:
            requested = int(var.get().strip())
        except (AttributeError, TypeError, ValueError):
            value = current
        else:
            value = config.set_max_workers_per_video(requested)
        var.set(str(value))
        return value

    def _on_workers_change(self, _event=None):
        self._commit_workers_preference()

    def _commit_slow_requeue_preference(self):
        current = config.get_slow_requeue_kbps()
        var = self.__dict__.get('_slow_requeue_var')
        if var is None:
            return current
        try:
            requested = int(var.get().strip())
        except (AttributeError, TypeError, ValueError):
            value = current
        else:
            value = config.set_slow_requeue_kbps(requested)
        var.set(str(value))
        return value

    def _on_slow_requeue_change(self, _event=None):
        self._commit_slow_requeue_preference()

    def _pick_dest(self):
        d = filedialog.askdirectory()
        if d:
            self._dest_var.set(d)
            config.set_download_directory(d)

    def _open_dest_folder(self):
        import subprocess, platform
        dest = self._dest_var.get() or 'download'
        folder = os.path.abspath(dest)
        if not os.path.isdir(folder):
            messagebox.showerror(T('open_folder_failed_title'), folder)
            return
        system = platform.system()
        try:
            if system == 'Windows':
                os.startfile(folder)
            elif system == 'Darwin':
                subprocess.Popen(['open', folder])
            else:
                subprocess.Popen(['xdg-open', folder])
        except OSError as e:
            messagebox.showerror(T('open_folder_failed_title'), str(e))

    def _open_queue_folder(self):
        import subprocess, platform
        folder = os.path.dirname(config.queue_csv_path())
        system = platform.system()
        try:
            os.makedirs(folder, exist_ok=True)
            if system == 'Windows':
                os.startfile(folder)
            elif system == 'Darwin':
                subprocess.Popen(['open', folder])
            else:
                subprocess.Popen(['xdg-open', folder])
        except OSError as e:
            messagebox.showerror(T('open_folder_failed_title'), str(e))

    def _clear_saved_queue(self):
        if not messagebox.askyesno(T('clear_saved_queue'),
                                   T('clear_saved_queue_confirm')):
            return
        self._dlmgr.clear_all()
        self._last_download_save_sig = None
        try:
            self._dlmgr.save_csv(CSV_PATH)
            if getattr(self, '_status_lbl', None) is not None:
                self._status_lbl.configure(text=T('clear_saved_queue_done'))
            messagebox.showinfo(T('clear_saved_queue'), T('clear_saved_queue_done'))
        except Exception as e:
            messagebox.showerror(T('clear_saved_queue_failed'), str(e))
        finally:
            self._refresh_downloads(schedule=False)

    # ── Download list refresh (incremental — no destroy/rebuild storm) ──
    _STATE_COLORS = {
        '下載中': ACCENT, '準備中': WARNING, '等待中': WARNING,
        '字幕準備中': ACCENT, '字幕辨識中': ACCENT,
        '字幕模型準備中': ACCENT, '字幕翻譯中': ACCENT,
        '已下載': SUCCESS, '未偵測到日語語音': TEXT_SEC,
        '未完成': WARNING, '已取消': TEXT_DIM,
        '網址錯誤': ERROR_C, '封鎖/解析失敗': ERROR_C,
        '等待重試': WARNING, '已排程': ACCENT, '已暫停': TEXT_DIM,
    }
    _STATE_BACKGROUNDS = {
        '下載中': ACCENT_DIM, '準備中': WARNING_DIM, '等待中': WARNING_DIM,
        '字幕準備中': ACCENT_DIM, '字幕辨識中': ACCENT_DIM,
        '字幕模型準備中': ACCENT_DIM, '字幕翻譯中': ACCENT_DIM,
        '已下載': SUCCESS_DIM, '未偵測到日語語音': BG_BADGE,
        '未完成': WARNING_DIM, '已取消': BG_BADGE,
        '網址錯誤': ERROR_DIM, '封鎖/解析失敗': ERROR_DIM,
        '等待重試': WARNING_DIM, '已排程': ACCENT_DIM,
        '已暫停': BG_BADGE,
    }

    def _dl_scale(self):
        apply = getattr(getattr(self, '_dl_scroll', None),
                        '_apply_widget_scaling', None)
        if callable(apply):
            try:
                return apply
            except Exception:
                pass
        return lambda value: value

    def _dl_canvas(self):
        scroll = getattr(self, '_dl_scroll', None)
        return getattr(scroll, '_parent_canvas', None)

    def _bind_dl_scroll(self):
        scroll = getattr(self, '_dl_scroll', None)
        canvas = getattr(scroll, '_parent_canvas', None)
        if canvas is None or not isinstance(self, tk.Misc):
            return
        self._dl_scroll_flush_id = None
        self._dl_sb_pending = None
        try:
            canvas.configure(yscrollcommand=self._on_dl_scroll)
            canvas.bind('<Configure>', self._on_dl_viewport_configure, add='+')
            # Replace CTkScrollableFrame's bbox-based scrollregion binding:
            # the embedded frame is viewport-sized, so bbox("all") would
            # collapse the virtual scroll height to one screen.
            scroll.bind('<Configure>', self._on_dl_frame_configure)
        except tk.TclError:
            pass

    def _on_dl_frame_configure(self, event=None):
        scroll = getattr(self, '_dl_scroll', None)
        canvas = getattr(scroll, '_parent_canvas', None)
        if canvas is None:
            return
        try:
            if (getattr(self, '_is_closing', False) or
                    getattr(self, '_rebuilding', False)):
                return
            canvas_h = max(1, canvas.winfo_height())
            width = int(event.width) if event is not None else canvas.winfo_width()
            content_h = max(getattr(self, '_dl_content_h', 0) or canvas_h,
                            canvas_h)
            canvas.configure(scrollregion=(0, 0, max(1, width), content_h))
            canvas.coords(scroll._create_window_id, 0, canvas.canvasy(0))
        except (tk.TclError, AttributeError):
            pass

    def _on_dl_viewport_configure(self, _event=None):
        self._schedule_dl_flush()

    def _schedule_dl_flush(self):
        if (getattr(self, '_dl_scroll_flush_id', None) is not None or
                getattr(self, '_is_closing', False) or
                getattr(self, '_rebuilding', False)):
            return
        try:
            self._dl_scroll_flush_id = self.after_idle(self._flush_dl_scroll)
        except tk.TclError:
            self._dl_scroll_flush_id = None

    def _on_dl_scroll(self, first, last):
        self._dl_sb_pending = (first, last)
        self._schedule_dl_flush()

    def _flush_dl_scroll(self):
        self._dl_scroll_flush_id = None
        if (getattr(self, '_is_closing', False) or
                getattr(self, '_rebuilding', False)):
            return
        scroll = getattr(self, '_dl_scroll', None)
        canvas = getattr(scroll, '_parent_canvas', None)
        if canvas is None:
            return
        try:
            if not canvas.winfo_exists():
                return
        except tk.TclError:
            return
        # Thumb and rows are updated at most once per event-loop cycle, so a
        # fast wheel burst or a geometry change cannot stack many layouts.
        bounds = getattr(self, '_dl_sb_pending', None)
        self._dl_sb_pending = None
        if bounds is not None:
            try:
                scroll._scrollbar.set(*bounds)
            except Exception:
                pass
        self._layout_dl_content(getattr(self, '_dl_hidden', 0))
        self._render_dl_viewport(update_existing=False)

    def _park_dl_row(self, widgets: dict):
        try:
            widgets['row'].place_forget()
        except (tk.TclError, KeyError):
            pass
        widgets['_placed_index'] = None
        widgets['_placed_width'] = None
        widgets['_placed_y'] = None

    def _sync_dl_footer(self, hidden: int, width: int):
        scale = self._dl_scale()
        n = len(getattr(self, '_dl_virtual_items', None) or ())
        if hidden > 0 and n > 0:
            text = T('dl_list_more_not_shown', n=hidden)
            if self._dl_footer_lbl is None:
                self._dl_footer_lbl = ctk.CTkLabel(
                    self._dl_scroll, text=text, text_color=TEXT_DIM,
                    font=(ui_font(), 11))
            elif self._dl_footer_lbl.cget('text') != text:
                self._dl_footer_lbl.configure(text=text)
            y = round(scale(DL_ROW_TOP_PAD + n * DL_ROW_HEIGHT)
                      - getattr(self, '_dl_view_top', 0.0))
            sig = (n, width, True, y)
            if getattr(self, '_dl_footer_sig', None) != sig:
                self._dl_footer_sig = sig
                try:
                    tk.Frame.place(
                        self._dl_footer_lbl, x=scale(12), y=y,
                        width=max(1, width - scale(24)),
                        height=scale(DL_FOOTER_HEIGHT - DL_FOOTER_TOP_PAD))
                except tk.TclError:
                    pass
        else:
            self._dl_footer_sig = None
            if self._dl_footer_lbl is not None:
                try:
                    self._dl_footer_lbl.place_forget()
                except Exception:
                    pass

    def _layout_dl_content(self, hidden: int):
        """Size the scrollable frame for the whole virtual list.

        Rows live at fixed slots inside this frame; only the ones intersecting
        the viewport exist as widgets.
        """
        scroll = getattr(self, '_dl_scroll', None)
        canvas = getattr(scroll, '_parent_canvas', None)
        if canvas is None:
            return
        try:
            if not canvas.winfo_exists():
                return
            canvas_w = max(1, canvas.winfo_width())
            canvas_h = max(1, canvas.winfo_height())
        except tk.TclError:
            return
        scale = self._dl_scale()
        n = len(getattr(self, '_dl_virtual_items', None) or ())
        footer = bool(n and hidden > 0)
        content_h = scale(
            DL_ROW_TOP_PAD + n * DL_ROW_HEIGHT +
            (DL_FOOTER_HEIGHT if footer else 0) + DL_ROW_BOTTOM_PAD) if n else canvas_h
        content_h = max(content_h, canvas_h)
        key = (n, footer, canvas_w, canvas_h, content_h)
        if key == getattr(self, '_dl_layout_key', None):
            return
        self._dl_layout_key = key
        self._dl_content_h = content_h
        try:
            # The embedded frame stays viewport-sized and is pinned to the
            # canvas top on every scroll. A frame as tall as the scrollregion
            # makes Windows repaint a huge window on each scroll step.
            canvas.itemconfigure(
                scroll._create_window_id, width=canvas_w, height=canvas_h)
            canvas.configure(scrollregion=(0, 0, canvas_w, content_h))
            canvas.coords(scroll._create_window_id, 0, canvas.canvasy(0))
        except tk.TclError:
            pass

    def _rebind_dl_row(self, widgets: dict, item: DownloadItem):
        """Point a pooled row at another URL and drop every cached field."""
        widgets['bound_url'] = item.url
        for key in ('last_state', 'last_name', 'last_detail', 'last_speed',
                    'last_retry_action', 'last_thumbnail'):
            widgets[key] = None
        widgets['last_progress'] = -1
        widgets['_placed_index'] = None
        widgets['_placed_width'] = None
        widgets['_placed_y'] = None
        label = widgets.get('thumb_lbl')
        if label is not None:
            try:
                label.configure(image=None, text='')
            except Exception:
                pass
            try:
                label._ctk_img_ref = None
            except Exception:
                pass

    def _place_dl_row(self, widgets: dict, index: int, parent_w: int,
                      scale=None):
        row = widgets.get('row')
        if row is None:
            return
        if scale is None:
            scale = self._dl_scale()
        y = round(scale(DL_ROW_TOP_PAD + index * DL_ROW_HEIGHT)
                  - getattr(self, '_dl_view_top', 0.0))
        if (widgets.get('_placed_index') == index and
                widgets.get('_placed_width') == parent_w and
                widgets.get('_placed_y') == y):
            return
        try:
            tk.Frame.place(
                row, x=scale(DL_ROW_INSET_X), y=y,
                width=max(1, parent_w - 2 * scale(DL_ROW_INSET_X)),
                height=scale(DL_ROW_HEIGHT - 2 * DL_ROW_TOP_PAD))
        except tk.TclError:
            return
        widgets['_placed_index'] = index
        widgets['_placed_width'] = parent_w
        widgets['_placed_y'] = y

    def _apply_dl_items(self, visible: list[DownloadItem], hidden: int):
        canvas = self._dl_canvas()
        if canvas is None:
            return
        reset = getattr(self, '_dl_reset_scroll', False)
        self._dl_reset_scroll = False
        if reset:
            try:
                canvas.yview_moveto(0.0)
            except tk.TclError:
                pass
            self._dl_view_top = 0.0
        self._dl_virtual_items = list(visible)
        self._dl_hidden = hidden
        if not visible:
            for url in list(self._dl_rows):
                widgets = self._dl_rows.pop(url)
                self._park_dl_row(widgets)
                self._dl_row_pool[url] = widgets
            try:
                canvas.yview_moveto(0.0)
            except tk.TclError:
                pass
            self._dl_view_top = 0.0
            self._layout_dl_content(0)
            self._sync_dl_footer(0, max(1, canvas.winfo_width()))
            return
        self._layout_dl_content(hidden)
        self._sync_dl_footer(hidden, max(1, canvas.winfo_width()))
        self._render_dl_viewport()

    def _render_dl_viewport(self, update_existing: bool = True):
        canvas = self._dl_canvas()
        items = getattr(self, '_dl_virtual_items', None)
        if (canvas is None or not items or
                getattr(self, '_is_closing', False) or
                getattr(self, '_rebuilding', False)):
            return
        try:
            if not canvas.winfo_exists():
                return
            canvas_w = max(1, canvas.winfo_width())
            canvas_h = max(1, canvas.winfo_height())
            scale = self._dl_scale()
            row_h = scale(DL_ROW_HEIGHT)
            top_pad = scale(DL_ROW_TOP_PAD)
            content_h = getattr(self, '_dl_content_h', 0) or canvas_h
            max_top = max(0.0, content_h - canvas_h)
            top = max(0.0, min(float(canvas.canvasy(0)), max_top))
            if top != canvas.canvasy(0):
                canvas.yview_moveto(1.0 if top >= max_top else top / max_top)
            self._dl_view_top = top
            scroll = self._dl_scroll
            try:
                canvas.coords(scroll._create_window_id, 0, top)
            except (AttributeError, tk.TclError):
                pass
            first, last = _virtual_range(
                top, canvas_h, row_h, len(items), top_pad, DL_ROW_OVERSCAN)
            desired = {items[i].url: i for i in range(first, last)}
            pool = self._dl_row_pool
            for url in list(self._dl_rows):
                if url not in desired:
                    widgets = self._dl_rows.pop(url)
                    self._park_dl_row(widgets)
                    pool[url] = widgets
            for index in range(first, last):
                item = items[index]
                widgets = self._dl_rows.get(item.url)
                needs_update = update_existing
                if widgets is None:
                    same = pool.pop(item.url, None)
                    if same is not None:
                        widgets = same
                        needs_update = True
                    elif pool:
                        widgets = pool.pop(next(iter(pool)))
                        self._rebind_dl_row(widgets, item)
                        needs_update = True
                    else:
                        try:
                            widgets = self._build_dl_row(item)
                        except Exception as e:
                            print(f'[download row build failed] {item.url}: {e}',
                                  flush=True)
                            continue
                        needs_update = False
                    self._dl_rows[item.url] = widgets
                if needs_update:
                    self._update_dl_row(widgets, item)
                self._place_dl_row(widgets, index, canvas_w, scale)
            self._sync_dl_footer(getattr(self, '_dl_hidden', 0), canvas_w)
        except tk.TclError:
            pass

    def _refresh_downloads(self, schedule: bool = True):
        if self._is_closing:
            return
        if (self._rebuilding or getattr(self, '_status_lbl', None) is None
                or getattr(self, '_dl_scroll', None) is None):
            if schedule:
                try:
                    self.after(1000, self._refresh_downloads)
                except tk.TclError:
                    pass
            return
        try:
            all_items = self._dlmgr.get_items()
            items = self._filtered_download_items(all_items)
            visible = _visible_window(items, MAX_VISIBLE_ROWS)
            self._apply_dl_items(visible, len(items) - len(visible))

            # Toggle empty placeholder
            if not items:
                empty_text = (T('queue_filter_empty') if all_items else
                              T('dl_list_empty') + '\n\n' + T('queue_start_hint'))
                if self._dl_empty_lbl is None:
                    self._dl_empty_lbl = ctk.CTkLabel(
                        self._dl_scroll,
                        text=empty_text, wraplength=600,
                        text_color=TEXT_DIM,
                        font=(ui_font(), 13))
                    self._dl_empty_lbl.pack(pady=56)
                elif self._dl_empty_lbl.cget('text') != empty_text:
                    self._dl_empty_lbl.configure(text=empty_text)
            else:
                if self._dl_empty_lbl is not None:
                    try:
                        self._dl_empty_lbl.destroy()
                    except Exception:
                        pass
                    self._dl_empty_lbl = None

            # Update status bar
            a = self._dlmgr.active_count
            p = self._dlmgr.pending_count
            parts = []
            if a:
                parts.append(f'{state_label("下載中")} {a}/{self._dlmgr.max_concurrent}')
            if p:
                parts.append(f'{state_label("等待中")} {p}')
            subtitle_active = self._dlmgr.subtitle_active_count
            subtitle_pending = self._dlmgr.subtitle_pending_count
            if subtitle_active or subtitle_pending:
                parts.append(T(
                    'subtitle_queue_status',
                    active=subtitle_active, pending=subtitle_pending))
            done = sum(
                1 for i in all_items
                if i.state in {'已下載', '未偵測到日語語音'})
            if done:
                parts.append(f'{state_label("已下載")} {done}')
            status_text = '  |  '.join(parts) if parts else T('status_ready')
            if self._status_lbl.cget('text') != status_text:
                self._status_lbl.configure(text=status_text)
            self._autosave_downloads(all_items)
            busy = bool(a or p or subtitle_active or subtitle_pending)
            if busy:
                self._batch_was_busy = True
                self._batch_notified = False
            elif self._batch_was_busy and not self._batch_notified:
                self._batch_notified = True
                self._notify_batch_complete()
        except Exception as e:
            print(f'[download refresh failed] {e}', flush=True)
        finally:
            if schedule and not self._is_closing:
                try:
                    self.after(1000, self._refresh_downloads)
                except tk.TclError:
                    pass

    def _autosave_downloads(self, items: list[DownloadItem]):
        self._download_autosave_ticks += 1
        if self._download_autosave_ticks < 10:
            return
        self._download_autosave_ticks = 0
        sig = tuple((
            i.url, i.name, i.state, i.progress, i.dest,
            i.source_subtitle_evidence, i.resolution,
            i.filename_template, i.error, i.error_code,
            i.retry_count, i.not_before, id(i.partial_prefix),
        ) for i in items)
        if sig == self._last_download_save_sig:
            return
        try:
            self._dlmgr.save_csv(CSV_PATH)
            self._last_download_save_sig = sig
        except (OSError, ValueError) as exc:
            self._status_lbl.configure(text=f"{T('queue_save_failed')}: {exc}")

    def _build_dl_row(self, item: DownloadItem) -> dict:
        """Build one download row once; return widget handles for in-place updates.

        The caller packs the row at its visible position. Button callbacks read
        ``widgets['bound_url']`` at click time because a hidden row can be
        reused for another URL.
        """
        color = self._STATE_COLORS.get(item.state, TEXT_SEC)
        row = None
        widgets = {'bound_url': item.url}
        try:
            row = ctk.CTkFrame(
                self._dl_scroll, fg_color=BG_CARD, corner_radius=CARD_RADIUS,
                border_width=1, border_color=BORDER_CARD, height=76)
            row.pack_propagate(False)

            state_holder = ctk.CTkFrame(
                row,
                width=210 if item.state == '未偵測到日語語音' else 92,
                height=32, corner_radius=6,
                fg_color=self._STATE_BACKGROUNDS.get(item.state, BG_BADGE))
            state_holder.pack(side='left', padx=(14, 10))
            state_holder.pack_propagate(False)
            state_lbl = ctk.CTkLabel(
                state_holder, text=state_label(item.state) if item.state else '—',
                text_color=color, font=(ui_font(), 12, 'bold'))
            state_lbl.pack(fill='both', expand=True, padx=6)

            thumb_holder = ctk.CTkFrame(
                row, width=88, height=50, corner_radius=6,
                fg_color=BG_SIDEBAR)
            thumb_holder.pack(side='left', padx=(0, 10), pady=10)
            thumb_holder.pack_propagate(False)
            thumb_lbl = ctk.CTkLabel(
                thumb_holder, text='', text_color=TEXT_DIM,
                font=(ui_font(), 11))
            thumb_lbl.pack(fill='both', expand=True)

            remove_btn = ctk.CTkButton(
                row, text='✕', width=32, height=32,
                corner_radius=CONTROL_RADIUS,
                fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                hover_color=BG_CARD_HOVER,
                text_color=TEXT_DIM, font=('Consolas', 12),
                command=lambda: self._dlmgr.remove_item(widgets['bound_url']))
            remove_btn.pack(side='right', padx=(6, 14))

            folder_btn = ctk.CTkButton(
                row, text='▣', width=32, height=32,
                corner_radius=CONTROL_RADIUS,
                fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER,
                text_color=TEXT_SEC, font=('Consolas', 11),
                command=lambda: self._open_item_folder(widgets['bound_url']))
            folder_btn.pack(side='right', padx=(2, 0))

            retry_btn = ctk.CTkButton(
                row, text='', width=82, height=32,
                corner_radius=CONTROL_RADIUS,
                fg_color='transparent', border_width=1, border_color=BORDER_HOVER,
                hover_color=BG_CARD_HOVER,
                text_color=ACCENT, font=(ui_font(), 12, 'bold'),
                command=lambda: self._handle_download_action(widgets['bound_url']))

            partial_btn = ctk.CTkButton(
                row, text=T('partial_export'), width=92, height=32,
                corner_radius=CONTROL_RADIUS, fg_color='transparent', border_width=1,
                border_color=BORDER_HOVER, hover_color=BG_CARD_HOVER, text_color=TEXT_SEC,
                command=lambda: self._export_partial(widgets['bound_url']))

            metrics = ctk.CTkFrame(row, fg_color='transparent')
            metrics.pack(side='right', padx=(6, 2))

            # Progress widgets (created once, packed/unpacked dynamically)
            pb = ctk.CTkProgressBar(metrics, width=150, height=8,
                                    corner_radius=5,
                                    fg_color=BG_INPUT,
                                    progress_color=ACCENT)
            pb.set(max(0.0, min(1.0, item.progress / 100)))
            pct_lbl = ctk.CTkLabel(
                metrics, text='', text_color=TEXT_SEC,
                font=('Consolas', 10, 'bold'), width=46)
            spd_lbl = ctk.CTkLabel(
                metrics, text='', text_color=TEXT_SEC,
                font=('Consolas', 9), width=76)

            text_stack = ctk.CTkFrame(row, fg_color='transparent')
            text_stack.pack(side='left', fill='both', expand=True, padx=(0, 10), pady=10)
            name_lbl = ctk.CTkLabel(
                text_stack, text=item.name or item.url, text_color=TEXT_PRI,
                font=(ui_font(), 11, 'bold'), anchor='w')
            name_lbl.pack(fill='x', anchor='w')
            detail_lbl = ctk.CTkLabel(
                text_stack, text=item.url, text_color=TEXT_DIM,
                font=('Consolas', 9), anchor='w', cursor='hand2')
            detail_lbl.pack(fill='x', anchor='w', pady=(3, 0))
            detail_lbl.bind(
                '<Button-1>',
                lambda _event: self._copy_job_diagnostics(widgets['bound_url']))

            widgets.update({
                'row': row, 'state_holder': state_holder,
                'state_lbl': state_lbl, 'name_lbl': name_lbl,
                'detail_lbl': detail_lbl, 'metrics': metrics,
                'pb': pb, 'pct_lbl': pct_lbl, 'spd_lbl': spd_lbl,
                'retry_btn': retry_btn, '_before_remove': remove_btn,
                'folder_btn': folder_btn, 'partial_btn': partial_btn, 'partial_visible': False,
                'thumb_lbl': thumb_lbl,
                'pb_visible': False, 'pct_visible': False, 'spd_visible': False,
                'retry_visible': False,
                'last_retry_action': None,
                'last_state': None, 'last_name': None, 'last_detail': None,
                'last_progress': -1, 'last_speed': None,
                'last_thumbnail': None,
            })
            self._update_dl_row(widgets, item)
            return widgets
        except Exception:
            if row is not None:
                try:
                    row.destroy()
                except Exception:
                    pass
            raise

    def _update_dl_row(self, w: dict, item: DownloadItem):
        """Update an existing row's fields in place without rebuilding widgets."""
        if item.thumbnail and w['last_thumbnail'] != item.thumbnail:
            w['last_thumbnail'] = item.thumbnail
            self._load_download_thumb_async(
                item.thumbnail, w['thumb_lbl'], self._build_gen,
                item.site, owner=w, bound_url=item.url)
        # State text + color
        if w['last_state'] != item.state:
            color = self._STATE_COLORS.get(item.state, TEXT_SEC)
            try:
                w['state_holder'].configure(
                    fg_color=self._STATE_BACKGROUNDS.get(item.state, BG_BADGE),
                    width=(
                        210 if item.state == '未偵測到日語語音'
                        else 92))
                w['state_lbl'].configure(
                    text=state_label(item.state) if item.state else '—',
                    text_color=color)
            except Exception:
                return
            w['last_state'] = item.state

        # Name and supporting detail (error or source URL) are separate levels.
        display_name = item.name or item.url
        resolution = item.resolution or config.get_resolution_pref()
        detail = T(
            'job_details', site=item.site or site_name(item.url),
            code=video_code(item.url, display_name), resolution=resolution)
        detail_color = TEXT_DIM
        if item.error and item.state in (
                '未完成', '封鎖/解析失敗', '已下載', '下載中'):
            if item.error == ERR_BLOCKED:
                err_text = T('blocked_vpn_hint')
            elif item.error_code:
                err_text = T(f'problem_{item.error_code}')
                if item.error and item.error not in err_text:
                    err_text = f'{err_text} · {item.error}'
            else:
                err_text = item.error
            err = err_text.replace('\n', ' ').strip()
            if len(err) > 110:
                err = err[:107] + '...'
            detail = err
            detail_color = WARNING if item.state in ('已下載', '下載中') else ERROR_C
        if w['last_name'] != display_name:
            try:
                w['name_lbl'].configure(text=display_name)
            except Exception:
                return
            w['last_name'] = display_name
        if w['last_detail'] != detail:
            try:
                w['detail_lbl'].configure(text=detail, text_color=detail_color)
            except Exception:
                return
            w['last_detail'] = detail

        retry_action = _download_row_action(item)
        show_partial = bool(available_prefix(item))
        if 'partial_btn' in w and show_partial != w['partial_visible']:
            if show_partial:
                w['partial_btn'].pack(side='right', padx=(2, 0), before=w['_before_remove'])
            else:
                w['partial_btn'].pack_forget()
            w['partial_visible'] = show_partial
        if w['last_retry_action'] != retry_action:
            if retry_action:
                labels = {
                    'pause': 'pause_short',
                    'resume': 'resume_short',
                    'retry': 'retry_short',
                }
                label = T(labels.get(retry_action, 'retry_short'))
                try:
                    w['retry_btn'].configure(text=f'↻ {label}')
                except Exception:
                    return
            w['last_retry_action'] = retry_action
        if retry_action and not w['retry_visible']:
            w['retry_btn'].pack(side='right', padx=(2, 0), before=w['_before_remove'])
            w['retry_visible'] = True
        elif not retry_action and w['retry_visible']:
            try:
                w['retry_btn'].pack_forget()
            except Exception:
                pass
            w['retry_visible'] = False

        # Progress bar: show only while downloading
        is_downloading = (item.state in {
            '下載中', '字幕準備中', '字幕模型準備中',
            '字幕辨識中', '字幕翻譯中'
        } and item.progress > 0)
        if is_downloading:
            if not w['pb_visible']:
                w['pb'].pack(side='left', padx=(0, 4))
                w['pb_visible'] = True
            if w['last_progress'] != item.progress:
                w['pb'].set(max(0.0, min(1.0, item.progress / 100)))
                w['last_progress'] = item.progress
            pct_text = f'{item.progress}%'
            if not w['pct_visible']:
                w['pct_lbl'].pack(side='left')
                w['pct_visible'] = True
            if w['pct_lbl'].cget('text') != pct_text:
                w['pct_lbl'].configure(text=pct_text)
        else:
            if w['pb_visible']:
                try: w['pb'].pack_forget()
                except Exception: pass
                w['pb_visible'] = False
            if w['pct_visible']:
                try: w['pct_lbl'].pack_forget()
                except Exception: pass
                w['pct_visible'] = False

        # Speed
        if is_downloading and (item.speed or item.eta):
            if not w['spd_visible']:
                w['spd_lbl'].pack(side='left', padx=4)
                w['spd_visible'] = True
            metric = item.speed
            if item.eta:
                metric = f'{metric} · {T("eta_label", eta=item.eta)}'.strip(' ·')
            if w['last_speed'] != metric:
                w['spd_lbl'].configure(text=metric, width=150)
                w['last_speed'] = metric
        else:
            if w['spd_visible']:
                try: w['spd_lbl'].pack_forget()
                except Exception: pass
                w['spd_visible'] = False
                w['last_speed'] = None

    def _load_download_thumb_async(
            self, url: str, label, build_gen: int, site_key: str = '',
            owner: dict | None = None, bound_url: str = ''):
        def _worker():
            image = _fetch_thumbnail(url, site_key)
            if image is None:
                return

            def _apply():
                if self._is_closing or build_gen != self._build_gen:
                    return
                # The row may have been hidden and reused for another job
                # while this thumbnail was still downloading.
                if owner is not None and owner.get('bound_url') != bound_url:
                    return
                try:
                    if not label.winfo_exists():
                        return
                    ctk_image = ctk.CTkImage(
                        light_image=image, dark_image=image, size=(80, 45))
                    label.configure(image=ctk_image, text='')
                    label._ctk_img_ref = ctk_image
                except Exception:
                    pass

            self._ui(_apply, gen=build_gen)

        try:
            self._thumb_executor.submit(_worker)
        except RuntimeError:
            pass

    def _copy_job_diagnostics(self, url: str):
        item = next((candidate for candidate in self._dlmgr.get_items()
                     if candidate.url == url), None)
        if item is None:
            return
        details = {
            'job_id': item.job_id,
            'site': item.site,
            'code': video_code(item.url, item.name),
            'state': state_label(item.state),
            'progress': item.progress,
            'url': item.url,
            'destination': item.dest,
            'resolution': item.resolution,
            'filename_template': item.filename_template,
            'error_code': item.error_code,
            'error': item.error,
            'retry_count': item.retry_count,
        }
        try:
            self.clipboard_clear()
            self.clipboard_append(json.dumps(
                details, ensure_ascii=False, indent=2))
            self._status_lbl.configure(text=T('copy_diagnostics'))
        except tk.TclError:
            pass

    def _open_item_folder(self, url: str):
        item = next((candidate for candidate in self._dlmgr.get_items()
                     if candidate.url == url), None)
        if item is None:
            return
        current = self._dest_var.get()
        try:
            self._dest_var.set(item.dest or current)
            self._open_dest_folder()
        finally:
            self._dest_var.set(current)

    # ── Clipboard monitor (main-thread safe) ─────────────────────────
    def _clipboard_poll(self):
        if self._is_closing:
            return
        if self._rebuilding:
            try:
                self.after(800, self._clipboard_poll)
            except tk.TclError:
                pass
            return
        try:
            clp = self.clipboard_get()
            if isinstance(clp, str) and 0 < len(clp) <= 2048 and clp != self._clp_text:
                self._clp_text = clp
                url = clp.strip()
                field = getattr(self, '_dl_url_var', None)
                if (field is not None and field.get() in ('', getattr(self, '_last_clipboard_hint', None))
                        and url.startswith('https://')
                        and not any(c.isspace() or ord(c) < 32 for c in url)):
                    parts = urlsplit(url)
                    # Passive hints should never surface unrelated links,
                    # arbitrary query/fragment secrets, or replace typed text.
                    plain_query = not parts.query or (
                        parts.hostname in {'hanime1.me', 'www.hanime1.me'} and
                        parts.path.rstrip('/') == '/watch' and re.fullmatch(r'v=[0-9]+', parts.query))
                    if (plain_query and not parts.fragment and parts.username is None
                            and parts.password is None and parts.port in (443, None)
                            and (M3U8Sites.VaildateUrl(url) or self._is_listing_url(url))):
                        field.set(url)
                        self._last_clipboard_hint = url
        except (tk.TclError, Exception):
            pass
        finally:
            if not self._is_closing:
                try:
                    self.after(800, self._clipboard_poll)
                except tk.TclError:
                    pass

    # ── Close ────────────────────────────────────────────────────────
    def _on_close(self):
        partial_stop = getattr(self, '_partial_stop', None)
        if partial_stop is not None:
            partial_stop.set()
        from uav_downloader.ui.bandwidth import commit_bandwidth_controls
        commit_bandwidth_controls(self)
        if not getattr(self, '_startup_complete', True):
            self._is_closing = True
            self._close_requested = True
            return
        try:
            # load_csv already converts in-flight states to resumable rows.
            # Never silently close if a recovery receipt or queue cannot be saved.
            with self._dlmgr._lock:
                self._dlmgr.save_csv(CSV_PATH)
        except (OSError, ValueError) as exc:
            if not messagebox.askyesno(PRODUCT_NAME,
                    f"{T('queue_save_failed')}: {exc}\n\n{T('close_without_save')}", parent=self):
                return
        self._is_closing = True
        try:
            self._thumb_executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        self._dlmgr.cancel_all(cleanup=False)
        self.destroy()


def gui_modern_main(url: str = '', dest: str = 'download', lang: str = 'en'):
    _crumb("gui_modern_main: constructing ModernApp")
    app = ModernApp(url=url, dest=dest, lang=lang)
    _crumb("gui_modern_main: app constructed, entering mainloop")
    try:
        if not app._is_closing:
            app.mainloop()
    except tk.TclError:
        # CTk.mainloop calls update() while styling the Windows titlebar.
        # A legitimate close handled during that update destroys the root.
        if not app._is_closing:
            raise
    _crumb("gui_modern_main: mainloop returned (normal exit)")
