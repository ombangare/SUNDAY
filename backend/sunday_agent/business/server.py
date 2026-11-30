"""Small local web server (127.0.0.1 only) for the practice portal and the owner console."""
from __future__ import annotations

import json
import logging
import mimetypes
import threading
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("sunday.web")

Handler = Callable[[str, str, dict, dict, dict], tuple[int, dict, Any]]


class WebServer:
    def __init__(self, host: str = "127.0.0.1", port: int = 8770):
        self.host, self.port = host, port
        self.routes: list[tuple[str, Handler]] = []  # (path prefix, handler)
        self.httpd: ThreadingHTTPServer | None = None

    def mount(self, prefix: str, handler: Handler) -> None:
        self.routes.append((prefix, handler))
        self.routes.sort(key=lambda r: -len(r[0]))

    @property
    def base(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        server = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt: str, *args: Any) -> None:  # quiet
                log.debug("%s " + fmt, self.address_string(), *args)

            def _go(self, method: str) -> None:
                url = urllib.parse.urlsplit(self.path)
                query = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query).items()}
                form: dict = {}
                n = int(self.headers.get("Content-Length") or 0)
                if n:
                    raw = self.rfile.read(min(n, 5_000_000))
                    ctype = self.headers.get("Content-Type", "")
                    if "json" in ctype:
                        try:
                            form = json.loads(raw or b"{}")
                        except ValueError:
                            form = {}
                    else:
                        form = {k: v[-1] for k, v in urllib.parse.parse_qs(raw.decode("utf-8", "replace")).items()}
                cookies = {k: m.value for k, m in SimpleCookie(self.headers.get("Cookie", "")).items()}
                cookies["__auth"] = self.headers.get("X-Sunday-Token", "")
                for prefix, fn in server.routes:
                    if url.path == prefix or url.path.startswith(prefix.rstrip("/") + "/") or (prefix.endswith("/") and url.path == prefix[:-1]):
                        try:
                            status, headers, body = fn(method, url.path, query, form, cookies)
                        except Exception as e:  # noqa: BLE001
                            log.exception("web handler failed")
                            status, headers, body = 500, {"Content-Type": "text/plain"}, f"error: {e}"
                        break
                else:
                    status, headers, body = 404, {"Content-Type": "text/plain"}, "not found"
                if isinstance(body, Path):
                    data = body.read_bytes()
                    headers.setdefault("Content-Type", mimetypes.guess_type(body.name)[0] or "application/octet-stream")
                elif isinstance(body, (dict, list)):
                    data = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
                    headers.setdefault("Content-Type", "application/json; charset=utf-8")
                elif isinstance(body, bytes):
                    data = body
                else:
                    data = str(body).encode("utf-8")
                    if headers.get("Content-Type", "").startswith("text/html") and "charset" not in headers["Content-Type"]:
                        headers["Content-Type"] = "text/html; charset=utf-8"
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                self._go("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._go("POST")

        self.httpd = ThreadingHTTPServer((self.host, self.port), H)
        self.port = self.httpd.server_address[1]
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, name="web", daemon=True).start()
        log.info("business web server on %s", self.base)

    def stop(self) -> None:
        if self.httpd:
            self.httpd.shutdown()
