"""Offline segment-level recovery regressions; no real pages, keys or media."""
import threading
from types import SimpleNamespace
from pathlib import Path

import pytest
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from uav_downloader.sites import base

PACKET = bytes([0x47]) + bytes(187)
SECRET = 'do-not-log-this'


def _job(tmp_path, body, resources):
    job = base.M3U8Crawler.__new__(base.M3U8Crawler)
    job._cancel_job = False
    job._temp_folder = str(tmp_path)
    job._dest_folder, job._dirName, job._targetName = str(tmp_path), 'fixture', 'fixture'
    job._speed_lock = threading.Lock()
    job._segment_retry_rounds = 1
    job._segment_retry_base_delay = 0
    job._segment_retry_max_delay = 0
    job._max_workers = 2
    job._progress_callback = None
    job._m3u8url = 'https://example.invalid/playlist'
    job._create_dest_folder = job.download_image = lambda: None
    job.is_target_video_exist = lambda: False
    job._mergeMp4Chunks = lambda: True
    calls = []

    def get(url, **kwargs):
        key = url.rsplit('/', 1)[-1].split('?')[0]
        calls.append(key)
        if key == 'playlist':
            return SimpleNamespace(status_code=200, text=body, url=url)
        item = resources[key]
        if isinstance(item, Exception):
            raise item
        status, data = item
        return SimpleNamespace(status_code=status, content=data, close=lambda: None)
    job._media_get = get
    return job, calls


def _seed_cache(job, calls):
    """Only a cache bound to this very playlist is eligible for resume."""
    job._create_m3u8()
    with base.hls_cache.output_lease(job._dest_folder, job._targetName):
        cache = Path(base.hls_cache.select_cache(job._dest_folder, job._dirName,
                     job._targetName, job._playlist_fingerprint, len(job._tsList)))
    calls.clear()
    return cache


def test_rotating_keys_ivs_and_clear_segments(tmp_path):
    keys = [b'A' * 16, b'B' * 16]
    manifest = ('#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:20\n#EXTINF:1,\nclear0\n'
                '#EXT-X-KEY:METHOD=AES-128,URI="keyA"\n#EXTINF:1,\na\n'
                '#EXT-X-KEY:METHOD=AES-128,URI="keyB",IV=0xA\n#EXTINF:1,\nb\n'
                '#EXT-X-KEY:METHOD=AES-128,URI="keyB",IV=0xB\n#EXTINF:1,\nc\n'
                '#EXT-X-KEY:METHOD=NONE\n#EXTINF:1,\nclear1\n#EXT-X-ENDLIST\n')
    def encrypt(key, iv):
        return AES.new(key, AES.MODE_CBC, iv.to_bytes(16, 'big')).encrypt(pad(PACKET, 16))
    resources = dict(keyA=(200, keys[0]), keyB=(200, keys[1]), clear0=(200, PACKET),
                     clear1=(200, PACKET), a=(200, encrypt(keys[0], 21)),
                     b=(200, encrypt(keys[1], 10)), c=(200, encrypt(keys[1], 11)))
    job, calls = _job(tmp_path, manifest, resources)
    assert job.start_download() is True
    assert calls.count('keyB') == 1
    assert all(Path(job._seg_savename(i)).read_bytes() == PACKET for i in range(5))


def test_retry_details_are_bounded_and_redacted(tmp_path):
    manifest = '#EXTM3U\n' + ''.join(f'#EXTINF:1,\n{i}?token={SECRET}\n' for i in range(24))
    resources = {str(i): [(429, b''), (200, b''), (200, b'not media'),
                           ConnectionError(SECRET)][i % 4] for i in range(24)}
    job, _ = _job(tmp_path, manifest, resources)
    with pytest.raises(base.DownloadIncompleteError) as caught:
        job.start_download()
    msg = str(caught.value)
    for term in ('HTTP 429', 'empty', 'invalid', 'transport'):
        assert term in msg
    assert SECRET not in msg and 'https:' not in msg and len(msg) < 500
    assert caught.value.remaining_segments == 24


def test_cancel_after_permit_never_publishes_segment(monkeypatch, tmp_path):
    job, _ = _job(tmp_path, '#EXTM3U\n#EXTINF:1,\na\n', {'a': (200, PACKET)})
    def cancel(*args, **kwargs):
        job._cancel_job = True
        return True
    monkeypatch.setattr(base.speed_limiter, 'acquire', cancel)
    assert not job.start_download()
    assert job._pending_set and not list(Path(job._temp_folder).iterdir())


def test_resume_replaces_bad_cache_only_after_valid_transfer(tmp_path):
    job, calls = _job(tmp_path, '#EXTM3U\n#EXTINF:1,\na\n#EXTINF:1,\nb\n', {
        'a': (200, b'bad network body'), 'b': (200, PACKET)})
    cache = _seed_cache(job, calls)
    damaged = cache / '000000.mp4'
    damaged.write_bytes(b'not a saved packet')
    retained = cache / '000001.mp4'
    retained.write_bytes(PACKET)
    with pytest.raises(base.DownloadIncompleteError):
        job.start_download()
    assert damaged.read_bytes() == b'not a saved packet'
    assert retained.read_bytes() == PACKET and calls.count('b') == 0
    job, calls = _job(tmp_path, '#EXTM3U\n#EXTINF:1,\na\n#EXTINF:1,\nb\n', {
        'a': (200, PACKET)})
    assert job.start_download()
    assert calls == ['playlist', 'a'] and damaged.read_bytes() == PACKET


def test_suppressed_retry_shows_http_status_without_exception_text(tmp_path):
    class Suppressed(Exception):
        status_code = 429
    job, _ = _job(tmp_path, '#EXTM3U\n#EXTINF:1,\na\n', {'a': Suppressed(SECRET)})
    with pytest.raises(base.DownloadIncompleteError, match='HTTP 429') as error:
        job.start_download()
    assert SECRET not in str(error.value)


@pytest.mark.parametrize('detail', ['HTTP 404 ×1 (e.g. segment 8)',
                                     'invalid media ×1 (e.g. segment 404)'])
@pytest.mark.parametrize('persisted', [False, True])
def test_partial_segment_404_is_not_a_deleted_video(detail, persisted):
    from uav_downloader.apps.downloads import classify_download_problem
    from uav_downloader.i18n.locales import STRINGS
    err = base.DownloadIncompleteError(1, detail=detail)
    problem = classify_download_problem(str(err) if persisted else err, '未完成')
    assert problem.retryable and problem.code == 'incomplete_segments'
    assert all(locale.get('problem_incomplete_segments') for locale in STRINGS.values())
    assert not classify_download_problem('HTTP 404 video not found', '未完成').retryable


@pytest.mark.parametrize('declaration', [
    'METHOD=SAMPLE-AES,URI="private"', 'METHOD=AES-128,KEYFORMAT="private",URI="private"',
    'METHOD=AES-128,URI="private",IV=0xGG'])
def test_unsupported_key_not_requested(tmp_path, declaration):
    job, calls = _job(tmp_path, f'#EXTM3U\n#EXT-X-KEY:{declaration}\n#EXTINF:1,\na\n', {})
    with pytest.raises(ValueError):
        job.start_download()
    assert calls == ['playlist']


def test_resume_never_follows_a_nonregular_cache_target(tmp_path):
    import os
    if not hasattr(os, 'symlink'):
        pytest.skip('symlinks unavailable')
    unrelated = tmp_path / 'unrelated.ts'
    unrelated.write_bytes(PACKET)
    job, calls = _job(tmp_path, '#EXTM3U\n#EXTINF:1,\na\n', {})
    link = _seed_cache(job, calls) / '000000.mp4'
    try:
        link.symlink_to(unrelated)
    except OSError:
        pytest.skip('no symlink privilege')
    with pytest.raises(base.StorageWriteError):
        job.start_download()
    assert link.is_symlink() and unrelated.read_bytes() == PACKET and calls == ['playlist']


@pytest.mark.parametrize('expired_status', [403, 410])
def test_playlist_refresh_recovers_expired_signed_segment_urls(tmp_path, expired_status):
    playlist_calls = []
    info_calls = []
    seg_calls = []
    expired_manifest = '#EXTM3U\n#EXTINF:2,\nseg0?token=old\n#EXTINF:2,\nseg1?token=old\n'
    fresh_manifest = '#EXTM3U\n#EXTINF:2,\nseg0?token=new\n#EXTINF:2,\nseg1?token=new\n'

    job = base.M3U8Crawler.__new__(base.M3U8Crawler)
    job._cancel_job = False
    job._url = 'https://example.invalid/video/1'
    job._dest_folder, job._dirName, job._targetName = str(tmp_path), 'fixture', 'original_title'
    job._imageUrl = 'https://example.invalid/thumb.jpg'
    job._temp_folder = str(tmp_path)
    job._speed_lock = threading.Lock()
    job._segment_retry_rounds = 3
    job._segment_retry_base_delay = 0
    job._segment_retry_max_delay = 0
    job._max_workers = 1
    job._progress_callback = None
    job._m3u8url = 'https://example.invalid/playlist.m3u8?token=old'
    job._extra_headers = {'Referer': 'https://example.invalid/'}
    job._create_dest_folder = job.download_image = lambda: None
    job.is_target_video_exist = lambda: False
    job._mergeMp4Chunks = lambda: True

    def refresh_infos():
        info_calls.append(1)
        job._targetName = 'mutated_title_must_be_ignored'
        job._imageUrl = 'https://example.invalid/mutated.jpg'
        job._m3u8url = 'https://example.invalid/playlist.m3u8?token=new'

    job.get_url_infos = refresh_infos

    def get(url, **kwargs):
        if 'playlist.m3u8' in url:
            playlist_calls.append(url)
            body = fresh_manifest if 'token=new' in url else expired_manifest
            return SimpleNamespace(status_code=200, text=body, url=url)
        seg_calls.append(url)
        if 'seg0' in url:
            return SimpleNamespace(status_code=200, content=PACKET, close=lambda: None)
        if 'token=old' in url:
            return SimpleNamespace(status_code=expired_status, content=b'', close=lambda: None)
        return SimpleNamespace(status_code=200, content=PACKET, close=lambda: None)

    job._media_get = get

    assert job.start_download() is True
    assert len(info_calls) == 1
    assert len(playlist_calls) == 2
    assert job._targetName == 'original_title'
    assert job._imageUrl == 'https://example.invalid/thumb.jpg'
    assert sum('seg0' in u for u in seg_calls) == 1
    assert any('seg1?token=old' in u for u in seg_calls)
    assert any('seg1?token=new' in u for u in seg_calls)


def test_playlist_refresh_rejects_mismatched_timeline_and_rolls_back(tmp_path):
    first_manifest = '#EXTM3U\n#EXTINF:2,\nseg0?v=1&token=old\n#EXTINF:2,\nseg1?v=1&token=old\n'
    changed_manifest = '#EXTM3U\n#EXTINF:4,\nseg0?v=2&token=new\n#EXTINF:4,\nseg1?v=2&token=new\n'

    job = base.M3U8Crawler.__new__(base.M3U8Crawler)
    job._cancel_job = False
    job._url = 'https://example.invalid/video/1'
    job._dest_folder, job._dirName, job._targetName = str(tmp_path), 'fixture', 'fixture'
    job._imageUrl = None
    job._temp_folder = str(tmp_path)
    job._speed_lock = threading.Lock()
    job._segment_retry_rounds = 2
    job._segment_retry_base_delay = 0
    job._segment_retry_max_delay = 0
    job._max_workers = 1
    job._progress_callback = None
    job._m3u8url = 'https://example.invalid/playlist.m3u8?token=old'
    job._extra_headers = {'Referer': 'https://example.invalid/old'}
    job._create_dest_folder = job.download_image = lambda: None
    job.is_target_video_exist = lambda: False
    job._mergeMp4Chunks = lambda: True

    def refresh_infos():
        job._m3u8url = 'https://example.invalid/playlist.m3u8?token=new'
        job._extra_headers = {'Referer': 'https://example.invalid/new'}

    job.get_url_infos = refresh_infos

    def get(url, **kwargs):
        if 'playlist.m3u8' in url:
            body = changed_manifest if 'token=new' in url else first_manifest
            return SimpleNamespace(status_code=200, text=body, url=url)
        if 'seg0' in url:
            return SimpleNamespace(status_code=200, content=PACKET, close=lambda: None)
        return SimpleNamespace(status_code=403, content=b'', close=lambda: None)

    job._media_get = get

    with pytest.raises(base.DownloadIncompleteError) as exc:
        job.start_download()
    assert exc.value.remaining_segments == 1
    assert job._m3u8url == 'https://example.invalid/playlist.m3u8?token=old'
    assert job._extra_headers == {'Referer': 'https://example.invalid/old'}
    assert all('v=1' in seg_url for seg_url in job._tsList)


def test_supjav_refresh_stays_pinned_to_active_source_and_rolls_back(tmp_path):
    from uav_downloader.sites.supjav import SiteSupJav

    job = SiteSupJav.__new__(SiteSupJav)
    job._cancel_job = False
    job._url = 'https://supjav.com/12345.html'
    job._dest_folder, job._dirName, job._targetName = str(tmp_path), 'fixture', 'fixture'
    job._imageUrl = None
    job._speed_lock = threading.Lock()
    job._hls_source_name = 'FST'
    job._m3u8url = 'https://fst.example/playlist.m3u8?t=old&s=old'
    job._extra_headers = {'Referer': 'https://fst.example/embed'}
    job._hls_sources = [
        ('EVS', 'https://evs.example/playlist.m3u8?t=old&s=old', {'Referer': 'https://evs.example/'}),
        ('FST', job._m3u8url, job._extra_headers),
    ]
    job._resolution_pref = 'highest'

    def fake_media_get(url, **kw):
        token = 'new' if 't=new' in url else 'old'
        return SimpleNamespace(
            status_code=200,
            text=f'#EXTM3U\n#EXTINF:2,\nseg0.ts?token={token}\n',
            url=url,
        )

    job._media_get = fake_media_get
    job._create_m3u8()
    job._pending_set = {(0, job._tsList[0])}

    def fake_get_url_infos_ok():
        job._hls_sources = [
            ('EVS', 'https://evs.example/playlist.m3u8?t=new&s=new', {'Referer': 'https://evs.example/'}),
            ('FST', 'https://fst.example/playlist.m3u8?t=new&s=new', {'Referer': 'https://fst.example/embed2'}),
        ]
        job._m3u8url = job._hls_sources[0][1]
        job._extra_headers = job._hls_sources[0][2]

    job.get_url_infos = fake_get_url_infos_ok
    assert job._refresh_playlist_urls() is True
    assert job._m3u8url == 'https://fst.example/playlist.m3u8?t=new&s=new'
    assert job._extra_headers == {'Referer': 'https://fst.example/embed2'}
    assert job._pending_set == {(0, 'https://fst.example/seg0.ts?token=new')}

    # If the active provider vanishes on refresh, roll back cleanly.
    def fake_get_url_infos_missing():
        job._hls_sources = [('EVS', 'https://evs.example/playlist.m3u8', {'Referer': 'https://evs.example/'})]
        job._m3u8url = job._hls_sources[0][1]

    job.get_url_infos = fake_get_url_infos_missing
    assert job._refresh_playlist_urls() is False
    assert job._m3u8url == 'https://fst.example/playlist.m3u8?t=new&s=new'


def test_huangguo_refresh_restores_cdn_headers_on_rollback(tmp_path):
    from uav_downloader.sites.huangguo import SiteHuangguo

    job = SiteHuangguo.__new__(SiteHuangguo)
    job._cancel_job = False
    job._url = 'https://huangguoai.com/video/1'
    job._dest_folder, job._dirName, job._targetName = str(tmp_path), 'fixture', 'fixture'
    job._imageUrl = None
    job._speed_lock = threading.Lock()
    job._m3u8url = 'https://cdn.example/index.m3u8?sig=old'
    job._cdn = {'auth': 'old-auth', 'app': 'app1', 'manifest': True, 'other': True}
    job._media_origin = ('cdn.example', 443)
    job._tsList = ['https://cdn.example/0.ts']
    job._segment_crypto = [(None, None)]
    job._key_content = job._key_iv = job._key_method = None
    job._media_sequence = 0
    job._playlist_fingerprint = 'original-fp'
    job._pending_set = {(0, job._tsList[0])}

    def fake_infos():
        job._cdn = {'auth': 'new-auth', 'app': 'app2', 'manifest': True, 'other': True}
        job._media_origin = ('other.example', 443)
        job._m3u8url = 'https://other.example/index.m3u8?sig=new'

    job.get_url_infos = fake_infos
    job._media_get = lambda url, **kw: SimpleNamespace(
        status_code=200,
        text='#EXTM3U\n#EXTINF:2,\n0.ts\n',
        url=url,
    )

    assert job._refresh_playlist_urls() is False
    assert job._cdn == {'auth': 'old-auth', 'app': 'app1', 'manifest': True, 'other': True}
    assert job._media_origin == ('cdn.example', 443)
    assert job._m3u8url == 'https://cdn.example/index.m3u8?sig=old'


def test_merge_repairs_missing_or_truncated_segment_before_failing(tmp_path):
    import shutil

    manifest = '#EXTM3U\n#EXTINF:2,\nseg0\n#EXTINF:2,\nseg1\n'
    seg0 = PACKET[:-1] + b'0'
    seg1 = PACKET[:-1] + b'1'
    job, calls = _job(tmp_path, manifest, {'seg0': (200, seg0), 'seg1': (200, seg1)})
    job._remux_to_mp4 = lambda merged, out_mp4, _wd: (shutil.copyfile(merged, out_mp4) or True)
    job._mergeMp4Chunks = base.M3U8Crawler._mergeMp4Chunks.__get__(job, base.M3U8Crawler)

    orig_prepare = job._prepareCrawl

    def prepare_then_delete_seg1():
        orig_prepare()
        # Simulate AV/cleaner deleting segment 1 between crawl and merge.
        Path(job._seg_savename(1)).unlink()

    job._prepareCrawl = prepare_then_delete_seg1

    assert job.start_download() is True
    assert calls.count('seg0') == 1
    assert calls.count('seg1') == 2
    assert (tmp_path / 'fixture.mp4').read_bytes() == seg0 + seg1


def test_merge_repair_failure_raises_resumable_download_incomplete_error(tmp_path):
    from uav_downloader.apps.downloads import classify_download_problem

    manifest = '#EXTM3U\n#EXTINF:2,\nseg0\n#EXTINF:2,\nseg1\n'
    resources = {'seg0': (200, PACKET), 'seg1': (200, PACKET)}
    job, calls = _job(tmp_path, manifest, resources)
    job._mergeMp4Chunks = base.M3U8Crawler._mergeMp4Chunks.__get__(job, base.M3U8Crawler)

    orig_prepare = job._prepareCrawl

    def prepare_then_corrupt_and_break_upstream():
        orig_prepare()
        # Truncate segment 1 to 0 bytes and make repair request fail with HTTP 503.
        Path(job._seg_savename(1)).write_bytes(b'')
        resources['seg1'] = (503, b'')

    job._prepareCrawl = prepare_then_corrupt_and_break_upstream

    with pytest.raises(base.DownloadIncompleteError, match='HTTP 503') as exc:
        job.start_download()
    assert exc.value.remaining_segments == 1
    assert classify_download_problem(exc.value, '未完成').code == 'incomplete_segments'
    assert calls.count('seg0') == 1 and calls.count('seg1') == 2


def test_merge_missing_cache_directory_raises_storage_error_not_retry(tmp_path):
    import shutil

    manifest = '#EXTM3U\n#EXTINF:2,\nseg0\n'
    job, calls = _job(tmp_path, manifest, {'seg0': (200, PACKET)})
    job._mergeMp4Chunks = base.M3U8Crawler._mergeMp4Chunks.__get__(job, base.M3U8Crawler)

    orig_prepare = job._prepareCrawl

    def prepare_then_unmount_cache():
        orig_prepare()
        shutil.rmtree(job._temp_folder)

    job._prepareCrawl = prepare_then_unmount_cache

    with pytest.raises(base.StorageWriteError):
        job.start_download()
    assert calls.count('seg0') == 1


def test_merge_repairs_segment_removed_mid_copy_and_exhausted_repair_raises_incomplete(tmp_path, monkeypatch):
    import shutil

    manifest = '#EXTM3U\n#EXTINF:2,\nseg0\n#EXTINF:2,\nseg1\n'
    seg0 = PACKET[:-1] + b'0'
    seg1 = PACKET[:-1] + b'1'
    job, calls = _job(tmp_path, manifest, {'seg0': (200, seg0), 'seg1': (200, seg1)})
    job._remux_to_mp4 = lambda merged, out_mp4, _wd: (shutil.copyfile(merged, out_mp4) or True)
    job._mergeMp4Chunks = base.M3U8Crawler._mergeMp4Chunks.__get__(job, base.M3U8Crawler)

    real_open = base.storage_open
    removed_once = []

    def disappearing_open(path, mode='r', *args, **kwargs):
        if mode == 'rb' and str(path).endswith('000001.mp4') and not removed_once:
            removed_once.append(True)
            Path(path).unlink()
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(base, 'storage_open', disappearing_open)
    assert job.start_download() is True
    assert calls.count('seg0') == 1 and calls.count('seg1') == 2
    assert (tmp_path / 'fixture.mp4').read_bytes() == seg0 + seg1

    # When repair budget is 0 and a segment is missing before merge, raise DownloadIncompleteError.
    job2, calls2 = _job(tmp_path / 'second', manifest, {'seg0': (200, seg0), 'seg1': (200, seg1)})
    (tmp_path / 'second').mkdir()
    job2._max_merge_repairs = 0
    job2._mergeMp4Chunks = base.M3U8Crawler._mergeMp4Chunks.__get__(job2, base.M3U8Crawler)
    orig_prepare2 = job2._prepareCrawl

    def prepare_then_delete():
        orig_prepare2()
        Path(job2._seg_savename(1)).unlink()

    job2._prepareCrawl = prepare_then_delete
    monkeypatch.setattr(base, 'storage_open', real_open)
    with pytest.raises(base.DownloadIncompleteError, match='missing before merge') as exc:
        job2.start_download()
    assert exc.value.remaining_segments == 1
    assert calls2.count('seg1') == 1


def test_non_missing_merge_failure_still_raises_merge_publish_failed(tmp_path):
    job, _ = _job(tmp_path, '#EXTM3U\n#EXTINF:2,\nseg0\n', {'seg0': (200, PACKET)})
    job._mergeMp4Chunks = lambda: 0
    with pytest.raises(Exception, match='merge/publish failed'):
        job.start_download()
