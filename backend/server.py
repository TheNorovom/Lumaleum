"""Lumaleum backend — HTTP API for the cloud browser client.

Standard library HTTP server with token authentication.
Delegates rendering to browser_engine (headless WebKit via Playwright).

Authentication: X-Api-Token header or ?token= query parameter.
Environment / CLI:
    LUMALEUM_HOST (default 0.0.0.0), LUMALEUM_PORT (default 8081),
    LUMALEUM_TOKEN (optional — auto-generated if not provided).
"""

import argparse
import hmac
import json
import os
import secrets
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from browser_engine import BrowserError, get_engine

TOKEN_PATH = Path.home() / ".config" / "lumaleum" / "token.txt"


def _normalize_etag(value):
    value = value.strip()
    if value.startswith("W/"):
        value = value[2:]
    return value.strip('"')


def _localize_snapshot_html(html, base_url, token, low_data):
    if base_url:
        replacements = (
            ('="/api/proxy?url=', '="' + base_url + '/api/proxy?url='),
            ("='/api/proxy?url=", "='" + base_url + '/api/proxy?url='),
            ('url("/api/proxy?url=', 'url("' + base_url + '/api/proxy?url='),
            ('url(&quot;/api/proxy?url=', 'url(&quot;' + base_url + '/api/proxy?url='),
            ("url('/api/proxy?url=", "url('" + base_url + "/api/proxy?url="),
            ("url(&#39;/api/proxy?url=", "url(&#39;" + base_url + "/api/proxy?url="),
            ('url(/api/proxy?url=', 'url(' + base_url + '/api/proxy?url='),
        )
        for old, new in replacements:
            html = html.replace(old, new)
    encoded_token = quote(token, safe="")
    low_data_value = "1" if low_data else "0"
    html = html.replace(
        "&token=&low_data=0",
        "&token=" + encoded_token + "&low_data=" + low_data_value,
    )
    html = html.replace(
        "&amp;token=&amp;low_data=0",
        "&amp;token=" + encoded_token + "&amp;low_data=" + low_data_value,
    )
    return html


class BackendServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, token):
        super().__init__(address, RequestHandler)
        self.token = token


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "LumaleumBackend/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_binary(self, status, data, content_type, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _send_empty(self, status, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Length", "0")
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()

    def _authorized(self, query):
        token = self.headers.get("X-Api-Token") or query.get("token", [""])[0]
        return hmac.compare_digest(token, self.server.token)

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        if parsed.path == "/api/health":
            self._send_json(200, {"ok": True, "service": "lumaleum-backend"})
            return

        if not self._authorized(query):
            self._send_json(401, {"error": "invalid token"})
            return

        try:
            if parsed.path == "/api/status":
                self._send_json(200, {"ok": True, "service": "lumaleum-backend", "version": "1.0.0"})
            elif parsed.path == "/api/render":
                self._handle_render(query)
            elif parsed.path == "/api/snapshot":
                self._handle_snapshot(query)
            elif parsed.path == "/api/tap":
                self._handle_tap(query)
            elif parsed.path == "/api/scroll":
                self._handle_scroll(query)
            elif parsed.path == "/api/poll":
                self._handle_poll(query)
            elif parsed.path == "/api/back":
                self._handle_history(query, False)
            elif parsed.path == "/api/forward":
                self._handle_history(query, True)
            elif parsed.path == "/api/proxy":
                self._handle_proxy(query)
            else:
                self._send_json(404, {"error": "not found"})
        except BrowserError as exc:
            traceback.print_exc()
            self._send_json(502, {"error": str(exc)})
        except (ValueError, KeyError) as exc:
            traceback.print_exc()
            self._send_json(400, {"error": str(exc)})
        except Exception as exc:
            traceback.print_exc()
            self._send_json(502, {"error": str(exc)})

    def do_POST(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        if not self._authorized(query):
            self._send_json(401, {"error": "invalid token"})
            return

        try:
            if parsed.path == "/api/type":
                self._handle_type(query)
            elif parsed.path == "/api/form":
                self._handle_form()
            elif parsed.path == "/api/click":
                self._handle_click()
            else:
                self._send_json(404, {"error": "not found"})
        except BrowserError as exc:
            traceback.print_exc()
            self._send_json(502, {"error": str(exc)})
        except (ValueError, KeyError) as exc:
            traceback.print_exc()
            self._send_json(400, {"error": str(exc)})
        except Exception as exc:
            traceback.print_exc()
            self._send_json(502, {"error": str(exc)})

    def _handle_render(self, query):
        url = query.get("url", [""])[0]
        quality = int(query.get("quality", ["70"])[0])
        if not url:
            self._send_json(400, {"error": "missing url"})
            return
        if not url.startswith(("http://", "https://")):
            if "://" in url:
                self._send_json(400, {"error": "invalid url scheme"})
                return
            if "." in url and " " not in url:
                url = "https://" + url
            else:
                self._send_json(400, {"error": "invalid url"})
                return
        new_tab = query.get("new_tab", ["0"])[0] == "1"
        engine = get_engine()
        result = engine.render(url, quality, True) if new_tab else engine.render(url, quality)
        page_url = result["url"]
        import base64
        title_b64 = base64.b64encode(result["title"].encode("utf-8")).decode("ascii")
        self._send_binary(
            200,
            result["screenshot"],
            "image/jpeg",
            {"X-Page-Title": title_b64, "X-Page-Url": page_url},
        )

    def _handle_snapshot(self, query):
        url = query.get("url", [""])[0]
        if not url:
            self._send_json(400, {"error": "missing url"})
            return
        if not url.startswith(("http://", "https://")):
            if "://" in url:
                self._send_json(400, {"error": "invalid url scheme"})
                return
            if "." in url and " " not in url:
                url = "https://" + url
            else:
                self._send_json(400, {"error": "invalid url"})
                return
        new_tab = query.get("new_tab", ["0"])[0] == "1"
        low_data = query.get("low_data", ["0"])[0] == "1"
        engine = get_engine()
        result = engine.render_html_snapshot(url, True) if new_tab else engine.render_html_snapshot(url)
        host = self.headers.get("Host", "")
        base_url = "http://" + host if host else ""
        html = _localize_snapshot_html(result["html"], base_url, self.server.token, low_data)
        import base64
        title_b64 = base64.b64encode(result["title"].encode("utf-8")).decode("ascii")
        self._send_binary(
            200,
            html.encode("utf-8"),
            "text/html; charset=utf-8",
            {"X-Page-Title": title_b64, "X-Page-Url": result["url"]},
        )

    def _handle_tap(self, query):
        url = query.get("url", [""])[0]
        x = int(query.get("x", ["0"])[0])
        y = int(query.get("y", ["0"])[0])
        if not url:
            self._send_json(400, {"error": "missing url"})
            return
        engine = get_engine()
        result = engine.tap(url, x, y)
        self._send_json(200, result)

    def _handle_type(self, query):
        url = query.get("url", [""])[0]
        field = query.get("field", [""])[0]
        if not url or not field:
            self._send_json(400, {"error": "missing url or field"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        text = self.rfile.read(length).decode("utf-8") if length > 0 else ""
        engine = get_engine()
        result = engine.type_text(url, field, text)
        self._send_json(200, result)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        return json.loads(body)

    def _handle_form(self):
        payload = self._read_json_body()
        url = payload.get("url", "")
        if not url:
            self._send_json(400, {"error": "missing url"})
            return
        result = get_engine().submit_form(
            url,
            payload.get("action", ""),
            payload.get("method", "GET"),
            payload.get("fields", []),
        )
        self._send_json(200, result)

    def _handle_click(self):
        payload = self._read_json_body()
        url = payload.get("url", "")
        if not url:
            self._send_json(400, {"error": "missing url"})
            return
        idx = payload.get("idx", "")
        if idx:
            result = get_engine().click_element(
                url,
                payload.get("selector", ""),
                payload.get("text", ""),
                idx,
            )
        else:
            result = get_engine().click_element(
                url,
                payload.get("selector", ""),
                payload.get("text", ""),
            )
        self._send_json(200, result)

    def _handle_scroll(self, query):
        url = query.get("url", [""])[0]
        dy = int(query.get("dy", ["0"])[0])
        if not url:
            self._send_json(400, {"error": "missing url"})
            return
        engine = get_engine()
        result = engine.scroll(url, dy)
        self._send_binary(200, result["screenshot"], "image/jpeg")

    def _handle_poll(self, query):
        url = query.get("url", [""])[0]
        if not url:
            self._send_json(400, {"error": "missing url"})
            return
        result = get_engine().poll_frame(url)
        if not result:
            self._send_empty(204)
            return
        etag = result["etag"]
        normalized_etag = _normalize_etag(etag)
        candidates = [
            _normalize_etag(value)
            for value in self.headers.get("If-None-Match", "").split(",")
        ]
        if normalized_etag in candidates or "*" in candidates:
            self._send_empty(304, {"ETag": etag})
            return
        self._send_binary(
            200,
            result["screenshot"],
            "image/jpeg",
            {"ETag": etag, "X-Page-Url": result.get("url", "")},
        )

    def _handle_history(self, query, forward):
        url = query.get("url", [""])[0]
        if not url:
            self._send_json(400, {"error": "missing url"})
            return
        engine = get_engine()
        result = engine.forward(url) if forward else engine.back(url)
        self._send_json(200, result)

    def _handle_proxy(self, query):
        import urllib.request
        url = query.get("url", [""])[0]
        if not url.startswith(("http://", "https://")):
            self._send_json(400, {"error": "invalid url"})
            return
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            upstream = urllib.request.urlopen(req, timeout=60)
            data = upstream.read()
            content_type = upstream.headers.get("Content-Type", "application/octet-stream")
            file_name = url.split("/")[-1] or "download.bin"
            headers = {}
            if query.get("inline", ["0"])[0] != "1":
                headers["Content-Disposition"] = f'attachment; filename="{file_name}"'
            self._send_binary(200, data, content_type, headers)
        except Exception as exc:
            traceback.print_exc()
            self._send_json(502, {"error": str(exc)})


def resolve_token(cli_token, env_token=None):
    """Resolve token from CLI, environment, token file or generate a new one."""
    if cli_token:
        return cli_token, "cli"
    if env_token is None:
        env_token = os.environ.get("LUMALEUM_TOKEN", "")
    if env_token:
        return env_token, "env"
    if TOKEN_PATH.exists():
        token = TOKEN_PATH.read_text(encoding="utf-8").strip()
        if token:
            return token, "file"
    token = secrets.token_hex(32)
    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(token, encoding="utf-8")
    try:
        TOKEN_PATH.chmod(0o600)
    except OSError:
        pass
    return token, "generated"


def build_arg_parser():
    parser = argparse.ArgumentParser(description="Lumaleum cloud browser backend")
    parser.add_argument("--host", default=os.environ.get("LUMALEUM_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("LUMALEUM_PORT", "8081")))
    parser.add_argument("--token", default=os.environ.get("LUMALEUM_TOKEN", ""))
    parser.add_argument("--headful", action="store_true", help="Run WebKit with a visible window")
    return parser


def main():
    args = build_arg_parser().parse_args()
    token, source = resolve_token(args.token)
    if source in ("file", "generated"):
        print("Token file: {0}".format(TOKEN_PATH))
        print("Token: {0}".format(token))
    elif source == "env":
        print("Using token from LUMALEUM_TOKEN")
    if args.headful:
        get_engine(headless=False)
    else:
        get_engine()
    server = BackendServer((args.host, args.port), token)
    print("Listening on http://{0}:{1}".format(args.host, args.port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        get_engine().close_all()


if __name__ == "__main__":
    main()
