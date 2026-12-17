"""Entrypoint for running the FocusBoard task management server."""

from focusboard.config import load_settings
from focusboard.server import run_server


if __name__ == "__main__":
    run_server(load_settings())
