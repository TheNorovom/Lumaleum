"""Lightweight headless WebKit rendering engine for Lumaleum.

Uses Playwright with WebKit to render pages at a mobile viewport
(480x800, matching Lumia 640 XL) and return JPEG/WebP screenshots.
No Chromium involved — WebKit is much lighter on memory and CPU.

Tabs are managed with automatic unload of inactive ones.
Trackers and ads are blocked via request interception.
"""

import base64
import hashlib
import io
import json
import threading
import time
from urllib.parse import urlparse

VIEWPORT_WIDTH = 480
VIEWPORT_HEIGHT = 800
PAGE_TTL = 300  # 5 minutes before tab is unloaded
MAX_TABS = 5

BLOCKED_DOMAINS = {
    "doubleclick.net",
    "googlesyndication.com",
    "googleadservices.com",
    "adservice.google.com",
    "analytics.google.com",
    "googletagmanager.com",
    "facebook.net",
    "facebook.com/tr",
    "hotjar.com",
    "mixpanel.com",
    "segment.io",
    "segment.com",
    "branch.io",
    "appsflyer.com",
    "adjust.com",
    "crashlytics.com",
    "sentry.io",
    "newrelic.com",
    "datadoghq.com",
    "scorecardresearch.com",
    "quantserve.com",
    "adnxs.com",
    "adsafeprotected.com",
    "rubiconproject.com",
    "openx.net",
    "pubmatic.com",
    "smartadserver.com",
    "yieldmo.com",
    "taboola.com",
    "outbrain.com",
    "revcontent.com",
    "mgid.com",
    "popads.net",
    "propellerads.com",
    "exoclick.com",
    "trafficjunky.net",
}

BLOCKED_RESOURCE_TYPES = {"image", "media", "font"}


class BrowserError(Exception):
    pass


class Tab:
    def __init__(self, tab_id, url, page):
        self.id = tab_id
        self.url = url
        self.page = page
        self.created_at = time.time()
        self.last_active = time.time()
        self.title = ""

    def touch(self):
        self.last_active = time.time()

    def is_expired(self):
        return time.time() - self.last_active > PAGE_TTL


class BrowserEngine:
    """Manages headless WebKit browser instances and tabs."""

    def __init__(self, max_tabs=MAX_TABS):
        self._playwright = None
        self._browser = None
        self._tabs = {}
        self._lock = threading.Lock()
        self._max_tabs = max_tabs
        self._initialized = False

    def _ensure_initialized(self):
        if self._initialized:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise BrowserError(
                "Playwright is not installed. Run: pip install playwright && playwright install webkit"
            )
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.webkit.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--single-process",
            ],
        )
        self._initialized = True

    def _create_context(self):
        return self._browser.new_context(
            viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            user_agent=(
                "Mozilla/5.0 (Windows Phone 10.0; Android 6.0.1; Lumia 640 XL) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/58.0 Mobile Safari/537.36 Edge/15.15063"
            ),
            device_scale_factor=1,
            is_mobile=True,
            has_touch=True,
            locale="ru-RU",
        )

    def _setup_blocking(self, page):
        def route_handler(route):
            url = route.request.url
            parsed = urlparse(url)
            domain = parsed.netloc.lower()
            resource_type = route.request.resource_type
            for blocked in BLOCKED_DOMAINS:
                if blocked in domain:
                    route.abort()
                    return
            if resource_type in ("stylesheet",):
                route.continue_()
                return
            route.continue_()

        page.route("**/*", route_handler)

    def _get_or_create_tab(self, url):
        with self._lock:
            self._ensure_initialized()
            self._unload_expired()

            for tab in self._tabs.values():
                if tab.url == url and not tab.is_expired():
                    tab.touch()
                    return tab

            if len(self._tabs) >= self._max_tabs:
                oldest = min(self._tabs.values(), key=lambda t: t.last_active)
                self._close_tab(oldest.id)

            context = self._create_context()
            page = context.new_page()
            self._setup_blocking(page)
            tab = Tab(hashlib.sha1(url.encode()).hexdigest()[:16], url, page)
            self._tabs[tab.id] = tab
            return tab

    def _close_tab(self, tab_id):
        tab = self._tabs.pop(tab_id, None)
        if tab:
            try:
                tab.page.context.close()
            except Exception:
                pass

    def _unload_expired(self):
        expired = [tid for tid, tab in self._tabs.items() if tab.is_expired()]
        for tid in expired:
            self._close_tab(tid)

    def render(self, url, quality=70):
        """Render a URL and return a screenshot as bytes."""
        tab = self._get_or_create_tab(url)
        try:
            tab.page.goto(url, wait_until="domcontentloaded", timeout=30000)
            tab.page.wait_for_timeout(1500)
            tab.title = tab.page.title()
            tab.touch()

            screenshot = tab.page.screenshot(
                type="jpeg",
                quality=max(1, min(100, quality)),
                full_page=False,
            )
            return {
                "screenshot": screenshot,
                "title": tab.title,
                "url": tab.page.url,
                "width": VIEWPORT_WIDTH,
                "height": VIEWPORT_HEIGHT,
            }
        except Exception as exc:
            raise BrowserError(str(exc))

    def tap(self, url, x, y):
        """Simulate a tap at coordinates and return the action result."""
        tab = self._get_or_create_tab(url)
        try:
            result = tab.page.evaluate(
                """([x, y]) => {
                    const el = document.elementFromPoint(x, y);
                    if (!el) return {action: 'none'};
                    const tag = el.tagName.toLowerCase();
                    if (tag === 'input' || tag === 'textarea') {
                        const type = el.type || 'text';
                        return {
                            action: 'input',
                            field: el.name || el.id || ('field_' + Math.random().toString(36).slice(2)),
                            type: type,
                            tag: tag,
                        };
                    }
                    if (tag === 'a') {
                        const href = el.href;
                        if (href) {
                            const lower = href.toLowerCase();
                            if (lower.endsWith('.apk') || lower.endsWith('.appx') ||
                                lower.endsWith('.zip') || lower.endsWith('.mp3') ||
                                lower.endsWith('.mp4') || lower.endsWith('.pdf') ||
                                lower.endsWith('.exe') || lower.endsWith('.rar')) {
                                return {action: 'download', download_url: href, file_name: href.split('/').pop()};
                            }
                            return {action: 'navigate', url: href};
                        }
                    }
                    el.click();
                    return {action: 'clicked'};
                }""",
                [x, y],
            )
            tab.touch()
            return result
        except Exception as exc:
            raise BrowserError(str(exc))

    def type_text(self, url, field_name, text):
        """Type text into a field and optionally submit."""
        tab = self._get_or_create_tab(url)
        try:
            result = tab.page.evaluate(
                """([fieldName, text]) => {
                    const el = document.querySelector(`[name="${fieldName}"], #${fieldName}`);
                    if (!el) return {action: 'error', message: 'Field not found'};
                    el.focus();
                    el.value = text;
                    el.dispatchEvent(new Event('input', {bubbles: true}));
                    el.dispatchEvent(new Event('change', {bubbles: true}));
                    const form = el.closest('form');
                    if (form) {
                        const submit = form.querySelector('button[type="submit"], input[type="submit"]');
                        if (submit) {
                            submit.click();
                            return {action: 'submit'};
                        }
                        form.submit();
                        return {action: 'submit'};
                    }
                    if (el.tagName === 'INPUT' && el.type === 'search') {
                        el.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
                        return {action: 'submit'};
                    }
                    return {action: 'typed'};
                }""",
                [field_name, text],
            )
            tab.page.wait_for_timeout(500)
            tab.title = tab.page.title()
            tab.touch()
            return result
        except Exception as exc:
            raise BrowserError(str(exc))

    def scroll(self, url, delta_y):
        """Scroll the page and return a new screenshot."""
        tab = self._get_or_create_tab(url)
        try:
            tab.page.evaluate(f"window.scrollBy(0, {delta_y})")
            tab.page.wait_for_timeout(300)
            screenshot = tab.page.screenshot(type="jpeg", quality=70)
            tab.touch()
            return {"screenshot": screenshot}
        except Exception as exc:
            raise BrowserError(str(exc))

    def close_all(self):
        with self._lock:
            for tid in list(self._tabs.keys()):
                self._close_tab(tid)
            if self._browser:
                self._browser.close()
                self._browser = None
            if self._playwright:
                self._playwright.stop()
                self._playwright = None
            self._initialized = False


_engine = None
_engine_lock = threading.Lock()


def get_engine():
    global _engine
    with _engine_lock:
        if _engine is None:
            _engine = BrowserEngine()
        return _engine
