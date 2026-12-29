#!/usr/bin/env python3
"""Entrypoint for the Unified Texas Hold'em Vision & Probability Web Dashboard."""

from __future__ import annotations

import argparse

from app.server import run_server


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the Texas Hold'em Vision & Probability Web App.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    args = parser.parse_args()
    run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
