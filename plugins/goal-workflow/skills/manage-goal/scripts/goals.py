"""Installed skill entry point. Run with python3 -I -B from the target project."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prophet_workflow.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
