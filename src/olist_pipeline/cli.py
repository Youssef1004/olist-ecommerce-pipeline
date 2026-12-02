"""Command-line interface: `olist-pipeline <command>` or `python -m olist_pipeline <command>`.

Exit codes: 0 = success, 1 = pipeline/data failure, 2 = usage error (argparse).
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from olist_pipeline.config import PROJECT_ROOT, Settings, load_settings
from olist_pipeline.db import create_db_engine, drop_schema
from olist_pipeline.etl_log import recent_runs
from olist_pipeline.export import export_tables
from olist_pipeline.extract import SourceDataError
from olist_pipeline.logging_setup import setup_logging
from olist_pipeline.pipeline import PipelineError, prepare_database, run_pipeline
from olist_pipeline.sample_data import generate_sample_data

logger = logging.getLogger("olist_pipeline")


def _cmd_init_db(args: argparse.Namespace, settings: Settings) -> int:
    engine = create_db_engine(settings.database_url)
    if args.reset:
        drop_schema(engine)
    prepare_database(engine, settings)
    return 0


def _cmd_run(args: argparse.Namespace, settings: Settings) -> int:
    if args.raw_dir:
        settings = replace(settings, raw_data_dir=Path(args.raw_dir).resolve())
    engine = create_db_engine(settings.database_url)
    max_batches = None if args.all else args.batches
    summaries = run_pipeline(engine, settings, max_batches=max_batches, batch_key=args.batch)
    for s in summaries:
        print(f"run {s.run_id:>4} | {s.batch_key:<10} | {s.status:<7} | "
              f"extracted={s.rows_extracted} rejected={s.rows_rejected} "
              f"fact_rows={s.rows_loaded}")
    return 0


def _cmd_status(args: argparse.Namespace, settings: Settings) -> int:
    engine = create_db_engine(settings.database_url)
    runs = recent_runs(engine, limit=args.limit)
    if not runs:
        print("No runs recorded yet.")
        return 0
    print(f"{'run':>4}  {'batch':<10} {'status':<8} {'started_at':<19}  "
          f"{'extracted':>9} {'rejected':>8} {'loaded':>7}  error")
    for r in runs:
        started = str(r["started_at"])[:19]
        error = (r["error_message"] or "")[:60]
        print(f"{r['run_id']:>4}  {r['batch_key']:<10} {r['status']:<8} {started:<19}  "
              f"{r['rows_extracted']:>9} {r['rows_rejected']:>8} {r['rows_loaded']:>7}  {error}")
    return 0


def _cmd_generate_sample(args: argparse.Namespace, settings: Settings) -> int:
    output = Path(args.output) if args.output else settings.raw_data_dir
    counts = generate_sample_data(
        output.resolve(),
        n_orders=args.orders,
        start=datetime.fromisoformat(args.start),
        months=args.months,
        seed=args.seed,
    )
    print(f"Sample data written to {output}: {counts}")
    return 0


def _cmd_export(args: argparse.Namespace, settings: Settings) -> int:
    engine = create_db_engine(settings.database_url)
    counts = export_tables(engine, Path(args.output).resolve())
    print(f"Exported to {args.output}: {counts}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="olist-pipeline",
        description="Olist e-commerce ETL: CSV -> staging -> star schema.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init-db", help="create tables and the date dimension")
    p.add_argument("--reset", action="store_true", help="drop all pipeline tables first")
    p.set_defaults(func=_cmd_init_db)

    p = sub.add_parser("run", help="process the next pending batch (default)")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true", help="process every pending batch")
    group.add_argument("--batches", type=int, default=1, metavar="N",
                       help="process the next N pending batches (default: 1)")
    group.add_argument("--batch", metavar="KEY",
                       help="re-process one batch, e.g. 2017-03 (idempotent)")
    p.add_argument("--raw-dir", help="override RAW_DATA_DIR")
    p.set_defaults(func=_cmd_run)

    p = sub.add_parser("status", help="show recent runs from etl_log")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=_cmd_status)

    p = sub.add_parser("generate-sample", help="write synthetic Olist-format CSV files")
    p.add_argument("--output", help="target folder (default: RAW_DATA_DIR)")
    p.add_argument("--orders", type=int, default=600)
    p.add_argument("--start", default="2017-01-01", help="first purchase date (ISO)")
    p.add_argument("--months", type=int, default=4)
    p.add_argument("--seed", type=int, default=42)
    p.set_defaults(func=_cmd_generate_sample)

    p = sub.add_parser("export", help="export star schema tables to CSV")
    p.add_argument("--output", default=str(PROJECT_ROOT / "data" / "marts"))
    p.set_defaults(func=_cmd_export)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = load_settings()
    setup_logging(settings.log_level, settings.log_dir)
    try:
        return int(args.func(args, settings))
    except (PipelineError, SourceDataError) as exc:
        logger.error("%s", exc)
        return 1
    except Exception:
        logger.exception("Unexpected error")
        return 1


if __name__ == "__main__":
    sys.exit(main())
