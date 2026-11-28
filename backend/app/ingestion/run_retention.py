"""Report or apply the data-retention policy (see services/retention.py).

    python -m backend.app.ingestion.run_retention          # DRY RUN: shows what would be deleted
    python -m backend.app.ingestion.run_retention --apply  # deletes

The API server also runs this nightly at 03:30 IST.
"""

import argparse

from dotenv import load_dotenv

load_dotenv()

from backend.app.database import engine  # noqa: E402  (needs env first)
from backend.app.services.retention import RetentionPolicy, run_retention, storage_report  # noqa: E402


def _mb(value) -> str:
    return f"{(value or 0) / 1_048_576:.1f} MB"


def _print_storage(title: str) -> None:
    with engine.connect() as connection:
        report = storage_report(connection)
    print(f"\n{title}: database {_mb(report['database_bytes'])}")
    for name, info in report["tables"].items():
        print(f"  {name:24} {info['rows']:>8} rows  {_mb(info['bytes']):>9}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="delete rows (default is a dry run)")
    args = parser.parse_args(argv)

    policy = RetentionPolicy.from_env()
    _print_storage("Before")

    report = run_retention(apply=args.apply, policy=policy)
    print("\nRetention" + ("" if args.apply else " (DRY RUN - nothing deleted)"))
    for step in report["steps"]:
        done = f"  deleted {step['deleted']}" if "deleted" in step else ""
        print(f"  {step['matched']:>7} matched  {step['step']}{done}")

    if args.apply:
        _print_storage("After")
        print("\nNote: PostgreSQL reuses freed space; the file size shrinks only after autovacuum/VACUUM.")
    else:
        print("\nRe-run with --apply to delete.")


if __name__ == "__main__":
    main()
