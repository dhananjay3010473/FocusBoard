"""HTTP server, API routing, and static asset serving for FocusBoard."""

from __future__ import annotations

import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from focusboard import services
from focusboard.config import MAX_REQUEST_BODY_BYTES, Settings
from focusboard.db import init_db
from focusboard.security import verify_token
from focusboard.services import ServiceError


class FocusBoardHandler(BaseHTTPRequestHandler):
    """Handle REST API requests and serve static frontend files."""

    server: "FocusBoardServer"

    def log_message(self, format: str, *args: Any) -> None:
        """Emit concise server request logs unless quiet mode is enabled."""
        if not self.server.quiet:
            super().log_message(format, *args)

    def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length", "0")
        try:
            content_length = int(raw_length)
        except ValueError as exc:
            raise ServiceError("Invalid Content-Length header.", 400) from exc

        if content_length < 0 or content_length > MAX_REQUEST_BODY_BYTES:
            raise ServiceError("Request body size is invalid or too large.", 413)
        if content_length == 0:
            return {}

        raw_body = self.rfile.read(content_length)
        try:
            decoded = json.loads(raw_body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ServiceError("Request body must be valid JSON.", 400) from exc

        if not isinstance(decoded, dict):
            raise ServiceError("JSON payload must be an object.", 400)
        return decoded

    def _require_auth_user_id(self) -> int:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            raise ServiceError("Authentication required.", 401)
        token = header.removeprefix("Bearer ").strip()
        payload = verify_token(token, self.server.settings.secret_key)
        if payload is None or not isinstance(payload.get("sub"), int):
            raise ServiceError("Invalid or expired token.", 401)
        return payload["sub"]

    def _parse_task_id(self, path: str) -> int | None:
        prefix = "/api/tasks/"
        if not path.startswith(prefix):
            return None
        raw_id = path[len(prefix) :].strip("/")
        if not raw_id.isdigit():
            raise ServiceError("Task ID must be a positive integer.", 400)
        return int(raw_id)

    def _serve_static(self, raw_path: str) -> None:
        static_root = self.server.settings.static_dir.resolve()
        rel_path = "index.html" if raw_path in ("", "/") else raw_path.lstrip("/")
        candidate = (static_root / rel_path).resolve()

        # Prevent path traversal outside the static directory.
        if static_root not in candidate.parents and candidate != static_root:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Access denied."})
            return

        if not candidate.is_file():
            candidate = static_root / "index.html"
        if not candidate.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Resource not found."})
            return

        mime_type, _ = mimetypes.guess_type(str(candidate))
        content_type = mime_type or "application/octet-stream"
        data = candidate.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8" if content_type.startswith("text/") or content_type == "application/javascript" else content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _dispatch_api(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        settings = self.server.settings

        try:
            if method == "GET" and path == "/api/health":
                self._send_json(HTTPStatus.OK, {"status": "ok", "service": "FocusBoard"})
                return

            if method == "POST" and path == "/api/auth/register":
                body = self._read_json_body()
                result = services.register_user(
                    settings.db_path,
                    settings.secret_key,
                    body.get("name"),
                    body.get("email"),
                    body.get("password"),
                )
                self._send_json(HTTPStatus.CREATED, result)
                return

            if method == "POST" and path == "/api/auth/login":
                body = self._read_json_body()
                result = services.login_user(
                    settings.db_path,
                    settings.secret_key,
                    body.get("email"),
                    body.get("password"),
                )
                self._send_json(HTTPStatus.OK, result)
                return

            if method == "GET" and path == "/api/auth/me":
                user_id = self._require_auth_user_id()
                user = services.get_user_by_id(settings.db_path, user_id)
                self._send_json(HTTPStatus.OK, {"user": user})
                return

            if method == "GET" and path == "/api/tasks/stats":
                user_id = self._require_auth_user_id()
                stats = services.get_task_stats(settings.db_path, user_id)
                self._send_json(HTTPStatus.OK, {"stats": stats})
                return

            if path == "/api/tasks":
                user_id = self._require_auth_user_id()
                if method == "GET":
                    query = parse_qs(parsed.query)
                    tasks = services.list_tasks(
                        settings.db_path,
                        user_id,
                        status=query.get("status", [None])[0],
                        priority=query.get("priority", [None])[0],
                        search=query.get("search", [None])[0],
                    )
                    self._send_json(HTTPStatus.OK, {"tasks": tasks})
                    return
                if method == "POST":
                    body = self._read_json_body()
                    task = services.create_task(settings.db_path, user_id, body)
                    self._send_json(HTTPStatus.CREATED, {"task": task})
                    return

            if path.startswith("/api/tasks/"):
                user_id = self._require_auth_user_id()
                task_id = self._parse_task_id(path)
                if task_id is not None:
                    if method in ("PUT", "PATCH"):
                        body = self._read_json_body()
                        task = services.update_task(settings.db_path, user_id, task_id, body)
                        self._send_json(HTTPStatus.OK, {"task": task})
                        return
                    if method == "DELETE":
                        services.delete_task(settings.db_path, user_id, task_id)
                        self._send_json(HTTPStatus.OK, {"deleted": True, "id": task_id})
                        return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found."})
        except ServiceError as err:
            self._send_json(err.status_code, {"error": err.message})
        except Exception:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Internal server error."})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self._dispatch_api("GET")
        else:
            self._serve_static(parsed.path)

    def do_POST(self) -> None:
        self._dispatch_api("POST")

    def do_PUT(self) -> None:
        self._dispatch_api("PUT")

    def do_PATCH(self) -> None:
        self._dispatch_api("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch_api("DELETE")


class FocusBoardServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying application settings."""

    def __init__(self, settings: Settings, quiet: bool = False) -> None:
        self.settings = settings
        self.quiet = quiet
        init_db(settings.db_path)
        super().__init__((settings.host, settings.port), FocusBoardHandler)


def run_server(settings: Settings) -> None:
    """Start the FocusBoard server and listen until interrupted."""
    server = FocusBoardServer(settings)
    host, port = server.server_address
    print(f"FocusBoard running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down FocusBoard...")
    finally:
        server.server_close()
