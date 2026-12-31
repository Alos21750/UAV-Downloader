"""Site registry for featured and compatibility-only URL adapters."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

from . import hanime1, huangguo, jabletv, missav, supjav
from .legacy import sites_91porn, sites_javdb


FEATURED_SITE_CLASSES = (
    jabletv.SiteJableTV,
    jabletv.SiteJableTV_Backup,
    missav.SiteMissAV,
    supjav.SiteSupJav,
    hanime1.SiteHanime1,
    huangguo.SiteHuangguo,
)

LEGACY_URL_ONLY_SITE_CLASSES = (
    sites_91porn.SiteJableOrg,
    sites_91porn.SiteThisAV,
    sites_91porn.SitePigAV,
    sites_91porn.SitePorn5F,
    sites_91porn.Site85Tube,
    sites_91porn.Site91Porn,
    sites_91porn.SitePornBest,
    sites_javdb.SiteJavdbLive,
    sites_javdb.SiteHAnimeXYZ,
    sites_javdb.SitePornTW,
    sites_javdb.SitePornJP,
    sites_javdb.SitePornHK,
    sites_javdb.SitePornHoHo,
    sites_javdb.SitePornNVR,
    sites_javdb.SiteVideo01,
    sites_javdb.SitePornLuLu,
    sites_javdb.SiteMIEN321,
    sites_javdb.SiteAApp11,
    sites_javdb.SiteSeselah,
    sites_javdb.SiteXJISHI,
)

# Backward-compatible public names used throughout the original application.
siteList = FEATURED_SITE_CLASSES + LEGACY_URL_ONLY_SITE_CLASSES
siteUrlList = (jabletv.JableTVList,)


def validate_url(url):
    for site in siteList:
        if site.validate_url(url):
            return site
    return None


def VaildateUrl(url):  # noqa: N802 - legacy API typo retained for v2 callers
    return validate_url(url)


_FEATURED_HOSTS = frozenset({
    'jable.tv', 'fs1.app',
    'missav.ai', 'missav.ws', 'missav.live', 'missav123.com',
    'supjav.com', 'hanime1.me', 'huangguoai.com',
})


def _url_path_variants(host, path):
    original = path or '/'
    yield f'https://{host}{original}'
    alternate = (original.rstrip('/') or '/') if original.endswith('/') else original + '/'
    if alternate != original:
        yield f'https://{host}{alternate}'


def normalize_download_url(url):
    """Return a canonical URL for common pasted/copied variants.

    Browser address bars and clipboard managers often drop the trailing slash,
    add tracking query parameters, or keep ``www.`` on a video page.  Those
    variants used to pass listing detection but fail adapter validation, so a
    copied Jable/fs1 video URL was silently crawled as a listing and queued
    nothing.  Only known featured hosts are rewritten; legacy and unknown URLs
    are returned with whitespace/zero-width characters stripped.
    """
    if not isinstance(url, str):
        return ''
    raw = url.strip().strip('\u200b\u200c\u200d\u2060\ufeff').strip()
    if len(raw) > 4096:
        return raw
    if raw.startswith('<') and raw.endswith('>'):
        raw = raw[1:-1].strip()
    lowered = raw.lower()
    if lowered.startswith('//'):
        raw = 'https:' + raw
    elif '://' not in raw:
        for host in _FEATURED_HOSTS:
            if lowered.startswith((host + '/', 'www.' + host + '/')):
                raw = 'https://' + raw
                break
        else:
            return raw
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or '').lower().rstrip('.')
        port = parts.port
    except ValueError:
        return raw
    if parts.scheme.lower() not in ('http', 'https'):
        return raw
    if parts.username is not None or parts.password is not None:
        return raw
    if host.startswith('www.'):
        host = host[4:]
    if host not in _FEATURED_HOSTS or port not in (None, 80, 443):
        return raw
    path = re.sub(r'/{2,}', '/', parts.path or '/')
    query = parts.query
    if host == 'hanime1.me' and path.rstrip('/') == '/watch':
        values = parse_qs(query, keep_blank_values=False).get('v') or []
        if len(values) == 1 and re.fullmatch(r'[0-9]+', values[0] or ''):
            return f'https://hanime1.me/watch?v={values[0]}'
    for candidate in _url_path_variants(host, path):
        if validate_url(candidate):
            return candidate
    listing = f'https://{host}{path}'
    if query:
        listing += '?' + query
    return listing


def create_site(
        url, savepath="", silence=False, max_workers=None,
        resolution=None, filename_template=None):
    site = validate_url(url)
    if site is None:
        return None
    kwargs = {
        'savepath': savepath,
        'silence': silence,
        'max_workers': max_workers,
    }
    if resolution is not None:
        kwargs['resolution'] = resolution
    if filename_template is not None:
        kwargs['filename_template'] = filename_template
    return site(url, **kwargs)


def CreateSite(  # noqa: N802
        url, savepath="", silence=False, max_workers=None,
        resolution=None, filename_template=None):
    return create_site(
        url, savepath, silence, max_workers,
        resolution, filename_template)


def create_site_url_list(url, silence=False):
    for url_list in siteUrlList:
        candidate = url_list(url, silence=silence)
        if candidate.isVaildLinks():
            return candidate
    return None


def CreateSiteUrlList(url, silence=False):  # noqa: N802
    return create_site_url_list(url, silence)


def consoles_main(url, dest=None, max_workers=None):
    if not url:
        url = input("輸入支援的網址: ")
    job = create_site(url, dest, max_workers=max_workers)
    if job is None:
        print(f"不支援的網址: {url}")
        return 2
    if not job.is_url_vaildate():
        print(f"無法解析影片: {url}")
        return 1
    try:
        completed = job.start_download()
    except Exception as exc:
        print(f"下載錯誤: {exc}")
        return 1
    if completed is False:
        print("下載未完成")
        return 1
    print("下載完成!")
    return 0


if __name__ == "__main__":
    consoles_main("")
