#!/usr/bin/env python
# coding: utf-8

import re
import threading
import time
from email.utils import parsedate_to_datetime
import cloudscraper
from urllib.parse import urljoin, urlsplit, urlunsplit, unquote
try:
    from curl_cffi import requests as cffi_requests
    _use_cffi = True
except ImportError:
    _use_cffi = False
from uav_downloader.sites.base import *
from bs4 import BeautifulSoup
from uav_downloader.i18n import sites as site_i18n


def _unpack_js_eval(script_text):
    """Decode Dean Edwards p,a,c,k,e,d packer."""
    match = re.search(
        r"eval\(function\(p,a,c,k,e,d\)\{.*?\}\('(.*?)',\s*(\d+),\s*(\d+),\s*'([^']*)'\s*\.split\('\|'\)",
        script_text, re.DOTALL
    )
    if not match:
        return None
    packed, a, c, keys_str = match.group(1), int(match.group(2)), int(match.group(3)), match.group(4).split('|')
    # Guard against malformed packer params: base<=1 makes to_base loop forever;
    # an absurd `c` would allocate an unbounded lookup dict. Bail on either.
    digits = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
    if not 2 <= a <= len(digits) or c < 0 or c > 200000:
        return None

    def to_base(n, base):
        if n == 0: return '0'
        s = ''
        while n:
            s = digits[n % base] + s
            n //= base
        return s

    lookup = {to_base(i, a): (keys_str[i] if i < len(keys_str) and keys_str[i] else to_base(i, a))
              for i in range(c)}
    return re.sub(r'\b(\w+)\b', lambda m: lookup.get(m.group(0), m.group(0)), packed)


_MISSAV_SUFFIX_TAGS = (
    ('-uncensored-leak', '-UNCENSORED-LEAK'),
    ('-chinese-subtitle', '-CHINESE-SUBTITLE'),
    ('-chinese-subtitles', '-CHINESE-SUBTITLE'),
    ('-english-subtitle', '-ENGLISH-SUBTITLE'),
    ('-english-subtitles', '-ENGLISH-SUBTITLE'),
    ('-reducing-mosaic', '-REDUCING-MOSAIC'),
    ('-reduced-mosaic', '-REDUCING-MOSAIC'),
)


def enrich_missav_title(title: str, url_or_slug: str) -> str:
    """Ensure MissAV titles reflect variant suffixes (e.g. -uncensored-leak) to avoid file collisions."""
    title = str(title or '').strip()
    if not title:
        return title
    raw = str(url_or_slug or '').strip()
    if '/' in raw or ':' in raw:
        path = unquote(urlsplit(raw).path).rstrip('/')
        slug = path.rsplit('/', 1)[-1].casefold() if path else ''
    else:
        slug = raw.casefold()

    for suffix, tag in _MISSAV_SUFFIX_TAGS:
        if slug.endswith(suffix):
            tag_clean = tag.strip('-_').upper()
            # The identity must survive code-only naming. A translated marker
            # elsewhere in the full title is not enough to distinguish files.
            if tag_clean in title.split(maxsplit=1)[0].upper():
                return title

            base_code = slug[:-len(suffix)].rstrip('-_')
            pat = r'^(' + re.escape(base_code).replace(r'\-', r'[-_]').replace(r'\_', r'[-_]') + r')(?=\b|[\s_-]|$)'
            m = re.match(pat, title, re.IGNORECASE)
            if m:
                return m.group(1).upper() + tag + title[m.end():]
            parts = title.split(maxsplit=1)
            if parts and re.search(r'\d', parts[0]):
                rest = (' ' + parts[1]) if len(parts) > 1 else ''
                return f'{parts[0].upper()}{tag}{rest}'
            return f'{base_code.upper()}{tag} {title}'.strip()
    return title


class _MediaCooldown(Exception):
    def __init__(self, status):
        self.status_code = status
        super().__init__(f'HTTP {status}: Retry-After is still in effect')


class SiteMissAV(M3U8Crawler):
    """Downloader for missav.ai"""
    # MissAV's surrit.com CDN becomes unreliable under the previous worst case
    # of 5 simultaneous videos x 16 segment workers.  Keep each video modest,
    # bound all MissAV instances together, and allow a longer resumable tail
    # retry for isolated 429/timeout failures near 100%.
    segment_worker_cap = 4
    respect_segment_denials = True
    segment_retry_rounds = 10
    segment_retry_base_delay = 1.5
    segment_retry_max_delay = 8.0
    _segment_request_gate = threading.BoundedSemaphore(8)
    _cooldown_lock = threading.Lock()
    _media_cooldowns = {}  # (scheme, host, port) -> (monotonic deadline, status)

    def _media_get(self, url, timeout=20, stream=False):
        # Share the requested pause across jobs for this origin only. Don't occupy a worker
        # sleeping for an arbitrary server delay; the ordinary bounded retry
        # loop can retry after expiry or leave the job resumable.
        parsed = urlsplit(url)
        origin = (parsed.scheme, parsed.hostname, parsed.port or
                  (443 if parsed.scheme == 'https' else 80))
        with self._cooldown_lock:
            cooldowns = self._media_cooldowns
            until, status = cooldowns.get(origin, (0, 0))
            if until > time.monotonic():
                raise _MediaCooldown(status)
            cooldowns.pop(origin, None)
        response = super()._media_get(url, timeout=timeout, stream=stream)
        if response.status_code in (429, 503):
            raw = str((getattr(response, 'headers', None) or {}).get('Retry-After', '')).strip()
            try:
                if re.fullmatch(r'[0-9]{1,12}', raw):
                    delay = int(raw)
                else:
                    dt = parsedate_to_datetime(raw)
                    delay = dt.timestamp() - time.time() if dt.tzinfo else 0
            except (ValueError, OverflowError, TypeError, OSError):
                delay = 0
            if delay > 0:
                deadline = time.monotonic() + delay
                with self._cooldown_lock:
                    now = time.monotonic()
                    for expired in [k for k, (end, _) in cooldowns.items() if end <= now]:
                        del cooldowns[expired]
                    if deadline > cooldowns.get(origin, (0, 0))[0]:
                        cooldowns[origin] = (deadline, response.status_code)
        return response
    # Matches video pages, including optional dm routing and language prefixes:
    #   https://missav.ai/cn/sone-543-chinese-subtitle
    #   https://missav.ai/sone-543
    #   https://missav.ai/dm1151/092014_887
    #   https://missav.ai/dm464/081012-097
    # Does NOT match:
    #   https://missav.ai/dm278/chinese-subtitle  (category listing)
    # MissAV video codes are not uniformly separated from their numeric part.
    # Besides codes such as ``sone-543`` and ``092014_887``, current search
    # results contain compact codes such as ``mdhg0020`` and ``mcy0244``.
    # Require at least one digit in the final slug instead of requiring a
    # ``-``/``_`` immediately before it.  Category slugs such as ``new`` and
    # ``chinese-subtitle`` remain excluded because they contain no digit.
    website_pattern = (
        r'https://(?:www\.)?'
        r'(?:missav\.(?:ai|ws|live)|missav123\.com)/'
        r'(?:dm\d+/)?(?:(?:cn|en|ja|ko|ms|th)/)?'
        r'([a-zA-Z0-9][a-zA-Z0-9_-]*)/?$'
    )
    website_dirname_pattern = website_pattern

    @classmethod
    def validate_url(cls, url):
        # Bound work before regex and avoid overlapping quantifiers around a
        # required digit (quadratic backtracking on invalid pasted input).
        if not isinstance(url, str) or len(url) > 2048:
            return None
        slug = super().validate_url(url)
        if (not slug or slug.lower() in {'fc2', '1pondo'} or not any('0' <= char <= '9' for char in slug) or
                re.fullmatch(r'dm\d+', slug, flags=re.I)):
            return None
        return slug

    _shared_scraper = None
    _scraper_lock = threading.Lock()

    def _scrape(self, task):
        with self._segment_request_gate:
            # Admit no more queued requests after repeated explicit denials.
            # Already-started workers may finish; keep every verified segment.
            if len(getattr(self, '_denied_indices', ())) >= 3:
                with self._speed_lock:
                    self._denial_deferred += 1
                return False
            return super()._scrape(task)

    @classmethod
    def _get_scraper(cls):
        with cls._scraper_lock:
            if cls._shared_scraper is None:
                if _use_cffi:
                    cls._shared_scraper = cffi_requests.Session(impersonate='chrome')
                else:
                    cls._shared_scraper = cloudscraper.create_scraper(
                        browser=request_headers, delay=10)
            return cls._shared_scraper

    def get_url_infos(self):
        scraper = self._get_scraper()
        hf = lambda host: {'Referer': f'https://{host}/', 'Origin': f'https://{host}'}
        def _validate(resp):
            return ('og:title' in resp.text) and (('m3u8' in resp.text) or ('eval(function(p,a,c,k,e,d)' in resp.text))
        resp, host, reason = fetch_with_mirrors(scraper, self._url, 'missav', _validate, headers_factory=hf)
        if reason != 'ok':
            if reason == 'blocked':
                raise MirrorsBlockedError("所有鏡像都被 Cloudflare 阻擋（可能是你的網路/IP 信譽問題，請改用 VPN 或不同網路）")
            raise Exception(f"頁面解析失敗（版面改版或影片不存在）: {self._url}")
        self._extra_headers = {'Referer': f'https://{host}/', 'Origin': f'https://{host}'}
        htmlfile = resp

        # Title from og:title
        og_title = re.search(r'og:title"\s+content="([^"]+)"', htmlfile.text)
        if og_title:
            self._targetName = og_title.group(1)
        else:
            soup = BeautifulSoup(htmlfile.content, 'html.parser')
            meta = soup.find('meta', property='og:title')
            self._targetName = meta.get('content', '') if meta else ''
        self._targetName = enrich_missav_title(self._targetName, self._url)

        # Thumbnail from og:image
        og_image = re.search(r'og:image"\s+content="([^"]+)"', htmlfile.text)
        if og_image:
            self._imageUrl = og_image.group(1)

        # Extract m3u8 from packed eval blocks
        scripts = re.findall(r'<script[^>]*>(.*?)</script>', htmlfile.text, re.DOTALL)
        for script in scripts:
            if 'eval(function' not in script or 'm3u8' not in script:
                continue
            unpacked = _unpack_js_eval(script)
            if unpacked:
                # Unpacked text has escaped quotes: source=\'https://...\'
                # Match "source=" (not source842= etc.) followed by the URL
                main_match = re.search(
                    r"source\s*=\s*[\\']*(https?://[^'\\;\s]+\.m3u8)", unpacked)
                if main_match:
                    self._m3u8url = main_match.group(1)
                    return
                # Fallback: any m3u8 URL in the block
                any_match = re.search(r'(https?://[^\'\\;\s]+\.m3u8)', unpacked)
                if any_match:
                    self._m3u8url = any_match.group(1)
                    return

        raise Exception(f"Could not find m3u8 URL for {self._url}")


class MissAVBrowser:
    """Fetches categories and video listings from missav.ai for the browse GUI."""
    _scraper = None
    _scraper_lock = __import__('threading').Lock()

    # Fixed category list: no language segment means MissAV default Traditional Chinese.
    # Non-empty language codes (e.g. 'cn', 'en', 'ja') are inserted as prefixes.
    CATEGORIES = [
        ('今日熱門', 'https://missav.ai/dm298/today-hot'),
        ('本週熱門', 'https://missav.ai/dm170/weekly-hot'),
        ('本月熱門', 'https://missav.ai/dm270/monthly-hot'),
        ('中文字幕', 'https://missav.ai/dm278/chinese-subtitle'),
        ('最近更新', 'https://missav.ai/dm539/new'),
        ('新作上市', 'https://missav.ai/dm634/release'),
        ('無碼流出', 'https://missav.ai/dm817/uncensored-leak'),
        ('SIRO', 'https://missav.ai/dm36/siro'),
        ('FC2', 'https://missav.ai/dm541/fc2'),
        ('麻豆傳媒', 'https://missav.ai/dm63/madou'),
        ('東京熱', 'https://missav.ai/dm42/tokyohot'),
        ('一本道', 'https://missav.ai/dm4854130/1pondo'),
    ]

    @classmethod
    def _get_scraper(cls):
        with cls._scraper_lock:
            if cls._scraper is None:
                if _use_cffi:
                    cls._scraper = cffi_requests.Session(impersonate='chrome')
                else:
                    cls._scraper = cloudscraper.create_scraper(browser=request_headers, delay=10)
            return cls._scraper

    @classmethod
    def fetch_categories(cls, lang=''):
        """Return categories with URLs localized to *lang*.

        MissAV defaults to Traditional Chinese, so an empty string means no prefix.
        Other languages get /{lang}/ inserted after the /dm{N}/ segment.
        """
        cats = []
        for name, url in cls.CATEGORIES:
            localized_name = site_i18n.loc(site_i18n.CATEGORY_I18N, url, name)
            if lang:
                # Insert language prefix: .../dm296/en/today-hot
                url = re.sub(r'(/dm\d+/)', rf'\1{lang}/', url)
            cats.append({'name': localized_name, 'url': url, 'count': 0})
        return cats

    _EMPTY_LISTING_RECORDS = frozenset({
        'No records',
        '未有記錄',
        '未有记录',
        '結果が見つかりません',
        '기록 없음',
        'Tiada rekod',
        'ไม่มีบันทึก',
    })
    _SEARCH_HEADING_MARKERS = (
        'Search result of',
        '的搜尋結果',
        '的搜寻结果',
        'の検索結果',
        '의 검색 결과',
        'Hasil carian',
        'ผลการค้นหาของ',
    )

    @staticmethod
    def _clean_usable_video_url(video_url):
        raw = str(video_url or '').strip()
        if not raw or any(ord(c) < 32 or c.isspace() for c in raw):
            return ''
        try:
            parsed = urlsplit(raw)
            port = parsed.port
        except ValueError:
            return ''
        if '/search/' in parsed.path.lower():
            return ''
        if (parsed.scheme.lower() != 'https'
                or parsed.username is not None
                or parsed.password is not None
                or port is not None):
            return ''
        clean_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, '', ''))
        return clean_url if SiteMissAV.validate_url(clean_url) else ''

    @classmethod
    def _parse_videos(cls, soup, base_url):
        cards = (
            soup.select('div.thumbnail')
            or soup.select('div.group, article.video-item, div[class*="grid"] > div')
        )
        videos = []
        seen_urls = set()
        for card in cards:
            if card.find_parent('template') is not None:
                continue
            if 'recommendItems.length' in str(card.get('x-show', '')):
                continue
            video_url = ''
            for link in card.select('a[href]'):
                href = link.get('href', '') or ''
                # urljoin/urlsplit can silently remove embedded tabs or LFs.
                if (not href or href.startswith(('#', '?'))
                        or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in href)):
                    continue
                try:
                    resolved = urljoin(str(base_url or ''), href)
                except ValueError:
                    continue
                video_url = cls._clean_usable_video_url(resolved)
                if video_url:
                    break
            if not video_url or video_url in seen_urls:
                continue
            seen_urls.add(video_url)
            img = card.select_one('img')
            thumbnail = (img.get('data-src', '') or img.get('src', '')) if img else ''
            title_text = img.get('alt', '') if img else ''
            title_a = card.select_one('div.my-2 a, div.truncate a')
            if title_a:
                title_text = title_a.get_text(strip=True) or title_text
            title_text = enrich_missav_title(title_text, video_url)
            duration_span = card.select_one('span.absolute.bottom-1.right-1')
            duration = duration_span.get_text(strip=True) if duration_span else ''
            videos.append({
                'url': video_url,
                'title': title_text,
                'thumbnail': thumbnail,
                'duration': duration,
            })
        return videos

    @classmethod
    def _has_listing_cards(cls, soup, page_url=''):
        return bool(cls._parse_videos(soup, page_url))

    @classmethod
    def _is_empty_search(cls, soup, page_url):
        try:
            path = urlsplit(str(page_url or '')).path
        except ValueError:
            return False
        def explicit(node):
            # Client-side templates can contain an empty-state message even
            # when results have not yet loaded. Do not evaluate expressions.
            while node is not None:
                if (node.name == 'template' or node.has_attr('hidden')
                        or node.has_attr('x-show') or node.has_attr('x-if')
                        or node.get('aria-hidden') == 'true'):
                    return False
                node = node.parent
            return True

        if '/search/' in path:
            for marker in soup.select('body.search-no-results, section.no-results, div.no-results'):
                if explicit(marker):
                    return True
        for empty_div in soup.select('div.text-nord13'):
            if empty_div.get_text(strip=True) in cls._EMPTY_LISTING_RECORDS and explicit(empty_div):
                return True
        return False

    @classmethod
    def _is_dynamic_search(cls, soup, page_url):
        if '/search/' not in urlsplit(page_url).path:
            return False
        has_empty_recombee = bool(soup.select_one(
            '[x-init*="recombee.SearchItems"], '
            '[x-show*="recommendItems.length"], '
            'template[x-for*="recommendItems"]'
        ))
        if not has_empty_recombee:
            return False
        if soup.select_one('a[href*="/search/"][href*="filters="]'):
            return True
        h1 = soup.select_one('h1')
        h1_text = h1.get_text(' ', strip=True) if h1 else ''
        return any(marker in h1_text for marker in cls._SEARCH_HEADING_MARKERS)

    @classmethod
    def fetch_page(cls, url):
        videos = None
        dynamic = False
        def _validate(resp):
            nonlocal videos, dynamic
            if getattr(resp, 'status_code', 0) != 200:
                return False
            page_url = getattr(resp, 'url', None) or url
            s = BeautifulSoup(resp.content or b'', 'html.parser')
            videos = cls._parse_videos(s, page_url)
            dynamic = False
            if videos or cls._is_empty_search(s, page_url):
                return True
            # A client-rendered shell is a recognized response, not proof of
            # zero results. Stop here without asking another host for it.
            dynamic = cls._is_dynamic_search(s, page_url)
            return dynamic

        _, _, reason = fetch_with_mirrors(cls._get_scraper(), url, 'missav', _validate)
        if reason == 'blocked':
            raise MirrorsBlockedError(url)
        if reason != 'ok' or videos is None:
            raise RuntimeError('MissAV did not return a recognized video listing.')
        if dynamic:
            raise RuntimeError('MissAV returned a JavaScript-only search page; '
                               'no static results were available.')
        return videos

    @classmethod
    def search(cls, query, lang=''):
        """Search for videos matching query."""
        from urllib.parse import quote
        q = quote(query, safe='')
        if lang:
            url = f'https://missav.ai/{lang}/search/{q}'
        else:
            url = f'https://missav.ai/search/{q}'
        return cls.fetch_page(url)

    @classmethod
    def page_url(cls, base_url, page):
        """Build paginated URL."""
        if page <= 1:
            return base_url
        sep = '&' if '?' in base_url else '?'
        return f'{base_url}{sep}page={page}'
