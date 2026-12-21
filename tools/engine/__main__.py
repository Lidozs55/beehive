"""Allow running the Beehive World Engine CLI via `python3 -m engine ...`."""

from tools.engine.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
