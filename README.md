# FocusBoard — Full-Stack Task & Workflow Manager

FocusBoard is a lightweight, zero-dependency full-stack task management web application built with **Python (HTTP server + SQLite)** and a responsive **HTML/CSS/JavaScript** single-page frontend.

## Features

- **User Authentication**: Account registration, login, salted PBKDF2-SHA256 password hashing, and HMAC-SHA256 signed bearer tokens.
- **Kanban Board & List Views**: Switch seamlessly between a three-column Kanban board (`To Do`, `In Progress`, `Done`) and a compact list layout.
- **Full Task CRUD**: Create, edit, update status inline, prioritize (`low`, `medium`, `high`), set due dates, and delete tasks.
- **Live Filtering & Search**: Filter tasks by status, priority, and keyword search across titles and descriptions.
- **Summary Dashboard**: Real-time totals for each workflow stage and overdue task count.
- **Light & Dark Themes**: Persisted theme preference with responsive layout for desktop and mobile.
- **Persistent SQLite Storage**: Automatic schema initialization with per-user task isolation.

## Project Structure

```text
FocusBoard/
├── app.py                   # Application entrypoint
├── focusboard/
│   ├── __init__.py
│   ├── config.py            # Runtime settings and validation constants
│   ├── db.py                # SQLite schema initialization and connection manager
│   ├── security.py          # PBKDF2 password hashing and HMAC token helpers
│   ├── server.py            # Threaded HTTP server, API router, static file server
│   └── services.py          # Auth and task business logic
├── static/
│   ├── index.html           # Single-page frontend shell
│   ├── styles.css           # Responsive light/dark theme stylesheet
│   └── app.js               # Frontend state, API client, and UI rendering
├── tests/
│   └── test_focusboard.py   # Unit and HTTP handler integration tests
├── LICENSE
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.11+ (no external packages required)

### Run Locally

1. Clone the repository and enter the project folder:
   ```bash
   git clone https://github.com/dhananjay3010473/FocusBoard.git
   cd FocusBoard
   ```

2. Start the server:
   ```bash
   python app.py
   ```

3. Open your browser to:
   ```text
   http://127.0.0.1:8000
   ```

### Optional Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `FOCUSBOARD_HOST` | `127.0.0.1` | Host interface to bind |
| `FOCUSBOARD_PORT` | `8000` | HTTP port to listen on |
| `FOCUSBOARD_DB_PATH` | `data/focusboard.db` | Path to the SQLite database file |
| `FOCUSBOARD_SECRET` | Random on startup | HMAC signing key for bearer tokens (set a fixed value in production) |

## API Endpoints

### Health & Auth
- `GET /api/health` — Service health check
- `POST /api/auth/register` — Create a user account (`name`, `email`, `password`)
- `POST /api/auth/login` — Authenticate and receive a bearer token (`email`, `password`)
- `GET /api/auth/me` — Get the authenticated user's profile

### Tasks (Bearer Token Required)
- `GET /api/tasks` — List tasks (supports `?status=`, `?priority=`, `?search=`)
- `POST /api/tasks` — Create a task (`title`, `description`, `status`, `priority`, `due_date`)
- `PATCH /api/tasks/:id` — Update task fields
- `DELETE /api/tasks/:id` — Delete a task
- `GET /api/tasks/stats` — Get task counts by status, priority, and overdue total

## Running Tests

```bash
python -m unittest discover -s tests -v
```
