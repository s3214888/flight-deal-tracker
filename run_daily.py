from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime

from collector import collect_and_store
from config import LOGS_DIR
from exporter import export_dashboard_json, sync_to_github


def _setup_logger() -> logging.Logger:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_file = LOGS_DIR / f"daily_{datetime.now().strftime('%Y-%m-%d')}.log"
    logger = logging.getLogger("flight_deal_daily")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        logger.addHandler(fh)
        logger.addHandler(sh)
    return logger


def main() -> None:
    ap = argparse.ArgumentParser(description="Daily LINE flight deal crawl -> export -> GitHub push")
    ap.add_argument("--mode", choices=["latest", "backfill"], default="latest")
    ap.add_argument("--max-rounds", type=int, default=18)
    ap.add_argument("--target-days", type=int, default=35)
    ap.add_argument("--no-push", action="store_true", help="Do not git push to GitHub")
    args = ap.parse_args()

    logger = _setup_logger()
    logger.info("=== Start daily pipeline (mode=%s) ===", args.mode)

    crawl_res = collect_and_store(
        mode=args.mode,
        max_rounds=args.max_rounds,
        target_days=args.target_days,
    )
    logger.info("Crawl result: %s", json.dumps(crawl_res, ensure_ascii=False))

    export_res = export_dashboard_json()
    logger.info("Export result: %s", json.dumps(export_res, ensure_ascii=False))

    push_res = {"status": "skipped", "reason": "--no-push"}
    if not args.no_push:
        push_res = sync_to_github()
        logger.info("GitHub sync result: %s", json.dumps(push_res, ensure_ascii=False))

    summary = {
        "crawl": crawl_res,
        "export": export_res,
        "github_sync": push_res,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
