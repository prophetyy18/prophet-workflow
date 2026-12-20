"""Prophet Workflow. Check results, isolate experiments or resume local work."""

import argparse
import sqlite3
import subprocess
import sys

from . import records, verify


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="prophet", description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    verify.add_commands(sub)
    records.add_commands(sub)
    args = parser.parse_args(argv)
    try:
        if hasattr(args, "fn"):
            return int(args.fn(args))
        print(records.dump(records.run_action(args)))
        return 0
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OSError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        print(records.dump({"error": str(exc)}), file=sys.stderr)
        return 1
