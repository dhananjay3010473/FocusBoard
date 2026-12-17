"""Business logic for authentication and task management."""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from focusboard.config import VALID_PRIORITIES, VALID_STATUSES
from focusboard.db import get_connection
from focusboard.security import create_token, hash_password, verify_password

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ServiceError(Exception):
    """Domain-level error mapped directly to an HTTP response code."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row_to_user(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "created_at": row["created_at"],
    }


def _row_to_task(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "title": row["title"],
        "description": row["description"],
        "status": row["status"],
        "priority": row["priority"],
        "due_date": row["due_date"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _validate_due_date(raw_due_date: Any) -> str | None:
    if raw_due_date is None or raw_due_date == "":
        return None
    if not isinstance(raw_due_date, str):
        raise ServiceError("due_date must be an ISO date string (YYYY-MM-DD).", 400)
    cleaned = raw_due_date.strip()
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ServiceError("due_date must follow YYYY-MM-DD format.", 400) from exc
    return cleaned


def _validate_choice(value: Any, allowed: tuple[str, ...], field: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        options = ", ".join(allowed)
        raise ServiceError(f"{field} must be one of: {options}.", 400)
    return value


def register_user(
    db_path: Path,
    secret_key: str,
    name: Any,
    email: Any,
    password: Any,
) -> dict[str, Any]:
    """Create a new user account and return user profile plus auth token."""
    if not isinstance(name, str) or len(name.strip()) < 2 or len(name.strip()) > 60:
        raise ServiceError("Name must be between 2 and 60 characters.", 400)
    if not isinstance(email, str) or not EMAIL_RE.match(email.strip().lower()):
        raise ServiceError("Please provide a valid email address.", 400)
    if not isinstance(password, str) or len(password) < 6 or len(password) > 128:
        raise ServiceError("Password must be between 6 and 128 characters.", 400)

    normalized_name = name.strip()
    normalized_email = email.strip().lower()
    now = _utc_now_iso()
    pw_hash = hash_password(password)

    with get_connection(db_path) as conn:
        try:
            cursor = conn.execute(
                """
                INSERT INTO users (name, email, password_hash, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_name, normalized_email, pw_hash, now),
            )
        except sqlite3.IntegrityError as exc:
            raise ServiceError("An account with this email already exists.", 409) from exc

        row = conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()

    user = _row_to_user(row)
    token = create_token(user["id"], user["email"], secret_key)
    return {"user": user, "token": token}


def login_user(
    db_path: Path,
    secret_key: str,
    email: Any,
    password: Any,
) -> dict[str, Any]:
    """Authenticate an existing user and return profile plus auth token."""
    if not isinstance(email, str) or not isinstance(password, str):
        raise ServiceError("Email and password are required.", 400)

    normalized_email = email.strip().lower()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, name, email, password_hash, created_at FROM users WHERE email = ?",
            (normalized_email,),
        ).fetchone()

    if row is None or not verify_password(password, row["password_hash"]):
        raise ServiceError("Invalid email or password.", 401)

    user = _row_to_user(row)
    token = create_token(user["id"], user["email"], secret_key)
    return {"user": user, "token": token}


def get_user_by_id(db_path: Path, user_id: int) -> dict[str, Any]:
    """Fetch a user's public profile by primary key."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    if row is None:
        raise ServiceError("User not found.", 404)
    return _row_to_user(row)


def list_tasks(
    db_path: Path,
    user_id: int,
    status: str | None = None,
    priority: str | None = None,
    search: str | None = None,
) -> list[dict[str, Any]]:
    """Return user tasks optionally filtered by status, priority, and text query."""
    clauses = ["user_id = ?"]
    params: list[Any] = [user_id]

    if status:
        clauses.append("status = ?")
        params.append(_validate_choice(status, VALID_STATUSES, "status"))
    if priority:
        clauses.append("priority = ?")
        params.append(_validate_choice(priority, VALID_PRIORITIES, "priority"))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        clauses.append("(title LIKE ? OR description LIKE ?)")
        params.extend([pattern, pattern])

    where_sql = " AND ".join(clauses)
    query = f"""
        SELECT id, user_id, title, description, status, priority, due_date, created_at, updated_at
        FROM tasks
        WHERE {where_sql}
        ORDER BY
            CASE status WHEN 'in_progress' THEN 0 WHEN 'todo' THEN 1 ELSE 2 END,
            CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
            COALESCE(due_date, '9999-12-31') ASC,
            id DESC
    """
    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [_row_to_task(row) for row in rows]


def create_task(db_path: Path, user_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate input and create a new task for the authenticated user."""
    raw_title = payload.get("title")
    if not isinstance(raw_title, str) or not raw_title.strip() or len(raw_title.strip()) > 120:
        raise ServiceError("Task title must be between 1 and 120 characters.", 400)

    raw_desc = payload.get("description", "")
    if raw_desc is None:
        raw_desc = ""
    if not isinstance(raw_desc, str) or len(raw_desc) > 2000:
        raise ServiceError("Description must be 2000 characters or fewer.", 400)

    status = _validate_choice(payload.get("status", "todo"), VALID_STATUSES, "status")
    priority = _validate_choice(payload.get("priority", "medium"), VALID_PRIORITIES, "priority")
    due_date = _validate_due_date(payload.get("due_date"))
    now = _utc_now_iso()

    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO tasks (user_id, title, description, status, priority, due_date, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, raw_title.strip(), raw_desc.strip(), status, priority, due_date, now, now),
        )
        row = conn.execute(
            """
            SELECT id, user_id, title, description, status, priority, due_date, created_at, updated_at
            FROM tasks
            WHERE id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()

    return _row_to_task(row)


def update_task(
    db_path: Path,
    user_id: int,
    task_id: int,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Partially update an existing task owned by the user."""
    with get_connection(db_path) as conn:
        existing = conn.execute(
            """
            SELECT id, user_id, title, description, status, priority, due_date, created_at, updated_at
            FROM tasks
            WHERE id = ? AND user_id = ?
            """,
            (task_id, user_id),
        ).fetchone()
        if existing is None:
            raise ServiceError("Task not found.", 404)

        title = existing["title"]
        if "title" in payload:
            raw_title = payload["title"]
            if not isinstance(raw_title, str) or not raw_title.strip() or len(raw_title.strip()) > 120:
                raise ServiceError("Task title must be between 1 and 120 characters.", 400)
            title = raw_title.strip()

        description = existing["description"]
        if "description" in payload:
            raw_desc = "" if payload["description"] is None else payload["description"]
            if not isinstance(raw_desc, str) or len(raw_desc) > 2000:
                raise ServiceError("Description must be 2000 characters or fewer.", 400)
            description = raw_desc.strip()

        status = (
            _validate_choice(payload["status"], VALID_STATUSES, "status")
            if "status" in payload
            else existing["status"]
        )
        priority = (
            _validate_choice(payload["priority"], VALID_PRIORITIES, "priority")
            if "priority" in payload
            else existing["priority"]
        )
        due_date = (
            _validate_due_date(payload["due_date"])
            if "due_date" in payload
            else existing["due_date"]
        )
        updated_at = _utc_now_iso()

        conn.execute(
            """
            UPDATE tasks
            SET title = ?, description = ?, status = ?, priority = ?, due_date = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (title, description, status, priority, due_date, updated_at, task_id, user_id),
        )
        updated = conn.execute(
            """
            SELECT id, user_id, title, description, status, priority, due_date, created_at, updated_at
            FROM tasks
            WHERE id = ?
            """,
            (task_id,),
        ).fetchone()

    return _row_to_task(updated)


def delete_task(db_path: Path, user_id: int, task_id: int) -> None:
    """Delete a task owned by the authenticated user."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM tasks WHERE id = ? AND user_id = ?",
            (task_id, user_id),
        )
    if cursor.rowcount == 0:
        raise ServiceError("Task not found.", 404)


def get_task_stats(db_path: Path, user_id: int) -> dict[str, Any]:
    """Compute summary counts by status, priority, and overdue tasks."""
    today_iso = date.today().isoformat()
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT status, priority, due_date FROM tasks WHERE user_id = ?",
            (user_id,),
        ).fetchall()

    by_status = {status: 0 for status in VALID_STATUSES}
    by_priority = {priority: 0 for priority in VALID_PRIORITIES}
    overdue = 0

    for row in rows:
        by_status[row["status"]] += 1
        by_priority[row["priority"]] += 1
        if row["due_date"] and row["status"] != "done" and row["due_date"] < today_iso:
            overdue += 1

    return {
        "total": len(rows),
        "by_status": by_status,
        "by_priority": by_priority,
        "overdue": overdue,
    }
