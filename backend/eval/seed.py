"""Create a runnable synthetic sample using the local mock providers."""

import argparse
from pathlib import Path

from fastapi.testclient import TestClient
from run import CASES, call, capture, settings_for

from app.main import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("work/demo.sqlite3"))
    args = parser.parse_args()
    case = next(case for case in CASES if case["id"] == "golden")
    with TestClient(create_app(settings_for(args.database.resolve()))) as client:
        root = capture(client, case["request"])
        call(client, "POST", f"{root}/analyse")
        call(client, "POST", f"{root}/questions/generate")
        call(client, "POST", f"{root}/brief/refine")
    print(f"Seeded {root} in {args.database}")


if __name__ == "__main__":
    main()
