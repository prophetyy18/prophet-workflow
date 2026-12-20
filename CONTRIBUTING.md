# Contributing

Use a Python 3.10+ virtual environment with Git and Bash available. Install development tools with `python3 -m pip install -e '.[dev]'`, then run `make check`.

Keep the runtime dependency-free. Cover both the intended behavior and a failure path. Ship scripts and references through the explicit allowlist in kit.py. Verify installation and restoration in an isolated CODEX_HOME. Keep project data out of fixtures.
