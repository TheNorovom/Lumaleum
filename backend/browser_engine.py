"""Lightweight headless WebKit rendering engine for Lumaleum.

Uses Playwright with WebKit to render pages at a mobile viewport
(390x844, iPhone profile) and return JPEG/WebP screenshots.
No Chromium involved — WebKit is much lighter on memory and CPU.

Tabs are managed with automatic unload of inactive tabs.
Trackers and ads are blocked via request interception.
All Playwright objects are owned by one worker thread.
"""

import hashlib
import os
import queue
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from urllib.parse import urlencode, urljoin

VIEWPORT_WIDTH = 390
VIEWPORT_HEIGHT = 844
DEVICE_SCALE_FACTOR = 1
PAGE_TTL = 300
MAX_TABS = 2
IDLE_TIMEOUT = 180
BROWSER_PROFILE_PATH = Path.home() / ".config" / "lumaleum" / "browser-profile"
MOBILE_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)
ANTI_DETECT_SCRIPT = (
    "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
    "Object.defineProperty(navigator, 'languages', {get: () => ['ru-RU', 'ru', 'en-US', 'en']});"
    "Object.defineProperty(navigator, 'platform', {get: () => 'iPhone'});"
)

HTML_BRIDGE_SCRIPT = r"""
(function () {
    function notify(message) {
        if (window.external && window.external.notify) {
            window.external.notify(JSON.stringify(message));
        }
    }
    function fieldsFor(form) {
        var fields = [];
        for (var i = 0; i < form.elements.length; i++) {
            var field = form.elements[i];
            if (!field.name) continue;
            if ((field.type === 'checkbox' || field.type === 'radio') && !field.checked) continue;
            fields.push({name: field.name, value: field.value});
        }
        return fields;
    }
    function notifyForm(form) {
        notify({
            type: 'form',
            url: location.href,
            action: form.action,
            method: (form.method || 'get').toUpperCase(),
            fields: fieldsFor(form)
        });
    }
    var editableSelector = 'input[type="text"], input[type="search"], input[type="email"], ' +
        'input[type="password"], input[type="tel"], input[type="url"], input[type="number"], ' +
        'input:not([type]), textarea';
    function selectorFor(element) {
        if (element.hasAttribute('data-lumaleum-idx')) {
            return '[data-lumaleum-idx="' + element.getAttribute('data-lumaleum-idx') + '"]';
        }
        if (element.id) return '#' + element.id;
        if (element.name) return element.tagName.toLowerCase() + '[name="' + element.name + '"]';
        return element.tagName.toLowerCase();
    }
    function focusNearbyInput(element) {
        var form = element;
        while (form && form.tagName && form.tagName.toLowerCase() !== 'form') {
            form = form.parentNode;
        }
        var input = form && form.querySelector ? form.querySelector(editableSelector) : null;
        if (!input) {
            var container = element;
            while (container && container !== document) {
                if (container.querySelector) {
                    input = container.querySelector(editableSelector);
                    if (input) break;
                }
                container = container.parentNode;
            }
        }
        if (input && input.focus) {
            input.focus();
            return true;
        }
        return false;
    }
    function isEditable(element) {
        if (!element.tagName) return false;
        var tag = element.tagName.toLowerCase();
        if (tag === 'textarea') return true;
        if (tag !== 'input') return false;
        var type = (element.getAttribute('type') || 'text').toLowerCase();
        return ['text', 'search', 'email', 'password', 'tel', 'url', 'number'].indexOf(type) !== -1;
    }
    document.addEventListener('submit', function (event) {
        var form = event.target;
        if (!form || form.tagName.toLowerCase() !== 'form') return;
        event.preventDefault();
        notifyForm(form);
    }, false);
    document.addEventListener('click', function (event) {
        var element = event.target;
        while (element && element !== document) {
            if (element.tagName) {
                var tag = element.tagName.toLowerCase();
                if (tag === 'a' && element.getAttribute('href')) return;
                if (element.form && element.type === 'submit') {
                    event.preventDefault();
                    notifyForm(element.form);
                    return;
                }
                if (isEditable(element)) {
                    element.focus();
                    return;
                }
                if (tag === 'button' || tag === 'input' ||
                    element.getAttribute('role') === 'button' || element.hasAttribute('onclick')) {
                    event.preventDefault();
                    notify({
                        type: 'click',
                        url: location.href,
                        selector: selectorFor(element),
                        idx: element.getAttribute('data-lumaleum-idx') || '',
                        text: element.innerText || element.value || ''
                    });
                    return;
                }
                if (focusNearbyInput(element)) {
                    event.preventDefault();
                    return;
                }
            }
            element = element.parentNode;
        }
    }, false);
})();
"""

HTML_SNAPSHOT_SCRIPT = r"""([bridgeSource]) => {
    var styleProps = [
        'display', 'position', 'width', 'height', 'margin', 'padding',
        'background-color', 'color', 'font-size', 'font-weight', 'font-family',
        'border', 'border-radius', 'flex-direction', 'justify-content', 'align-items'
    ];
    var root = document.documentElement;
    var clone = root.cloneNode(true);
    var sourceNodes = [root].concat(Array.prototype.slice.call(root.querySelectorAll('*')));
    var targetNodes = [clone].concat(Array.prototype.slice.call(clone.querySelectorAll('*')));
    function absoluteUrl(value) {
        if (!value) return '';
        var anchor = document.createElement('a');
        anchor.href = value;
        return anchor.href;
    }
    function proxyUrl(value) {
        return '/api/proxy?url=' + encodeURIComponent(value) + '&token=&low_data=0&inline=1';
    }
    function cssProxyUrls(value) {
        if (!value || value === 'none') return value;
        return value.replace(/url\((['"]?)(.*?)\1\)/g, function (match, quote, url) {
            if (!url || url.indexOf('data:') === 0 || url.charAt(0) === '#') return match;
            return 'url("' + proxyUrl(absoluteUrl(url)) + '")';
        });
    }
    function addMargin(element, property, amount) {
        if (!amount) return;
        var current = parseFloat(element.style.getPropertyValue(property)) || 0;
        element.style.setProperty(property, (current + amount) + 'px');
    }
    var nextInteractiveIndex = 0;
    var marked = root.querySelectorAll('[data-lumaleum-idx]');
    for (var m = 0; m < marked.length; m++) {
        var markedIndex = parseInt(marked[m].getAttribute('data-lumaleum-idx'), 10);
        if (!isNaN(markedIndex) && markedIndex >= nextInteractiveIndex) {
            nextInteractiveIndex = markedIndex + 1;
        }
    }
    var editableTypes = ['text', 'search', 'email', 'password', 'tel', 'url', 'number'];
    for (var i = 0; i < sourceNodes.length; i++) {
        var source = sourceNodes[i];
        var target = targetNodes[i];
        if (!source || !target) continue;
        var sourceTag = source.tagName ? source.tagName.toLowerCase() : '';
        var sourceType = (source.getAttribute('type') || 'text').toLowerCase();
        var isInteractive = sourceTag === 'button' || sourceTag === 'a' ||
            (source.getAttribute('role') || '').toLowerCase() === 'button' ||
            (sourceTag === 'input' && (sourceType === 'submit' || sourceType === 'button'));
        if (isInteractive) {
            var interactiveIndex = source.getAttribute('data-lumaleum-idx');
            if (!interactiveIndex) {
                interactiveIndex = String(nextInteractiveIndex++);
                source.setAttribute('data-lumaleum-idx', interactiveIndex);
            }
            target.setAttribute('data-lumaleum-idx', interactiveIndex);
        }
        if (!target.style) continue;
        var computed = window.getComputedStyle(source);
        var isEditableField = sourceTag === 'textarea' ||
            (sourceTag === 'input' && editableTypes.indexOf(sourceType) !== -1);
        if (isEditableField && computed.display !== 'none' && computed.visibility !== 'hidden') {
            source.removeAttribute('readonly');
            source.removeAttribute('disabled');
            target.removeAttribute('readonly');
            target.removeAttribute('disabled');
            target.style.setProperty('pointer-events', 'auto', 'important');
            target.style.setProperty('user-select', 'text', 'important');
            target.style.setProperty('-ms-user-select', 'text', 'important');
        }
        for (var j = 0; j < styleProps.length; j++) {
            var value = computed.getPropertyValue(styleProps[j]);
            if (value) target.style.setProperty(styleProps[j], value);
        }
        if (isEditableField && computed.display !== 'none' && computed.visibility !== 'hidden') {
            target.style.setProperty('position', 'relative');
            target.style.setProperty('z-index', '10');
        }
        var background = computed.getPropertyValue('background-image');
        if (background) target.style.setProperty('background-image', cssProxyUrls(background));
        if (computed.display.indexOf('flex') !== -1) {
            var direction = computed.getPropertyValue('flex-direction');
            var columnGap = parseFloat(computed.getPropertyValue('column-gap')) ||
                parseFloat(computed.getPropertyValue('gap')) || 0;
            var rowGap = parseFloat(computed.getPropertyValue('row-gap')) ||
                parseFloat(computed.getPropertyValue('gap')) || 0;
            var targetChildren = target.children;
            for (var k = 0; k < targetChildren.length; k++) {
                if (k === targetChildren.length - 1) continue;
                if (direction.indexOf('column') === 0) {
                    addMargin(targetChildren[k], 'margin-bottom', rowGap);
                } else if (direction.indexOf('row-reverse') === 0) {
                    addMargin(targetChildren[k], 'margin-left', columnGap);
                } else {
                    addMargin(targetChildren[k], 'margin-right', columnGap);
                }
            }
        }
    }
    var scripts = clone.querySelectorAll('script,noscript');
    for (i = scripts.length - 1; i >= 0; i--) {
        scripts[i].parentNode.removeChild(scripts[i]);
    }
    var linked = clone.querySelectorAll('[href],[src],[action]');
    for (i = 0; i < linked.length; i++) {
        var element = linked[i];
        if (element.hasAttribute('href')) {
            element.setAttribute('href', absoluteUrl(element.getAttribute('href')));
        }
        if (element.hasAttribute('action')) {
            element.setAttribute('action', absoluteUrl(element.getAttribute('action')));
        }
        if (element.hasAttribute('src')) {
            var absolute = absoluteUrl(element.getAttribute('src'));
            if (element.tagName.toLowerCase() === 'img' && absolute.indexOf('data:') !== 0) {
                element.setAttribute('src', proxyUrl(absolute));
            } else {
                element.setAttribute('src', absolute);
            }
        }
    }
    for (i = 0; i < targetNodes.length; i++) {
        var styled = targetNodes[i];
        if (styled.style && styled.style.backgroundImage) {
            styled.style.backgroundImage = cssProxyUrls(styled.style.backgroundImage);
        }
    }
    var oldMeta = clone.querySelectorAll('meta[name="viewport"]');
    for (i = oldMeta.length - 1; i >= 0; i--) {
        oldMeta[i].parentNode.removeChild(oldMeta[i]);
    }
    var head = clone.querySelector('head');
    if (!head) {
        head = clone.ownerDocument.createElement('head');
        clone.insertBefore(head, clone.firstChild);
    }
    var meta = clone.ownerDocument.createElement('meta');
    meta.setAttribute('name', 'viewport');
    meta.setAttribute('content', 'width=device-width, initial-scale=1.0');
    head.insertBefore(meta, head.firstChild);
    var bridge = clone.ownerDocument.createElement('script');
    bridge.setAttribute('data-lumaleum-bridge', 'true');
    bridge.textContent = bridgeSource;
    head.appendChild(bridge);
    var rendered = clone.outerHTML || document.documentElement.outerHTML;
    return '<!DOCTYPE html>\n' + rendered;
}"""

BLOCKED_DOMAINS = {
    "doubleclick.net",
    "googlesyndication.com",
    "googleadservices.com",
    "google-analytics.com",
    "yandex.ru/metrika",
    "mc.yandex.ru",
    "adfox.ru",
    "begun.ru",
    "popunder",
    "adsterra",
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
    "propellerads",
    "exoclick",
    "trafficjunky.net",
}

BLOCKED_RESOURCE_TYPES = {"image", "media", "font"}


class BrowserError(Exception):
    pass


def _is_timeout(error):
    return error.__class__.__name__ == "TimeoutError"


def _is_target_closed(error):
    return (
        error.__class__.__name__ == "TargetClosedError"
        or "Playwright connection closed" in str(error)
    )


def _is_execution_context_destroyed(error):
    return "execution context was destroyed" in str(error).lower()


def _is_recoverable_navigation_error(error):
    message = str(error).lower()
    return (
        _is_execution_context_destroyed(error)
        or _is_timeout(error)
        or "navigation" in message
        or "detached" in message
    )


class Tab:
    def __init__(self, tab_id, url, page):
        self.id = tab_id
        self.url = url
        self.page = page
        self.created_at = time.time()
        self.last_active = time.time()
        self.title = ""
        self.html_snapshot = ""
        self.navigating = False

    def touch(self):
        self.last_active = time.time()

    def is_expired(self):
        return time.time() - self.last_active > PAGE_TTL


class BrowserEngine:
    def __init__(self, max_tabs=MAX_TABS, headless=None):
        self._playwright = None
        self._browser = None
        self._context = None
        self._tabs = {}
        self._max_tabs = max_tabs
        if headless is None:
            headless = os.environ.get("LUMALEUM_HEADLESS", "1").strip().lower() not in (
                "0", "false", "no", "off"
            )
        self._headless = headless
        self._initialized = False
        self._last_request_at = time.time()
        self._popup_handler = None
        self._force_new_tab = False
        self._queue = queue.Queue()
        self._worker = None
        self._worker_lock = threading.Lock()

    def _ensure_worker(self):
        with self._worker_lock:
            if self._worker is not None and self._worker.is_alive():
                return self._worker, self._queue
            task_queue = queue.Queue()
            self._queue = task_queue
            self._worker = threading.Thread(
                target=self._worker_main,
                args=(task_queue,),
                name="lumaleum-playwright",
                daemon=True,
            )
            self._worker.start()
            return self._worker, task_queue

    def _worker_main(self, task_queue):
        try:
            while True:
                try:
                    item = task_queue.get(timeout=1.0)
                except queue.Empty:
                    self._shutdown_if_idle()
                    continue
                touch = True
                try:
                    if item is None:
                        return
                    future, callback, args = item[:3]
                    if len(item) > 3:
                        touch = item[3]
                    if not future.set_running_or_notify_cancel():
                        continue
                    try:
                        result = callback(*args)
                    except Exception as exc:
                        future.set_exception(exc)
                    else:
                        future.set_result(result)
                finally:
                    task_queue.task_done()
                    if touch:
                        self._last_request_at = time.time()
                    self._shutdown_if_idle()
        finally:
            self._shutdown_playwright()

    def _submit(self, callback, *args, touch=True):
        _, task_queue = self._ensure_worker()
        if touch:
            self._last_request_at = time.time()
        future = Future()
        task_queue.put((future, callback, args, touch))
        try:
            return future.result()
        except BrowserError:
            raise
        except Exception as exc:
            raise BrowserError(str(exc))

    def _shutdown_if_idle(self):
        if self._context is not None and time.time() - self._last_request_at >= IDLE_TIMEOUT:
            self._shutdown_playwright()

    def _ensure_initialized(self):
        try:
            if hasattr(self._browser, "is_connected"):
                needs_restart = self._browser is None or not self._browser.is_connected()
            else:
                needs_restart = self._context is None
            if self._context is None:
                needs_restart = True
        except Exception:
            needs_restart = True
        if not needs_restart:
            self._initialized = True
            return
        self._shutdown_playwright()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise BrowserError(
                "Playwright is not installed. Run: pip install playwright && playwright install webkit"
            )
        BROWSER_PROFILE_PATH.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()
        self._context = self._playwright.webkit.launch_persistent_context(
            user_data_dir=str(BROWSER_PROFILE_PATH),
            headless=self._headless,
            viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            user_agent=MOBILE_USER_AGENT,
            device_scale_factor=DEVICE_SCALE_FACTOR,
            is_mobile=True,
            has_touch=True,
            locale="ru-RU",
        )
        self._browser = self._context.browser or self._context
        self._context.add_init_script(script=ANTI_DETECT_SCRIPT)
        self._context.route("**/*", self._handle_route)
        self._popup_handler = lambda p: p.close()
        self._context.on("page", self._popup_handler)
        self._initialized = True

    def _shutdown_playwright(self):
        if self._context is not None and self._popup_handler is not None:
            try:
                self._context.remove_listener("page", self._popup_handler)
            except Exception:
                pass
        for tab in list(self._tabs.values()):
            try:
                tab.page.close()
            except Exception:
                pass
        self._tabs.clear()
        if self._context is not None:
            try:
                self._context.close()
            except Exception:
                pass
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception:
                pass
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
        self._context = None
        self._browser = None
        self._playwright = None
        self._popup_handler = None
        self._force_new_tab = False
        self._initialized = False

    def _restart_browser(self):
        self._shutdown_playwright()
        self._ensure_initialized()

    def _discard_operation_tab(self, args):
        url = args[0] if args else None
        tab_ids = []
        for tab_id, tab in list(self._tabs.items()):
            try:
                current_url = tab.page.url
            except Exception:
                current_url = None
            if url is None or tab.url == url or current_url == url:
                tab_ids.append(tab_id)
        if not tab_ids and self._tabs:
            tab_ids = [max(self._tabs.values(), key=lambda t: t.last_active).id]
        for tab_id in tab_ids:
            self._close_tab(tab_id)
        self._force_new_tab = True

    def _execute_operation(self, operation, *args):
        for attempt in range(2):
            try:
                self._ensure_initialized()
                return getattr(self, "_" + operation)(*args)
            except Exception as exc:
                if attempt or not (_is_timeout(exc) or _is_target_closed(exc)):
                    raise
                self._discard_operation_tab(args)
                if _is_target_closed(exc):
                    self._restart_browser()

    def _create_context(self):
        return self._context

    def _handle_route(self, route):
        request = route.request
        url = request.url.lower()
        if request.resource_type == "media" or any(
            blocked in url for blocked in BLOCKED_DOMAINS
        ):
            route.abort()
            return
        route.continue_()

    def _get_or_create_tab(self, url, new_tab=False):
        self._unload_expired()
        if not new_tab and not self._force_new_tab:
            for tab in self._tabs.values():
                if tab.is_expired():
                    continue
                if tab.url == url or tab.page.url == url:
                    tab.touch()
                    return tab
            if self._tabs:
                tab = max(self._tabs.values(), key=lambda t: t.last_active)
                tab.touch()
                return tab
        if len(self._tabs) >= self._max_tabs:
            oldest = min(self._tabs.values(), key=lambda t: t.last_active)
            self._close_tab(oldest.id)
        context = self._create_context()
        if self._popup_handler is not None:
            context.remove_listener("page", self._popup_handler)
        try:
            page = context.new_page()
        finally:
            if self._popup_handler is not None:
                context.on("page", self._popup_handler)
        tab = Tab(hashlib.sha1(url.encode()).hexdigest()[:16], url, page)
        self._force_new_tab = False
        self._tabs[tab.id] = tab
        return tab

    def _close_tab(self, tab_id):
        tab = self._tabs.pop(tab_id, None)
        if tab:
            try:
                tab.page.close()
            except Exception:
                pass

    def _unload_expired(self):
        expired = [tab_id for tab_id, tab in self._tabs.items() if tab.is_expired()]
        for tab_id in expired:
            self._close_tab(tab_id)

    def render(self, url, quality=70, new_tab=False):
        if new_tab:
            return self._submit(self._execute_operation, "render", url, quality, True)
        return self._submit(self._execute_operation, "render", url, quality)

    def render_html_snapshot(self, url, new_tab=False):
        if new_tab:
            return self._submit(self._execute_operation, "render_html_snapshot", url, True)
        return self._submit(self._execute_operation, "render_html_snapshot", url)

    def submit_form(self, url, action, method, fields):
        return self._submit(self._execute_operation, "submit_form", url, action, method, fields)

    def click_element(self, url, selector, text="", idx=""):
        if idx:
            return self._submit(self._execute_operation, "click_element", url, selector, text, idx)
        return self._submit(self._execute_operation, "click_element", url, selector, text)

    def poll_frame(self, url):
        return self._submit(self._poll_frame, url, touch=False)

    def tap(self, url, x, y):
        return self._submit(self._execute_operation, "tap", url, x, y)

    def type_text(self, url, field_name, text):
        return self._submit(self._execute_operation, "type_text", url, field_name, text)

    def scroll(self, url, delta_y):
        return self._submit(self._execute_operation, "scroll", url, delta_y)

    def back(self, url):
        return self._submit(self._execute_operation, "back", url)

    def forward(self, url):
        return self._submit(self._execute_operation, "forward", url)

    def _render_html_snapshot(self, url, new_tab=False):
        tab = self._get_or_create_tab(url, True) if new_tab else self._get_or_create_tab(url)
        current_url = tab.page.url
        if not current_url or current_url == "about:blank" or (
            url != tab.url and url != current_url
        ):
            tab.navigating = True
            try:
                tab.page.goto(url, wait_until="domcontentloaded", timeout=30000)
            finally:
                tab.navigating = False
        tab.page.wait_for_timeout(1000)
        tab.title = tab.page.title()
        tab.touch()
        html = tab.page.evaluate(HTML_SNAPSHOT_SCRIPT, [HTML_BRIDGE_SCRIPT])
        tab.html_snapshot = html
        return {"html": html, "title": tab.title, "url": tab.page.url}

    def _safe_snapshot_result(self, tab, action):
        result = {
            "action": action,
            "url": tab.url,
            "html": tab.html_snapshot,
            "title": tab.title,
        }
        try:
            result["url"] = tab.page.url
        except Exception:
            pass
        try:
            result["html"] = tab.page.evaluate(HTML_SNAPSHOT_SCRIPT, [HTML_BRIDGE_SCRIPT])
            result["title"] = tab.page.title()
            if not isinstance(result["html"], str):
                result["html"] = tab.html_snapshot or ""
            if not isinstance(result["title"], str):
                result["title"] = tab.title or ""
            tab.html_snapshot = result["html"]
            tab.title = result["title"]
        except Exception:
            pass
        return result

    def _wait_for_navigation_settle(self, tab, milliseconds):
        try:
            tab.page.wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception as exc:
            if _is_target_closed(exc) or not _is_recoverable_navigation_error(exc):
                raise
        try:
            tab.page.wait_for_timeout(milliseconds)
        except Exception as exc:
            if _is_target_closed(exc) or not _is_recoverable_navigation_error(exc):
                raise

    def _submit_form(self, url, action, method, fields):
        tab = self._get_or_create_tab(url)
        current_url = tab.page.url or url
        action_url = urljoin(current_url, action or current_url)
        if isinstance(fields, dict):
            pairs = list(fields.items())
        else:
            pairs = [
                (item.get("name", ""), item.get("value", ""))
                if isinstance(item, dict) else (item[0], item[1])
                for item in (fields or [])
            ]
        field_items = [{"name": name, "value": value} for name, value in pairs]
        tab.navigating = True
        try:
            if (method or "GET").upper() == "GET":
                query = urlencode(pairs)
                target = action_url + (("&" if "?" in action_url else "?") + query if query else "")
                try:
                    tab.page.goto(target, wait_until="domcontentloaded", timeout=30000)
                except Exception as exc:
                    if _is_target_closed(exc) or not _is_recoverable_navigation_error(exc):
                        raise
            else:
                try:
                    tab.page.evaluate(
                        """([action, fields]) => {
                            var form = document.createElement('form');
                            form.method = 'post';
                            form.action = action;
                            form.style.display = 'none';
                            for (var i = 0; i < fields.length; i++) {
                                var input = document.createElement('input');
                                input.type = 'hidden';
                                input.name = fields[i].name;
                                input.value = fields[i].value;
                                form.appendChild(input);
                            }
                            (document.body || document.documentElement).appendChild(form);
                            HTMLFormElement.prototype.submit.call(form);
                            return true;
                        }""",
                        [action_url, field_items],
                    )
                except Exception as exc:
                    if _is_target_closed(exc) or not _is_recoverable_navigation_error(exc):
                        raise
            self._wait_for_navigation_settle(tab, 1000)
        finally:
            tab.navigating = False
        self._wait_for_navigation_settle(tab, 500)
        tab.touch()
        return self._safe_snapshot_result(tab, "navigate")

    def _click_element(self, url, selector, text="", idx=""):
        tab = self._get_or_create_tab(url)
        try:
            result = tab.page.evaluate(
                """([selector, text, idx]) => {
                    var element = null;
                    if (idx) {
                        try { element = document.querySelector('[data-lumaleum-idx="' + idx + '"]'); } catch (e) {}
                    }
                    if (!element && selector) {
                        try { element = document.querySelector(selector); } catch (e) {}
                    }
                    if (!element && text) {
                        var candidates = document.querySelectorAll('button, a, [role="button"], input[type="button"], input[type="submit"]');
                        for (var i = 0; i < candidates.length; i++) {
                            var value = candidates[i].innerText || candidates[i].value || '';
                            if (value.indexOf(text) !== -1) { element = candidates[i]; break; }
                        }
                    }
                    if (!element) return {action: 'error'};
                    try {
                        element.click();
                        return {action: 'clicked'};
                    } catch (e) {
                        var rect = element.getBoundingClientRect();
                        return {action: 'mouse', x: rect.left + rect.width / 2, y: rect.top + rect.height / 2};
                    }
                }""",
                [selector, text, idx],
            )
        except Exception as exc:
            if _is_target_closed(exc) or not _is_recoverable_navigation_error(exc):
                raise
            result = {"action": "clicked"}
        if not isinstance(result, dict):
            result = {"action": "clicked"}
        if result.get("action") == "mouse":
            try:
                tab.page.mouse.click(result["x"], result["y"])
                result["action"] = "clicked"
            except Exception as exc:
                if _is_target_closed(exc) or not _is_recoverable_navigation_error(exc):
                    raise
        self._wait_for_navigation_settle(tab, 500)
        tab.touch()
        return self._safe_snapshot_result(tab, result.get("action", "clicked"))

    def _click(self, url, selector, text="", idx=""):
        return self._click_element(url, selector, text, idx)

    def _poll_frame(self, url):
        candidates = []
        for tab in self._tabs.values():
            if tab.is_expired() or getattr(tab, "navigating", False):
                continue
            try:
                current_url = tab.page.url
            except Exception:
                continue
            if tab.url == url or current_url == url:
                candidates.append(tab)
        if not candidates:
            return None
        tab = max(candidates, key=lambda t: t.last_active)
        screenshot = tab.page.screenshot(
            type="jpeg",
            quality=70,
            full_page=False,
            animations="disabled",
            timeout=10000,
        )
        etag = '"' + hashlib.sha256(screenshot).hexdigest() + '"'
        return {"screenshot": screenshot, "etag": etag, "url": tab.page.url}

    def _render(self, url, quality=70, new_tab=False):
        tab = self._get_or_create_tab(url, True) if new_tab else self._get_or_create_tab(url)
        current_url = tab.page.url
        if not current_url or current_url == "about:blank" or (
            url != tab.url and url != current_url
        ):
            tab.navigating = True
            try:
                tab.page.goto(url, wait_until="domcontentloaded", timeout=30000)
            finally:
                tab.navigating = False
        tab.page.wait_for_timeout(1500)
        tab.title = tab.page.title()
        tab.touch()
        screenshot = tab.page.screenshot(
            type="jpeg",
            quality=max(1, min(100, quality)),
            full_page=False,
            animations="disabled",
            timeout=10000,
        )
        return {
            "screenshot": screenshot,
            "title": tab.title,
            "url": tab.page.url,
            "width": VIEWPORT_WIDTH,
            "height": VIEWPORT_HEIGHT,
        }

    def _tap(self, url, x, y):
        tab = self._get_or_create_tab(url)
        try:
            result = tab.page.evaluate(
                """([x, y]) => {
                const deepElementFromPoint = (x, y) => {
                    let el = document.elementFromPoint(x, y);
                    while (el && el.shadowRoot &&
                           typeof el.shadowRoot.elementFromPoint === 'function') {
                        const inner = el.shadowRoot.elementFromPoint(x, y);
                        if (!inner) break;
                        el = inner;
                    }
                    return el;
                };
                const editableSelector = 'input, textarea, [contenteditable="true"], [contenteditable=""], [contenteditable="plaintext-only"]';
                let el = deepElementFromPoint(x, y);
                if (!el) return {action: 'none'};
                let editable = el.closest ? el.closest(editableSelector) : null;
                if (!editable) {
                    let current = el;
                    while (current) {
                        const tag = current.tagName ? current.tagName.toLowerCase() : '';
                        const contenteditable = current.getAttribute ?
                            current.getAttribute('contenteditable') : null;
                        if (tag === 'input' || tag === 'textarea' ||
                            current.isContentEditable || contenteditable === 'true' ||
                            contenteditable === '' || contenteditable === 'plaintext-only') {
                            editable = current;
                            break;
                        }
                        current = current.parentElement;
                    }
                }
                if (editable) {
                    const tag = editable.tagName.toLowerCase();
                    let field = editable.getAttribute('data-lumaleum-field') ||
                        editable.name || editable.id;
                    if (!field) {
                        field = 'lumaleum_' + Math.random().toString(36).slice(2);
                    }
                    editable.setAttribute('data-lumaleum-field', field);
                    return {
                        action: 'input',
                        field: field,
                        type: editable.type || 'text',
                        tag: tag,
                        value: editable.value !== undefined ? editable.value : (editable.textContent || ''),
                    };
                }
                let link = el.closest ? el.closest('a[href]') : null;
                if (!link) {
                    let current = el.parentElement;
                    while (current) {
                        if (current.tagName && current.tagName.toLowerCase() === 'a' && current.href) {
                            link = current;
                            break;
                        }
                        current = current.parentElement;
                    }
                }
                if (link && link.href) {
                    const href = link.href;
                    const lower = href.toLowerCase();
                    if (lower.endsWith('.apk') || lower.endsWith('.appx') ||
                        lower.endsWith('.zip') || lower.endsWith('.mp3') ||
                        lower.endsWith('.mp4') || lower.endsWith('.pdf') ||
                        lower.endsWith('.exe') || lower.endsWith('.rar')) {
                        return {action: 'download', download_url: href, file_name: href.split('/').pop()};
                    }
                    return {action: 'navigate', url: href};
                }
                const target = el.closest('button, [role="button"], label, summary, [onclick]') || el;
                if (typeof target.click === 'function') {
                    target.click();
                } else {
                    target.dispatchEvent(new MouseEvent('click', {
                        bubbles: true,
                        cancelable: true,
                        view: window,
                    }));
                }
                return {action: 'clicked'};
                }""",
                [x, y],
            )
        except Exception as exc:
            if not _is_execution_context_destroyed(exc):
                raise
            result = {"action": "clicked"}
        tab.touch()
        return result

    def _type_text(self, url, field_name, text):
        tab = self._get_or_create_tab(url)
        marker = "lumaleum_active"
        metadata = tab.page.evaluate(
            """([fieldName, marker]) => {
                const fields = document.querySelectorAll(
                    'input, textarea, [contenteditable="true"], [contenteditable=""], [contenteditable="plaintext-only"], [data-lumaleum-field]'
                );
                let el = null;
                for (let i = 0; i < fields.length; i++) {
                    const candidate = fields[i];
                    if (candidate.name === fieldName || candidate.id === fieldName ||
                        candidate.getAttribute('data-lumaleum-field') === fieldName) {
                        el = candidate;
                        break;
                    }
                }
                if (!el) return {found: false};
                const previous = document.querySelectorAll('[data-lumaleum-active-field]');
                for (let i = 0; i < previous.length; i++) {
                    previous[i].removeAttribute('data-lumaleum-active-field');
                }
                el.setAttribute('data-lumaleum-active-field', marker);
                const tag = el.tagName.toLowerCase();
                const type = (el.getAttribute('type') || '').toLowerCase();
                const name = el.getAttribute('name') || '';
                const role = (el.getAttribute('role') || '').toLowerCase();
                const contenteditable = el.getAttribute('contenteditable');
                const isContenteditable = el.isContentEditable ||
                    (contenteditable !== null &&
                     (contenteditable === '' || contenteditable.toLowerCase() === 'true' ||
                      contenteditable.toLowerCase() === 'plaintext-only'));
                return {
                    found: true,
                    search: type === 'search' || name === 'q' || role === 'combobox' ||
                        (tag === 'textarea' && name === 'q'),
                    inForm: !!el.closest('form') || !!el.form,
                    contenteditable: isContenteditable,
                };
            }""",
            [field_name, marker],
        )
        if not metadata.get("found"):
            return {"action": "error", "message": "Field not found"}
        locator = tab.page.locator('[data-lumaleum-active-field="' + marker + '"]')
        if metadata.get("contenteditable"):
            locator.type(text)
        else:
            locator.fill(text)
        should_submit = metadata.get("search") or metadata.get("inForm")
        if should_submit:
            tab.navigating = True
            try:
                tab.page.keyboard.press("Enter")
                tab.page.wait_for_load_state("domcontentloaded", timeout=10000)
            finally:
                tab.navigating = False
        tab.page.wait_for_timeout(500)
        tab.title = tab.page.title()
        tab.touch()
        if should_submit:
            return {"action": "submit", "url": tab.page.url}
        return {"action": "typed"}

    def _scroll(self, url, delta_y):
        tab = self._get_or_create_tab(url)
        tab.page.evaluate("(dy) => window.scrollBy(0, dy)", delta_y)
        tab.page.wait_for_timeout(300)
        screenshot = tab.page.screenshot(
            type="jpeg", quality=70, animations="disabled", timeout=10000
        )
        tab.touch()
        return {"screenshot": screenshot}

    def _back(self, url):
        tab = self._get_or_create_tab(url)
        tab.navigating = True
        try:
            tab.page.go_back(wait_until="domcontentloaded", timeout=10000)
        finally:
            tab.navigating = False
        tab.touch()
        return {"url": tab.page.url}

    def _forward(self, url):
        tab = self._get_or_create_tab(url)
        tab.navigating = True
        try:
            tab.page.go_forward(wait_until="domcontentloaded", timeout=10000)
        finally:
            tab.navigating = False
        tab.touch()
        return {"url": tab.page.url}

    def close_all(self):
        with self._worker_lock:
            worker = self._worker
            task_queue = self._queue
        if worker is None:
            return
        if threading.current_thread() is worker:
            self._shutdown_playwright()
            task_queue.put(None)
            return
        if not worker.is_alive():
            with self._worker_lock:
                if self._worker is worker:
                    self._worker = None
                    self._queue = queue.Queue()
            return
        future = Future()
        try:
            task_queue.put((future, self._shutdown_playwright, ()))
            task_queue.put(None)
            future.result()
        finally:
            worker.join(timeout=5)
            with self._worker_lock:
                if self._worker is worker:
                    self._worker = None
                    self._queue = queue.Queue()


_engine = None
_engine_lock = threading.Lock()


def get_engine(headless=None):
    global _engine
    with _engine_lock:
        if _engine is None:
            _engine = BrowserEngine(headless=headless)
        elif headless is not None and not _engine._initialized:
            _engine._headless = headless
        return _engine
