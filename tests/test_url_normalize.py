from uav_downloader import sites


def test_jable_and_backup_video_urls_are_canonicalized():
    assert sites.normalize_download_url(
        'https://fs1.app/videos/idpc-031'
    ) == 'https://fs1.app/videos/idpc-031/'
    assert sites.normalize_download_url(
        'https://www.jable.tv/videos/idpc-031/?next=/'
    ) == 'https://jable.tv/videos/idpc-031/'
    assert sites.normalize_download_url(
        'http://jable.tv/videos/idpc-031'
    ) == 'https://jable.tv/videos/idpc-031/'
    assert sites.normalize_download_url(
        '\ufeff  https://fs1.app/videos/idpc-031/\u200b  '
    ) == 'https://fs1.app/videos/idpc-031/'
    assert sites.VaildateUrl(sites.normalize_download_url(
        'https://fs1.app/videos/idpc-031'))


def test_jable_listing_url_keeps_query():
    url = 'https://jable.tv/categories/new/?from=2'
    assert sites.normalize_download_url(url) == url


def test_missav_video_variants_strip_tracking_query():
    assert sites.normalize_download_url(
        'https://www.missav.ai/dm123/en/abc-123?utm_source=x'
    ) == 'https://missav.ai/dm123/en/abc-123'
    assert sites.normalize_download_url(
        'https://missav.ai/en/search/abc?filters=hd'
    ) == 'https://missav.ai/en/search/abc?filters=hd'


def test_hanime_watch_keeps_only_video_id():
    assert sites.normalize_download_url(
        'https://www.hanime1.me/watch?v=12345&t=9#top'
    ) == 'https://hanime1.me/watch?v=12345'


def test_supjav_and_huangguo_query_cleanup():
    assert sites.normalize_download_url(
        'https://www.supjav.com/zh/12345.html?ref=abc'
    ) == 'https://supjav.com/zh/12345.html'
    assert sites.normalize_download_url(
        'https://www.huangguoai.com/video/123/?ref=abc'
    ) == 'https://huangguoai.com/video/123/'


def test_invalid_paths_are_not_accepted_as_video_urls():
    bad = sites.normalize_download_url('https://fs1.app/videos/../secret')
    assert sites.VaildateUrl(bad) is None
    bad_slash = sites.normalize_download_url('https://jable.tv/videos/a/b/')
    assert sites.VaildateUrl(bad_slash) is None


def test_unknown_urls_are_left_alone():
    url = 'https://example.test/a?x=1'
    assert sites.normalize_download_url(url) == url


def test_jable_video_like_paths_are_not_crawled_as_listings():
    from uav_downloader.apps.browse import ModernApp

    assert not ModernApp._is_listing_url(
        None, 'https://fs1.app/videos/idpc-031/broken')
    assert not ModernApp._is_listing_url(None, 'https://fs1.app/videos/')
    assert ModernApp._is_listing_url(None, 'https://fs1.app/categories/new/')
    assert ModernApp._is_listing_url(None, 'https://jable.tv/tags/foo/')
