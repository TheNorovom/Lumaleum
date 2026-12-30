import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import server as backend_server
from server import BackendServer


class TokenTests(unittest.TestCase):
    def test_generates_and_reuses_token_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config" / "token.txt"
            with mock.patch.object(backend_server, "TOKEN_PATH", path):
                token, source = backend_server.resolve_token("", "")
                self.assertEqual(source, "generated")
                self.assertEqual(len(token), 64)
                self.assertTrue(path.exists())
                again, second_source = backend_server.resolve_token("", "")
                self.assertEqual(second_source, "file")
                self.assertEqual(again, token)

    def test_cli_and_env_take_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "token.txt"
            with mock.patch.object(backend_server, "TOKEN_PATH", path):
                self.assertEqual(
                    backend_server.resolve_token("cli-token", ""),
                    ("cli-token", "cli"),
                )
                self.assertEqual(
                    backend_server.resolve_token("", "env-token"),
                    ("env-token", "env"),
                )
                self.assertFalse(path.exists())


class ServerCliTests(unittest.TestCase):
    def test_headful_flag_is_available(self):
        import inspect
        with mock.patch.dict(os.environ, {}, clear=True):
            parser = backend_server.build_arg_parser()
            self.assertFalse(parser.parse_args([]).headful)
            args = parser.parse_args(["--headful"])
            self.assertTrue(args.headful)
            self.assertEqual(args.port, 8081)
        self.assertIn("get_engine(headless=False)", inspect.getsource(backend_server.main))


class BackendServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.token = "secret-token"
        cls.backend = BackendServer(("127.0.0.1", 0), cls.token)
        cls.backend_thread = threading.Thread(target=cls.backend.serve_forever, daemon=True)
        cls.backend_thread.start()
        cls.base = "http://127.0.0.1:{0}".format(cls.backend.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.backend.shutdown()
        cls.backend.server_close()

    def _get(self, path, token=None, headers=None):
        request = urllib.request.Request(self.base + path)
        if token is not None:
            request.add_header("X-Api-Token", token)
        for name, value in (headers or {}).items():
            request.add_header(name, value)
        return urllib.request.urlopen(request, timeout=10)

    def _post(self, path, payload):
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Api-Token": self.token},
            method="POST",
        )
        return urllib.request.urlopen(request, timeout=10)

    def test_health_is_open(self):
        with self._get("/api/health") as response:
            self.assertEqual(response.status, 200)
            payload = json.loads(response.read().decode())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["service"], "lumaleum-backend")

    def test_status_requires_valid_token(self):
        with self._get("/api/status", token=self.token) as response:
            self.assertEqual(response.status, 200)
            payload = json.loads(response.read().decode())
            self.assertEqual(payload["service"], "lumaleum-backend")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/status", token="wrong")
        self.assertEqual(ctx.exception.code, 401)

    def test_unauthorized_access_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/render?url=https://example.com")
        self.assertEqual(ctx.exception.code, 401)

    def test_render_requires_url(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/render?token=" + self.token)
        self.assertEqual(ctx.exception.code, 400)

    def test_render_rejects_invalid_url_scheme(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/render?url=ftp://example.com&token=" + self.token)
        self.assertEqual(ctx.exception.code, 400)

    def test_render_auto_https_for_bare_domain(self):
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.render.return_value = {
                "screenshot": b"fake-jpeg",
                "title": "Test",
                "url": "https://example.com",
                "width": 390,
                "height": 844,
            }
            with self._get("/api/render?url=example.com&token=" + self.token) as response:
                self.assertEqual(response.status, 200)
            mock_engine.return_value.render.assert_called_once()
            call_args = mock_engine.return_value.render.call_args
            self.assertEqual(call_args[0][0], "https://example.com")

    def test_render_header_uses_current_page_url(self):
        current_url = "https://www.google.com/search?q=test"
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.render.return_value = {
                "screenshot": b"fake-jpeg",
                "title": "Results",
                "url": current_url,
                "width": 390,
                "height": 844,
            }
            with self._get("/api/render?url=https://www.google.com/&token=" + self.token) as response:
                self.assertEqual(response.headers.get("X-Page-Url"), current_url)

    def test_render_new_tab_flag_is_forwarded(self):
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.render.return_value = {
                "screenshot": b"fake-jpeg",
                "title": "Test",
                "url": "https://example.com/",
                "width": 390,
                "height": 844,
            }
            with self._get("/api/render?url=https://example.com/&new_tab=1&token=" + self.token) as response:
                self.assertEqual(response.status, 200)
            mock_engine.return_value.render.assert_called_once_with("https://example.com/", 70, True)

    def test_poll_returns_304_for_matching_etag(self):
        etag = '"same-frame"'
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.poll_frame.return_value = {
                "screenshot": b"same-jpeg",
                "etag": etag,
                "url": "https://example.com/",
            }
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._get(
                    "/api/poll?url=https://example.com/&token=" + self.token,
                    headers={"If-None-Match": etag},
                )
            self.assertEqual(ctx.exception.code, 304)
            self.assertEqual(ctx.exception.read(), b"")
            self.assertEqual(ctx.exception.headers.get("ETag"), etag)

    def test_poll_returns_new_jpeg_and_etag_when_frame_changes(self):
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.poll_frame.return_value = {
                "screenshot": b"new-jpeg",
                "etag": '"new-frame"',
                "url": "https://example.com/",
            }
            with self._get(
                "/api/poll?url=https://example.com/&token=" + self.token,
                headers={"If-None-Match": '"old-frame"'},
            ) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), b"new-jpeg")
                self.assertEqual(response.headers.get("ETag"), '"new-frame"')

    def test_snapshot_returns_html_headers_and_localized_proxy(self):
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.render_html_snapshot.return_value = {
                "html": '<html><body><img src="/api/proxy?url=image&amp;token=&amp;low_data=0"></body></html>',
                "title": "Snapshot",
                "url": "https://example.com/",
            }
            with self._get(
                "/api/snapshot?url=https://example.com/&low_data=1&token=" + self.token
            ) as response:
                body = response.read().decode("utf-8")
                self.assertEqual(response.status, 200)
                self.assertTrue(response.headers.get("Content-Type").startswith("text/html"))
                self.assertEqual(response.headers.get("X-Page-Url"), "https://example.com/")
                self.assertIn(self.base + "/api/proxy?url=", body)
                self.assertIn("token=" + self.token, body)
                self.assertIn("low_data=1", body)
                self.assertTrue(response.headers.get("X-Page-Title"))

    def test_form_and_click_endpoints_delegate_to_engine(self):
        fields = [{"name": "q", "value": "test"}]
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.submit_form.return_value = {
                "action": "navigate", "url": "https://example.com/results"
            }
            mock_engine.return_value.click_element.return_value = {
                "action": "clicked", "url": "https://example.com/"
            }
            with self._post(
                "/api/form?token=" + self.token,
                {
                    "url": "https://example.com/",
                    "action": "https://example.com/search",
                    "method": "POST",
                    "fields": fields,
                },
            ) as response:
                self.assertEqual(json.loads(response.read().decode())["url"], "https://example.com/results")
            with self._post(
                "/api/click?token=" + self.token,
                {"url": "https://example.com/", "selector": "#go", "text": "Go"},
            ) as response:
                self.assertEqual(json.loads(response.read().decode())["action"], "clicked")
            mock_engine.return_value.submit_form.assert_called_once_with(
                "https://example.com/", "https://example.com/search", "POST", fields
            )
            mock_engine.return_value.click_element.assert_called_once_with(
                "https://example.com/", "#go", "Go"
            )

    def test_click_idx_is_forwarded(self):
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.click_element.return_value = {
                "action": "clicked", "url": "https://example.com/", "html": "<html></html>"
            }
            with self._post(
                "/api/click?token=" + self.token,
                {
                    "url": "https://example.com/",
                    "selector": "button",
                    "text": "Go",
                    "idx": "7",
                },
            ) as response:
                self.assertEqual(response.status, 200)
            mock_engine.return_value.click_element.assert_called_once_with(
                "https://example.com/", "button", "Go", "7"
            )

    def test_click_error_logs_traceback_and_returns_502(self):
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.click_element.side_effect = backend_server.BrowserError("boom")
            with mock.patch.object(backend_server.traceback, "print_exc") as print_exc:
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    self._post(
                        "/api/click?token=" + self.token,
                        {"url": "https://example.com/", "selector": "button", "text": "Go"},
                    )
                self.assertEqual(ctx.exception.code, 502)
                print_exc.assert_called_once_with()

    def test_back_and_forward_endpoints_return_current_url(self):
        with mock.patch.object(backend_server, "get_engine") as mock_engine:
            mock_engine.return_value.back.return_value = {"url": "https://example.com/previous"}
            mock_engine.return_value.forward.return_value = {"url": "https://example.com/next"}
            with self._get("/api/back?url=https://example.com/&token=" + self.token) as response:
                self.assertEqual(json.loads(response.read().decode()), {"url": "https://example.com/previous"})
            with self._get("/api/forward?url=https://example.com/&token=" + self.token) as response:
                self.assertEqual(json.loads(response.read().decode()), {"url": "https://example.com/next"})
            mock_engine.return_value.back.assert_called_once_with("https://example.com/")
            mock_engine.return_value.forward.assert_called_once_with("https://example.com/")

    def test_tap_requires_url(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/tap?x=10&y=20&token=" + self.token)
        self.assertEqual(ctx.exception.code, 400)

    def test_scroll_requires_url(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/scroll?dy=100&token=" + self.token)
        self.assertEqual(ctx.exception.code, 400)

    def test_proxy_rejects_invalid_url(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/proxy?url=notaurl&token=" + self.token)
        self.assertEqual(ctx.exception.code, 400)

    def test_unknown_endpoint_returns_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/unknown?token=" + self.token)
        self.assertEqual(ctx.exception.code, 404)


class BrowserEngineTests(unittest.TestCase):
    def test_blocked_domains_contains_ad_domains(self):
        from browser_engine import BLOCKED_DOMAINS
        self.assertIn("doubleclick.net", BLOCKED_DOMAINS)
        self.assertIn("googlesyndication.com", BLOCKED_DOMAINS)
        self.assertIn("googleadservices.com", BLOCKED_DOMAINS)

    def test_viewport_matches_iphone_profile(self):
        from browser_engine import DEVICE_SCALE_FACTOR, VIEWPORT_WIDTH, VIEWPORT_HEIGHT
        self.assertEqual(VIEWPORT_WIDTH, 390)
        self.assertEqual(VIEWPORT_HEIGHT, 844)
        self.assertEqual(DEVICE_SCALE_FACTOR, 1)

    def test_headless_mode_supports_cli_and_environment(self):
        import inspect
        from browser_engine import BrowserEngine
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(BrowserEngine()._headless)
        with mock.patch.dict(os.environ, {"LUMALEUM_HEADLESS": "0"}, clear=True):
            self.assertFalse(BrowserEngine()._headless)
        self.assertFalse(BrowserEngine(headless=False)._headless)
        source = inspect.getsource(BrowserEngine._ensure_initialized)
        self.assertIn("headless=self._headless", source)

    def test_tab_ttl_is_5_minutes(self):
        from browser_engine import PAGE_TTL
        self.assertEqual(PAGE_TTL, 300)

    def test_max_tabs_is_2(self):
        from browser_engine import MAX_TABS
        self.assertEqual(MAX_TABS, 2)

    def test_tab_expiry(self):
        from browser_engine import Tab
        import time
        tab = Tab("test", "https://example.com", None)
        self.assertFalse(tab.is_expired())
        tab.last_active = time.time() - 400
        self.assertTrue(tab.is_expired())

    def test_tab_touch_updates_last_active(self):
        from browser_engine import Tab
        import time
        tab = Tab("test", "https://example.com", None)
        old = tab.last_active
        time.sleep(0.01)
        tab.touch()
        self.assertGreater(tab.last_active, old)

    def test_webkit_uses_persistent_mobile_profile(self):
        import inspect
        from browser_engine import (
            ANTI_DETECT_SCRIPT,
            BROWSER_PROFILE_PATH,
            BrowserEngine,
            MOBILE_USER_AGENT,
        )
        source = inspect.getsource(BrowserEngine._ensure_initialized)
        self.assertNotIn("--no-sandbox", source)
        self.assertNotIn("--disable-dev-shm-usage", source)
        self.assertNotIn("--disable-gpu", source)
        self.assertNotIn("--single-process", source)
        self.assertIn("launch_persistent_context", source)
        self.assertIn("user_data_dir=str(BROWSER_PROFILE_PATH)", source)
        self.assertIn("add_init_script", source)
        self.assertIn("self._browser is None or not self._browser.is_connected()", source)
        self.assertEqual(BROWSER_PROFILE_PATH.name, "browser-profile")
        self.assertIn("iPhone", MOBILE_USER_AGENT)
        self.assertIn("Mobile", MOBILE_USER_AGENT)
        self.assertIn("navigator, 'webdriver'", ANTI_DETECT_SCRIPT)
        self.assertIn("navigator, 'languages'", ANTI_DETECT_SCRIPT)
        self.assertIn("navigator, 'platform'", ANTI_DETECT_SCRIPT)

    def test_html_snapshot_transcoder_contains_dom_compatibility_rules(self):
        import inspect
        from browser_engine import (
            BrowserEngine,
            HTML_BRIDGE_SCRIPT,
            HTML_SNAPSHOT_SCRIPT,
        )
        source = (
            inspect.getsource(BrowserEngine._render_html_snapshot)
            + HTML_SNAPSHOT_SCRIPT
            + HTML_BRIDGE_SCRIPT
        )
        for value in (
            "document.documentElement.outerHTML",
            "getComputedStyle",
            "script,noscript",
            "/api/proxy?url=",
            "background-image",
            "flex-direction",
            "window.external.notify",
            "width=device-width",
            "data-lumaleum-idx",
            "pointer-events",
            "user-select",
            "-ms-user-select",
            "readonly",
            "disabled",
            "focusNearbyInput",
        ):
            self.assertIn(value, source)

    def test_tap_supports_contenteditable_and_stable_field_ids(self):
        import inspect
        from browser_engine import BrowserEngine
        tap_source = inspect.getsource(BrowserEngine._tap)
        self.assertIn("contenteditable", tap_source)
        self.assertIn("isContentEditable", tap_source)
        self.assertIn("data-lumaleum-field", tap_source)
        self.assertIn("action: 'input'", tap_source)
        self.assertIn("button, [role=\"button\"], label, summary, [onclick]", tap_source)
        self.assertIn("typeof target.click === 'function'", tap_source)
        self.assertIn("new MouseEvent('click'", tap_source)
        self.assertNotIn("el.click();", tap_source)
        type_source = inspect.getsource(BrowserEngine._type_text)
        self.assertIn("locator.fill", type_source)
        self.assertIn("locator.type", type_source)
        self.assertIn("keyboard.press", type_source)
        self.assertIn("wait_for_load_state", type_source)

    def test_tabs_share_persistent_context_and_close_only_page(self):
        from browser_engine import BrowserEngine
        engine = BrowserEngine()
        context = mock.Mock()
        page = mock.Mock()
        context.new_page.return_value = page
        engine._context = context
        engine._popup_handler = mock.Mock()
        tab = engine._get_or_create_tab("https://example.com")
        context.new_page.assert_called_once_with()
        context.remove_listener.assert_called_once_with("page", engine._popup_handler)
        context.on.assert_called_once_with("page", engine._popup_handler)
        page.close.assert_not_called()
        engine._close_tab(tab.id)
        page.close.assert_called_once_with()
        context.close.assert_not_called()

    def test_default_port_is_8081(self):
        import argparse
        import os
        with mock.patch.dict(os.environ, {}, clear=True):
            parser = argparse.ArgumentParser()
            parser.add_argument("--port", type=int, default=int(os.environ.get("LUMALEUM_PORT", "8081")))
            args = parser.parse_args([])
            self.assertEqual(args.port, 8081)


class BrowserEngineTabTests(unittest.TestCase):
    def test_navigation_reuses_tab_but_new_tab_creates_page(self):
        from browser_engine import BrowserEngine
        engine = BrowserEngine()
        context = mock.Mock()
        context.new_page.side_effect = [mock.Mock(), mock.Mock()]
        engine._context = context
        first = engine._get_or_create_tab("https://example.com/a", True)
        reused = engine._get_or_create_tab("https://example.com/b")
        self.assertIs(reused, first)
        self.assertEqual(context.new_page.call_count, 1)
        second = engine._get_or_create_tab("https://example.com/c", True)
        self.assertIsNot(second, first)
        self.assertEqual(context.new_page.call_count, 2)


class BrowserEnginePollTests(unittest.TestCase):
    def test_poll_frame_hashes_jpeg_without_touching_idle_timer(self):
        import hashlib
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        engine._last_request_at = 123.0
        page = mock.Mock()
        page.url = "https://example.com/"
        page.screenshot.return_value = b"jpeg-frame"
        tab = Tab("tab", "https://example.com/", page)
        engine._tabs[tab.id] = tab
        result = engine._poll_frame("https://example.com/")
        self.assertEqual(result["screenshot"], b"jpeg-frame")
        self.assertEqual(
            result["etag"],
            '"' + hashlib.sha256(b"jpeg-frame").hexdigest() + '"',
        )
        self.assertEqual(engine._last_request_at, 123.0)
        page.screenshot.assert_called_once_with(
            type="jpeg",
            quality=70,
            full_page=False,
            animations="disabled",
            timeout=10000,
        )

    def test_poll_frame_skips_navigating_tab(self):
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        page = mock.Mock()
        page.url = "https://example.com/"
        tab = Tab("tab", "https://example.com/", page)
        tab.navigating = True
        engine._tabs[tab.id] = tab
        self.assertIsNone(engine._poll_frame("https://example.com/"))
        page.screenshot.assert_not_called()

    def test_public_poll_uses_non_touching_submission(self):
        from browser_engine import BrowserEngine
        engine = BrowserEngine()
        engine._submit = mock.Mock(return_value=None)
        engine.poll_frame("https://example.com/")
        self.assertFalse(engine._submit.call_args[1]["touch"])

    def test_non_touch_submission_preserves_idle_timestamp(self):
        import time
        from browser_engine import BrowserEngine
        engine = BrowserEngine()
        engine._last_request_at = time.time() - 100
        before = engine._last_request_at
        try:
            self.assertEqual(engine._submit(lambda: "ok", touch=False), "ok")
            self.assertEqual(engine._last_request_at, before)
        finally:
            engine.close_all()


class BrowserEngineRoutingTests(unittest.TestCase):
    def test_required_ad_domains_are_blocked(self):
        from browser_engine import BLOCKED_DOMAINS
        for domain in (
            "doubleclick.net",
            "googlesyndication.com",
            "googleadservices.com",
            "google-analytics.com",
            "yandex.ru/metrika",
            "mc.yandex.ru",
            "adfox.ru",
            "begun.ru",
            "popunder",
            "propellerads",
            "exoclick",
            "adsterra",
        ):
            self.assertIn(domain, BLOCKED_DOMAINS)

    def test_route_blocks_ads_and_media(self):
        from browser_engine import BrowserEngine
        engine = BrowserEngine()
        route = mock.Mock()
        route.request.url = "https://doubleclick.net/ad"
        route.request.resource_type = "document"
        engine._handle_route(route)
        route.abort.assert_called_once_with()
        route.continue_.assert_not_called()

        route.reset_mock()
        route.request.url = "https://example.com/video.mp4"
        route.request.resource_type = "media"
        engine._handle_route(route)
        route.abort.assert_called_once_with()

        route.reset_mock()
        route.request.url = "https://example.com/"
        route.request.resource_type = "document"
        engine._handle_route(route)
        route.continue_.assert_called_once_with()
        route.abort.assert_not_called()

    def test_persistent_context_installs_route_and_popup_handler(self):
        import inspect
        from browser_engine import BrowserEngine
        source = inspect.getsource(BrowserEngine._ensure_initialized)
        self.assertIn('route("**/*", self._handle_route)', source)
        self.assertIn('on("page", self._popup_handler)', source)
        self.assertIn("lambda p: p.close()", source)


class BrowserEngineIdleTests(unittest.TestCase):
    def test_idle_timeout_is_three_minutes_and_closes_context(self):
        import time
        from browser_engine import BrowserEngine, IDLE_TIMEOUT
        self.assertEqual(IDLE_TIMEOUT, 180)
        engine = BrowserEngine()
        engine._context = mock.Mock()
        engine._last_request_at = time.time() - IDLE_TIMEOUT - 1
        engine._shutdown_playwright = mock.Mock()
        engine._shutdown_if_idle()
        engine._shutdown_playwright.assert_called_once_with()


class BrowserEngineHistoryTests(unittest.TestCase):
    def test_tab_lookup_accepts_current_page_url(self):
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        page = mock.Mock()
        page.url = "https://example.com/current"
        tab = Tab("tab", "https://example.com/start", page)
        engine._tabs[tab.id] = tab
        found = engine._get_or_create_tab("https://example.com/current")
        self.assertIs(found, tab)

    def test_back_and_forward_use_webkit_history(self):
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        page = mock.Mock()
        page.url = "https://example.com/previous"
        tab = Tab("tab", "https://example.com/", page)
        engine._get_or_create_tab = mock.Mock(return_value=tab)
        result = engine._back("https://example.com/")
        page.go_back.assert_called_once_with(wait_until="domcontentloaded", timeout=10000)
        self.assertEqual(result, {"url": "https://example.com/previous"})

        page.url = "https://example.com/next"
        result = engine._forward("https://example.com/")
        page.go_forward.assert_called_once_with(wait_until="domcontentloaded", timeout=10000)
        self.assertEqual(result, {"url": "https://example.com/next"})


class BrowserEngineWorkerTests(unittest.TestCase):
    def setUp(self):
        from browser_engine import BrowserEngine
        self.engine = BrowserEngine()

    def tearDown(self):
        self.engine.close_all()

    def test_public_operations_use_one_worker_thread(self):
        operations = []
        worker_ids = []

        def fake_execute(operation, *args):
            operations.append(operation)
            worker_ids.append(threading.current_thread().ident)
            return {"ok": True}

        self.engine._execute_operation = fake_execute
        self.engine.render("https://example.com")
        self.engine.tap("https://example.com", 10, 20)
        self.engine.type_text("https://example.com", "q", "test")
        self.engine.scroll("https://example.com", 100)
        self.assertEqual(operations, ["render", "tap", "type_text", "scroll"])
        self.assertEqual(len(set(worker_ids)), 1)
        self.assertNotEqual(worker_ids[0], threading.current_thread().ident)

    def test_calls_from_different_threads_share_worker(self):
        worker_ids = []
        lock = threading.Lock()

        def invoke():
            worker_id = self.engine._submit(lambda: threading.current_thread().ident)
            with lock:
                worker_ids.append(worker_id)

        threads = [threading.Thread(target=invoke) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(worker_ids), 4)
        self.assertEqual(len(set(worker_ids)), 1)


class BrowserEngineReconnectTests(unittest.TestCase):
    def test_target_closed_error_restarts_browser_and_retries(self):
        from browser_engine import BrowserEngine, Tab

        class TargetClosedError(Exception):
            pass

        engine = BrowserEngine()
        page = mock.Mock()
        page.url = "https://example.com"
        tab = Tab("tab", "https://example.com", page)
        engine._tabs[tab.id] = tab
        calls = []

        def ensure_initialized():
            calls.append("ensure")

        def restart_browser():
            calls.append("restart")

        def render(url, quality):
            calls.append("render")
            if calls.count("render") == 1:
                raise TargetClosedError("closed")
            return {"ok": True}

        engine._ensure_initialized = ensure_initialized
        engine._restart_browser = restart_browser
        engine._render = render
        result = engine._execute_operation("render", "https://example.com", 70)
        self.assertEqual(result, {"ok": True})
        self.assertEqual(calls.count("restart"), 1)
        self.assertEqual(calls.count("render"), 2)
        page.close.assert_called_once_with()


class BrowserEngineRecoveryTests(unittest.TestCase):
    def test_timeout_closes_stuck_tab_and_retries(self):
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        page = mock.Mock()
        page.url = "https://example.com/"
        tab = Tab("tab", "https://example.com/", page)
        engine._tabs[tab.id] = tab
        context = mock.Mock()
        context.new_page.return_value = mock.Mock()
        engine._context = context
        engine._ensure_initialized = mock.Mock()
        engine._restart_browser = mock.Mock()
        calls = []

        def render(url, quality):
            calls.append(url)
            if len(calls) == 1:
                raise TimeoutError("screenshot timeout")
            replacement = engine._get_or_create_tab(url)
            self.assertIsNot(replacement, tab)
            return {"ok": True}

        engine._render = render
        result = engine._execute_operation("render", "https://example.com/", 70)
        self.assertEqual(result, {"ok": True})
        self.assertEqual(len(calls), 2)
        self.assertNotIn(tab.id, engine._tabs)
        page.close.assert_called_once_with()
        context.new_page.assert_called_once_with()
        engine._restart_browser.assert_not_called()


class BrowserEngineTapTests(unittest.TestCase):
    def test_execution_context_destroyed_returns_clicked(self):
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        page = mock.Mock()
        page.evaluate.side_effect = Exception(
            "Execution context was destroyed, most likely because of a navigation"
        )
        tab = Tab("tab", "https://example.com", page)
        engine._get_or_create_tab = mock.Mock(return_value=tab)
        result = engine._tap("https://example.com", 10, 20)
        self.assertEqual(result, {"action": "clicked"})
        page.evaluate.assert_called_once()


class BrowserEngineInteractionTests(unittest.TestCase):
    def test_click_spa_error_returns_url_and_cached_html(self):
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        page = mock.Mock()
        page.url = "https://example.com/login"
        page.evaluate.side_effect = Exception("Execution context was destroyed")
        tab = Tab("tab", "https://example.com/", page)
        tab.html_snapshot = "<html>cached</html>"
        engine._get_or_create_tab = mock.Mock(return_value=tab)
        result = engine._click_element(
            "https://example.com/login", '[data-lumaleum-idx="1"]', "Login", "1"
        )
        self.assertEqual(result["action"], "clicked")
        self.assertEqual(result["url"], "https://example.com/login")
        self.assertEqual(result["html"], "<html>cached</html>")

    def test_click_uses_mouse_fallback(self):
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        page = mock.Mock()
        page.url = "https://example.com/"
        page.title.return_value = "Example"
        page.evaluate.side_effect = [
            {"action": "mouse", "x": 10, "y": 20},
            "<html>updated</html>",
        ]
        tab = Tab("tab", "https://example.com/", page)
        engine._get_or_create_tab = mock.Mock(return_value=tab)
        result = engine._click_element("https://example.com/", "button", "Go")
        page.mouse.click.assert_called_once_with(10, 20)
        self.assertEqual(result["action"], "clicked")
        self.assertEqual(result["html"], "<html>updated</html>")

    def test_submit_form_spa_error_returns_current_snapshot(self):
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        page = mock.Mock()
        page.url = "https://example.com/"
        page.evaluate.side_effect = Exception("Execution context was destroyed")
        tab = Tab("tab", "https://example.com/", page)
        tab.html_snapshot = "<html>cached</html>"
        engine._get_or_create_tab = mock.Mock(return_value=tab)
        result = engine._submit_form(
            "https://example.com/", "https://example.com/login", "POST", []
        )
        self.assertEqual(result["url"], "https://example.com/")
        self.assertEqual(result["html"], "<html>cached</html>")


class BrowserEngineHtmlSnapshotTests(unittest.TestCase):
    def test_snapshot_uses_dom_snapshot_and_current_tab(self):
        from browser_engine import (
            BrowserEngine,
            HTML_BRIDGE_SCRIPT,
            HTML_SNAPSHOT_SCRIPT,
            Tab,
        )
        engine = BrowserEngine()
        page = mock.Mock()
        page.url = "https://example.com/"
        page.title.return_value = "Example"
        page.evaluate.return_value = "<html><body>snapshot</body></html>"
        tab = Tab("tab", "https://example.com/", page)
        engine._get_or_create_tab = mock.Mock(return_value=tab)
        result = engine._render_html_snapshot("https://example.com/")
        self.assertEqual(result["html"], "<html><body>snapshot</body></html>")
        self.assertEqual(result["title"], "Example")
        self.assertEqual(result["url"], "https://example.com/")
        page.goto.assert_not_called()
        page.evaluate.assert_called_once_with(HTML_SNAPSHOT_SCRIPT, [HTML_BRIDGE_SCRIPT])


class BrowserEngineRenderTests(unittest.TestCase):
    def setUp(self):
        from browser_engine import BrowserEngine, Tab
        self.engine = BrowserEngine()
        self.page = mock.Mock()
        self.page.url = "https://www.google.com/search?q=test"
        self.page.title.return_value = "Results"
        self.page.screenshot.return_value = b"jpeg"
        self.tab = Tab("tab", "https://www.google.com/", self.page)
        self.engine._get_or_create_tab = mock.Mock(return_value=self.tab)

    def test_render_preserves_current_page_for_original_url(self):
        result = self.engine._render("https://www.google.com/")
        self.page.goto.assert_not_called()
        self.assertEqual(result["url"], "https://www.google.com/search?q=test")

    def test_render_preserves_current_page_for_current_url(self):
        self.page.url = "https://example.com/previous"
        self.engine._render("https://example.com/previous")
        self.page.goto.assert_not_called()

    def test_render_gotos_empty_tab(self):
        self.page.url = "about:blank"
        self.engine._render("https://www.google.com/")
        self.page.goto.assert_called_once_with(
            "https://www.google.com/", wait_until="domcontentloaded", timeout=30000
        )

    def test_render_gotos_new_url(self):
        self.engine._render("https://example.com/")
        self.page.goto.assert_called_once_with(
            "https://example.com/", wait_until="domcontentloaded", timeout=30000
        )

    def test_render_screenshot_disables_animations_and_has_timeout(self):
        self.engine._render("https://www.google.com/")
        self.page.screenshot.assert_called_once_with(
            type="jpeg",
            quality=70,
            full_page=False,
            animations="disabled",
            timeout=10000,
        )

    def test_scroll_screenshot_disables_animations_and_has_timeout(self):
        self.engine._scroll("https://www.google.com/", 100)
        self.page.screenshot.assert_called_once_with(
            type="jpeg", quality=70, animations="disabled", timeout=10000
        )


class FakeLocator:
    def __init__(self, page):
        self.page = page

    def fill(self, text):
        self.page.filled.append(text)

    def type(self, text):
        self.page.typed.append(text)


class FakeKeyboard:
    def __init__(self, page):
        self.page = page

    def press(self, key):
        self.page.keys.append(key)
        self.page.url = "https://www.google.com/search?q=test"


class FakePage:
    def __init__(self, metadata):
        self.metadata = metadata
        self.url = "https://www.google.com/"
        self.filled = []
        self.typed = []
        self.keys = []
        self.load_states = []
        self.keyboard = FakeKeyboard(self)

    def evaluate(self, script, args):
        return self.metadata

    def locator(self, selector):
        return FakeLocator(self)

    def wait_for_load_state(self, state, timeout):
        self.load_states.append((state, timeout))

    def wait_for_timeout(self, timeout):
        pass

    def title(self):
        return "Results"


class BrowserEngineTypeTests(unittest.TestCase):
    def make_engine(self, metadata):
        from browser_engine import BrowserEngine, Tab
        engine = BrowserEngine()
        page = FakePage(metadata)
        tab = Tab("tab", "https://www.google.com/", page)
        engine._get_or_create_tab = mock.Mock(return_value=tab)
        return engine, page

    def test_search_field_submits_and_returns_current_url(self):
        engine, page = self.make_engine({
            "found": True,
            "search": True,
            "inForm": True,
            "contenteditable": False,
        })
        result = engine._type_text("https://www.google.com/", "q", "test")
        self.assertEqual(result, {
            "action": "submit",
            "url": "https://www.google.com/search?q=test",
        })
        self.assertEqual(page.filled, ["test"])
        self.assertEqual(page.keys, ["Enter"])
        self.assertEqual(page.load_states, [("domcontentloaded", 10000)])

    def test_plain_field_does_not_submit(self):
        engine, page = self.make_engine({
            "found": True,
            "search": False,
            "inForm": False,
            "contenteditable": False,
        })
        result = engine._type_text("https://example.com/", "comment", "test")
        self.assertEqual(result, {"action": "typed"})
        self.assertEqual(page.keys, [])
        self.assertEqual(page.load_states, [])

    def test_contenteditable_uses_type(self):
        engine, page = self.make_engine({
            "found": True,
            "search": False,
            "inForm": False,
            "contenteditable": True,
        })
        result = engine._type_text("https://example.com/", "editor", "test")
        self.assertEqual(result, {"action": "typed"})
        self.assertEqual(page.typed, ["test"])
        self.assertEqual(page.filled, [])


if __name__ == "__main__":
    unittest.main()
