from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from config import DATA_DIR, DB_PATH, GROUP_NAMES, UIA_SCRIPT_PATH
from db import get_conn, init_db, log_crawl, upsert_post_and_deals
from parser import parse_post, split_raw_messages


def run_uia_capture(
    mode: str = "latest",
    max_rounds: int = 18,
    target_days: int = 35,
    group_names: list[str] | None = None,
) -> dict[str, Any]:
    """Invoke uia_reader.ps1 to capture messages from open LINE ChatWindows."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    groups = group_names or GROUP_NAMES

    with tempfile.NamedTemporaryFile(suffix=".json", dir=str(DATA_DIR), delete=False) as tf:
        out_path = Path(tf.name)

    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(UIA_SCRIPT_PATH),
        "-Mode",
        mode,
        "-MaxRounds",
        str(max_rounds),
        "-TargetDays",
        str(target_days),
        "-OutFile",
        str(out_path),
        "-GroupNames",
        *groups,
    ]
    # Note: Passing array via PowerShell -File needs comma-separated or script invocation.
    # Use -Command with explicit PowerShell array literal for 100% reliable Unicode group names.
    ps_groups = "@(" + ",".join("'" + g.replace("'", "''") + "'" for g in groups) + ")"
    ps_cmd = (
        f"& '{str(UIA_SCRIPT_PATH)}' "
        f"-GroupNames {ps_groups} "
        f"-Mode '{mode}' "
        f"-MaxRounds {int(max_rounds)} "
        f"-TargetDays {int(target_days)} "
        f"-OutFile '{str(out_path)}'"
    )

    try:
        timeout_sec = 45 if mode == "latest" else max(180, max_rounds * 12)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"uia_reader.ps1 failed (rc={proc.returncode}): {proc.stderr or proc.stdout}")
        if not out_path.exists():
            raise RuntimeError("uia_reader.ps1 did not produce output file")
        return json.loads(out_path.read_text(encoding="utf-8-sig"))
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def collect_and_store(
    mode: str = "latest",
    max_rounds: int = 18,
    target_days: int = 35,
    db_path: Path | None = None,
    reparse_existing: bool = False,
) -> dict[str, Any]:
    """Capture from LINE, parse deal posts, upsert into SQLite, and log crawl result."""
    init_db(db_path)
    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    raw_scanned = 0
    new_posts = 0
    new_deals = 0
    groups_found = 0
    group_summaries: list[dict[str, Any]] = []
    status = "ok"

    try:
        capture = run_uia_capture(mode=mode, max_rounds=max_rounds, target_days=target_days)
        groups_data = capture.get("groups", [])
        if isinstance(groups_data, dict):
            groups_data = [groups_data]

        with get_conn(db_path) as conn:
            for g in groups_data:
                gname = g.get("group", "")
                found = bool(g.get("found"))
                err = g.get("error")
                msgs = g.get("messages") or []
                if isinstance(msgs, str):
                    msgs = [msgs]
                if found:
                    groups_found += 1
                else:
                    status = "partial"

                structured_msgs = split_raw_messages(gname, msgs)
                raw_scanned += len(structured_msgs)

                g_new_posts = 0
                g_new_deals = 0
                g_deal_posts = 0
                g_review = 0

                for m in structured_msgs:
                    ann, deals = parse_post(m)
                    if not ann["is_deal_post"]:
                        # Do not store ordinary member chatter in DB
                        continue
                    g_deal_posts += 1
                    if ann["parse_status"] == "needs_review":
                        g_review += 1
                    is_new, added_deals = upsert_post_and_deals(
                        conn, ann, deals, reparse_existing=reparse_existing
                    )
                    if is_new:
                        g_new_posts += 1
                    g_new_deals += added_deals

                new_posts += g_new_posts
                new_deals += g_new_deals
                group_summaries.append(
                    {
                        "group": gname,
                        "found": found,
                        "item_count": g.get("item_count", 0),
                        "earliest_date": g.get("earliest_date"),
                        "latest_date": g.get("latest_date"),
                        "rounds_scrolled": g.get("rounds_scrolled", 0),
                        "deal_posts_seen": g_deal_posts,
                        "new_posts": g_new_posts,
                        "new_deals": g_new_deals,
                        "needs_review": g_review,
                        "error": err,
                    }
                )

            if groups_found == 0:
                status = "error"

            finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            log_crawl(
                conn,
                started_at=started_at,
                finished_at=finished_at,
                mode=mode,
                status=status,
                groups_found=groups_found,
                raw_scanned=raw_scanned,
                new_posts=new_posts,
                new_deals=new_deals,
                detail={"groups": group_summaries},
            )
            conn.commit()
    except Exception as exc:
        finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        status = "error"
        with get_conn(db_path) as conn:
            log_crawl(
                conn,
                started_at=started_at,
                finished_at=finished_at,
                mode=mode,
                status="error",
                groups_found=groups_found,
                raw_scanned=raw_scanned,
                new_posts=new_posts,
                new_deals=new_deals,
                detail={"error": str(exc)},
            )
            conn.commit()
        return {
            "status": "error",
            "mode": mode,
            "started_at": started_at,
            "finished_at": finished_at,
            "error": str(exc),
        }

    return {
        "status": status,
        "mode": mode,
        "started_at": started_at,
        "finished_at": finished_at,
        "groups_found": groups_found,
        "raw_scanned": raw_scanned,
        "new_posts": new_posts,
        "new_deals": new_deals,
        "groups": group_summaries,
    }


def reparse_all_posts(db_path: Path | None = None) -> dict[str, Any]:
    """Re-run parser on all existing raw_posts in SQLite (useful after parser upgrades)."""
    init_db(db_path)
    total = 0
    parsed = 0
    review = 0
    total_deals = 0

    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT id, group_name, author, post_date, post_time, post_datetime, raw_text FROM raw_posts"
        ).fetchall()
        for r in rows:
            total += 1
            post = dict(r)
            ann, deals = parse_post(post)
            upsert_post_and_deals(conn, ann, deals, reparse_existing=True)
            if ann["parse_status"] == "parsed":
                parsed += 1
            elif ann["parse_status"] == "needs_review":
                review += 1
            total_deals += len(deals)
        conn.commit()

    return {
        "status": "ok",
        "total_posts": total,
        "parsed_posts": parsed,
        "needs_review": review,
        "total_deals": total_deals,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Collect LINE OpenChat flight deals into SQLite")
    ap.add_argument("--mode", choices=["latest", "backfill"], default="latest")
    ap.add_argument("--max-rounds", type=int, default=18)
    ap.add_argument("--target-days", type=int, default=35)
    ap.add_argument("--reparse", action="store_true", help="Reparse existing DB posts without crawling LINE")
    args = ap.parse_args()

    if args.reparse:
        res = reparse_all_posts(DB_PATH)
    else:
        res = collect_and_store(
            mode=args.mode,
            max_rounds=args.max_rounds,
            target_days=args.target_days,
            db_path=DB_PATH,
        )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
