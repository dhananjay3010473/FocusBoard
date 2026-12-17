"""Unit and HTTP handler integration tests for FocusBoard."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from focusboard.config import STATIC_DIR, Settings
from focusboard.db import init_db
from focusboard.security import create_token, hash_password, verify_password, verify_token
from focusboard.server import FocusBoardHandler


class _DummySocket:
    """Minimal socket stub for exercising BaseHTTPRequestHandler without OS ports."""

    def __init__(self, raw_request: bytes) -> None:
        self._rfile = io.BytesIO(raw_request)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *args, **kwargs):
        return self._rfile if "r" in mode else self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def close(self) -> None:
        pass


class SecurityTests(unittest.TestCase):
    """Verify password hashing and token signing/validation."""

    def test_password_hash_and_verify(self) -> None:
        stored = hash_password("correct-horse-battery")
        self.assertNotIn("correct-horse-battery", stored)
        self.assertTrue(verify_password("correct-horse-battery", stored))
        self.assertFalse(verify_password("wrong-password", stored))
        self.assertFalse(verify_password("anything", "malformed"))

    def test_token_creation_expiry_and_tamper_detection(self) -> None:
        secret = "test-secret-key"
        token = create_token(42, "user@example.com", secret, ttl=60)
        payload = verify_token(token, secret)
        self.assertIsNotNone(payload)
        assert payload is not None
        self.assertEqual(payload["sub"], 42)
        self.assertEqual(payload["email"], "user@example.com")

        tampered = token[:-1] + ("a" if token[-1] != "a" else "b")
        self.assertIsNone(verify_token(tampered, secret))

        expired = create_token(42, "user@example.com", secret, ttl=-5)
        self.assertIsNone(verify_token(expired, secret))


class ApiIntegrationTests(unittest.TestCase):
    """Exercise FocusBoard's HTTP handler and SQLite persistence end-to-end."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmpdir.name) / "test.db"
        init_db(db_path)
        self.settings = Settings(
            host="127.0.0.1",
            port=0,
            db_path=db_path,
            secret_key="integration-test-secret",
            static_dir=STATIC_DIR,
        )
        self.dummy_server = SimpleNamespace(settings=self.settings, quiet=True)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        token: str | None = None,
    ) -> tuple[int, bytes]:
        payload = json.dumps(body).encode("utf-8") if body is not None else b""
        lines = [
            f"{method} {path} HTTP/1.1",
            "Host: 127.0.0.1",
            f"Content-Length: {len(payload)}",
        ]
        if body is not None:
            lines.append("Content-Type: application/json")
        if token:
            lines.append(f"Authorization: Bearer {token}")
        raw_req = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + payload

        sock = _DummySocket(raw_req)
        FocusBoardHandler(sock, ("127.0.0.1", 12345), self.dummy_server)
        raw_resp = sock._wfile.getvalue()
        head, resp_body = raw_resp.split(b"\r\n\r\n", 1)
        status_line = head.split(b"\r\n", 1)[0].decode("ascii")
        status_code = int(status_line.split(" ")[1])
        return status_code, resp_body

    def _json_request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        token: str | None = None,
    ) -> tuple[int, dict]:
        status, raw = self._request(method, path, body=body, token=token)
        return status, json.loads(raw.decode("utf-8"))

    def test_health_static_and_path_traversal_guard(self) -> None:
        status, payload = self._json_request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")

        status, html = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"FocusBoard", html)

        status, _ = self._request("GET", "/../app.py")
        self.assertEqual(status, 403)

    def test_auth_task_crud_filtering_stats_and_user_isolation(self) -> None:
        status, _ = self._json_request("GET", "/api/tasks")
        self.assertEqual(status, 401)

        status, reg = self._json_request(
            "POST",
            "/api/auth/register",
            {"name": "Alex", "email": "alex@example.com", "password": "password123"},
        )
        self.assertEqual(status, 201)
        token_a = reg["token"]

        status, _ = self._json_request(
            "POST",
            "/api/auth/register",
            {"name": "Alex Two", "email": "alex@example.com", "password": "password123"},
        )
        self.assertEqual(status, 409)

        status, login = self._json_request(
            "POST",
            "/api/auth/login",
            {"email": "alex@example.com", "password": "password123"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(login["user"]["email"], "alex@example.com")

        status, me = self._json_request("GET", "/api/auth/me", token=token_a)
        self.assertEqual(status, 200)
        self.assertEqual(me["user"]["name"], "Alex")

        status, t1 = self._json_request(
            "POST",
            "/api/tasks",
            {
                "title": "Build API",
                "description": "Implement endpoints",
                "status": "in_progress",
                "priority": "high",
                "due_date": "2020-01-01",
            },
            token=token_a,
        )
        self.assertEqual(status, 201)
        task1_id = t1["task"]["id"]

        status, _ = self._json_request(
            "POST",
            "/api/tasks",
            {
                "title": "Write docs",
                "status": "done",
                "priority": "low",
            },
            token=token_a,
        )
        self.assertEqual(status, 201)

        status, filtered = self._json_request(
            "GET", "/api/tasks?status=in_progress&search=API", token=token_a
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(filtered["tasks"]), 1)
        self.assertEqual(filtered["tasks"][0]["id"], task1_id)

        status, stats = self._json_request("GET", "/api/tasks/stats", token=token_a)
        self.assertEqual(status, 200)
        self.assertEqual(stats["stats"]["total"], 2)
        self.assertEqual(stats["stats"]["by_status"]["in_progress"], 1)
        self.assertEqual(stats["stats"]["by_status"]["done"], 1)
        self.assertEqual(stats["stats"]["overdue"], 1)

        status, reg_b = self._json_request(
            "POST",
            "/api/auth/register",
            {"name": "Sam", "email": "sam@example.com", "password": "password123"},
        )
        self.assertEqual(status, 201)
        token_b = reg_b["token"]

        status, b_tasks = self._json_request("GET", "/api/tasks", token=token_b)
        self.assertEqual(status, 200)
        self.assertEqual(b_tasks["tasks"], [])

        status, _ = self._json_request(
            "PATCH", f"/api/tasks/{task1_id}", {"status": "done"}, token=token_b
        )
        self.assertEqual(status, 404)

        status, _ = self._json_request("DELETE", f"/api/tasks/{task1_id}", token=token_b)
        self.assertEqual(status, 404)

        status, updated = self._json_request(
            "PATCH",
            f"/api/tasks/{task1_id}",
            {"status": "done", "priority": "medium"},
            token=token_a,
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["task"]["status"], "done")
        self.assertEqual(updated["task"]["priority"], "medium")

        status, deleted = self._json_request("DELETE", f"/api/tasks/{task1_id}", token=token_a)
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])


if __name__ == "__main__":
    unittest.main()
