from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from config import DB_PATH


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS raw_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_hash TEXT UNIQUE NOT NULL,
    group_name TEXT NOT NULL,
    author TEXT NOT NULL,
    post_date TEXT NOT NULL,
    post_time TEXT,
    post_datetime TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    is_deal_post INTEGER NOT NULL DEFAULT 0,
    parse_status TEXT NOT NULL DEFAULT 'ignored',
    deals_extracted INTEGER NOT NULL DEFAULT 0,
    parse_note TEXT,
    first_seen_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_raw_posts_group_dt ON raw_posts(group_name, post_datetime DESC);
CREATE INDEX IF NOT EXISTS idx_raw_posts_status ON raw_posts(parse_status);

CREATE TABLE IF NOT EXISTS flight_deals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL REFERENCES raw_posts(id) ON DELETE CASCADE,
    deal_key TEXT UNIQUE NOT NULL,
    group_name TEXT NOT NULL,
    author TEXT NOT NULL,
    post_date TEXT NOT NULL,
    post_datetime TEXT NOT NULL,
    deal_type TEXT NOT NULL DEFAULT 'flight',
    airline TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    route TEXT NOT NULL,
    dest_country TEXT,
    trip_days INTEGER,
    depart_date TEXT NOT NULL,
    days_before_depart INTEGER NOT NULL,
    price_twd INTEGER NOT NULL,
    original_price_twd INTEGER,
    seats_left INTEGER,
    outbound_flight TEXT,
    return_flight TEXT,
    baggage_checked_kg INTEGER,
    baggage_carryon_kg INTEGER,
    tax_included INTEGER NOT NULL DEFAULT 1,
    meal_included INTEGER NOT NULL DEFAULT 0,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_deals_route_depart ON flight_deals(route, depart_date);
CREATE INDEX IF NOT EXISTS idx_deals_type_post ON flight_deals(deal_type, post_datetime DESC);
CREATE INDEX IF NOT EXISTS idx_deals_lead_time ON flight_deals(deal_type, days_before_depart);
CREATE INDEX IF NOT EXISTS idx_deals_depart ON flight_deals(depart_date);

CREATE TABLE IF NOT EXISTS crawl_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    mode TEXT NOT NULL,
    status TEXT NOT NULL,
    groups_found INTEGER NOT NULL DEFAULT 0,
    raw_scanned INTEGER NOT NULL DEFAULT 0,
    new_posts INTEGER NOT NULL DEFAULT 0,
    new_deals INTEGER NOT NULL DEFAULT 0,
    detail TEXT
);
"""


def get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path | None = None) -> None:
    with get_conn(db_path) as conn:
        conn.executescript(SCHEMA_SQL)


def compute_post_hash(group_name: str, post_date: str, post_time: str, author: str, body: str) -> str:
    norm_body = " ".join(body.split())
    payload = f"{group_name}|{post_date}|{post_time}|{author}|{norm_body}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_deal_key(post_hash: str, deal: dict[str, Any]) -> str:
    parts = [
        post_hash[:16],
        str(deal.get("deal_type", "flight")),
        str(deal.get("origin", "")),
        str(deal.get("destination", "")),
        str(deal.get("airline", "")),
        str(deal.get("trip_days") or ""),
        str(deal.get("depart_date", "")),
        str(deal.get("price_twd", 0)),
        str(deal.get("outbound_flight") or ""),
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def upsert_post_and_deals(
    conn: sqlite3.Connection,
    post: dict[str, Any],
    deals: list[dict[str, Any]],
    reparse_existing: bool = False,
) -> tuple[bool, int]:
    """Insert a raw post and its extracted deals. Returns (is_new_post, new_deals_count)."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    post_hash = compute_post_hash(
        post["group_name"],
        post["post_date"],
        post.get("post_time") or "",
        post["author"],
        post["raw_text"],
    )

    existing = conn.execute(
        "SELECT id, parse_status FROM raw_posts WHERE post_hash = ?",
        (post_hash,),
    ).fetchone()

    is_new_post = existing is None
    if existing is None:
        cur = conn.execute(
            """
            INSERT INTO raw_posts (
                post_hash, group_name, author, post_date, post_time, post_datetime,
                raw_text, is_deal_post, parse_status, deals_extracted, parse_note, first_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                post_hash,
                post["group_name"],
                post["author"],
                post["post_date"],
                post.get("post_time") or "",
                post["post_datetime"],
                post["raw_text"],
                1 if post.get("is_deal_post") else 0,
                post.get("parse_status", "ignored"),
                len(deals),
                post.get("parse_note") or "",
                now,
            ),
        )
        post_id = cur.lastrowid
    else:
        post_id = existing["id"]
        if not reparse_existing:
            return False, 0
        conn.execute("DELETE FROM flight_deals WHERE post_id = ?", (post_id,))
        conn.execute(
            """
            UPDATE raw_posts
            SET is_deal_post = ?, parse_status = ?, deals_extracted = ?, parse_note = ?
            WHERE id = ?
            """,
            (
                1 if post.get("is_deal_post") else 0,
                post.get("parse_status", "ignored"),
                len(deals),
                post.get("parse_note") or "",
                post_id,
            ),
        )

    new_deals = 0
    for d in deals:
        deal_key = compute_deal_key(post_hash, d)
        try:
            conn.execute(
                """
                INSERT OR IGNORE INTO flight_deals (
                    post_id, deal_key, group_name, author, post_date, post_datetime,
                    deal_type, airline, origin, destination, route, dest_country,
                    trip_days, depart_date, days_before_depart, price_twd,
                    original_price_twd, seats_left, outbound_flight, return_flight,
                    baggage_checked_kg, baggage_carryon_kg, tax_included, meal_included, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    post_id,
                    deal_key,
                    post["group_name"],
                    post["author"],
                    post["post_date"],
                    post["post_datetime"],
                    d.get("deal_type", "flight"),
                    d.get("airline", "未標明"),
                    d.get("origin", "未標明"),
                    d.get("destination", "未標明"),
                    d.get("route", ""),
                    d.get("dest_country", ""),
                    d.get("trip_days"),
                    d["depart_date"],
                    d["days_before_depart"],
                    int(d["price_twd"]),
                    d.get("original_price_twd"),
                    d.get("seats_left"),
                    d.get("outbound_flight") or "",
                    d.get("return_flight") or "",
                    d.get("baggage_checked_kg"),
                    d.get("baggage_carryon_kg"),
                    1 if d.get("tax_included", True) else 0,
                    1 if d.get("meal_included", False) else 0,
                    d.get("notes") or "",
                ),
            )
            if conn.total_changes > 0:
                new_deals += 1
        except sqlite3.IntegrityError:
            continue

    return is_new_post, new_deals


def log_crawl(
    conn: sqlite3.Connection,
    started_at: str,
    finished_at: str,
    mode: str,
    status: str,
    groups_found: int,
    raw_scanned: int,
    new_posts: int,
    new_deals: int,
    detail: dict[str, Any] | str,
) -> None:
    detail_str = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    conn.execute(
        """
        INSERT INTO crawl_logs (
            started_at, finished_at, mode, status, groups_found,
            raw_scanned, new_posts, new_deals, detail
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            started_at,
            finished_at,
            mode,
            status,
            groups_found,
            raw_scanned,
            new_posts,
            new_deals,
            detail_str,
        ),
    )


def _lead_bucket(days: int) -> tuple[int, str]:
    if days <= 3:
        return (1, "0-3天 (最後急清)")
    if days <= 7:
        return (2, "4-7天 (1週內)")
    if days <= 14:
        return (3, "8-14天 (2週內)")
    if days <= 21:
        return (4, "15-21天 (3週內)")
    if days <= 30:
        return (5, "22-30天 (1個月內)")
    if days <= 60:
        return (6, "31-60天 (1-2個月)")
    return (7, "61天以上 (遠期)")


def build_analytics_payload(db_path: Path | None = None) -> dict[str, Any]:
    """Build the complete structured analytics JSON consumed by both FastAPI and GitHub Pages."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        deal_rows = conn.execute(
            """
            SELECT
                d.id, d.post_id, d.group_name, d.author, d.post_date, d.post_datetime,
                d.deal_type, d.airline, d.origin, d.destination, d.route, d.dest_country,
                d.trip_days, d.depart_date, d.days_before_depart, d.price_twd,
                d.original_price_twd, d.seats_left, d.outbound_flight, d.return_flight,
                d.baggage_checked_kg, d.baggage_carryon_kg, d.tax_included, d.meal_included,
                d.notes, p.raw_text
            FROM flight_deals d
            JOIN raw_posts p ON p.id = d.post_id
            ORDER BY d.post_datetime DESC, d.price_twd ASC
            """
        ).fetchall()

        review_rows = conn.execute(
            """
            SELECT id, group_name, author, post_date, post_datetime, raw_text, parse_note
            FROM raw_posts
            WHERE parse_status = 'needs_review'
            ORDER BY post_datetime DESC
            LIMIT 50
            """
        ).fetchall()

        log_rows = conn.execute(
            """
            SELECT id, started_at, finished_at, mode, status, groups_found,
                   raw_scanned, new_posts, new_deals, detail
            FROM crawl_logs
            ORDER BY id DESC
            LIMIT 30
            """
        ).fetchall()

        post_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_posts,
                SUM(CASE WHEN is_deal_post = 1 THEN 1 ELSE 0 END) AS deal_posts,
                SUM(CASE WHEN parse_status = 'parsed' THEN 1 ELSE 0 END) AS parsed_posts,
                SUM(CASE WHEN parse_status = 'needs_review' THEN 1 ELSE 0 END) AS review_posts,
                MIN(post_date) AS earliest_post_date,
                MAX(post_date) AS latest_post_date,
                MAX(post_datetime) AS latest_post_datetime
            FROM raw_posts
            WHERE is_deal_post = 1
            """
        ).fetchone()

    deals: list[dict[str, Any]] = [dict(r) for r in deal_rows]
    flight_only = [d for d in deals if d["deal_type"] == "flight"]

    # --- 1. Same-Departure-Date Price Drop Tracker (Pure Flight Only) ---
    # Track by (origin, destination, depart_date) across distinct post timestamps
    grouped_dep: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for d in flight_only:
        grouped_dep[(d["origin"], d["destination"], d["depart_date"])].append(d)

    price_drops: list[dict[str, Any]] = []
    for (origin, dest, dep_date), items in grouped_dep.items():
        # Sort chronologically by post_datetime, deduplicating identical (post_datetime, price, group)
        items_sorted = sorted(items, key=lambda x: (x["post_datetime"], x["price_twd"]))
        # Keep chronological observations; collapse multiple identical timestamps to lowest price
        by_ts: dict[str, dict[str, Any]] = {}
        for it in items_sorted:
            ts = it["post_datetime"]
            if ts not in by_ts or it["price_twd"] < by_ts[ts]["price_twd"]:
                by_ts[ts] = it
        obs = sorted(by_ts.values(), key=lambda x: x["post_datetime"])
        if len(obs) < 2:
            continue

        # Also check if observations span different post_dates OR different prices
        distinct_dates = {o["post_date"] for o in obs}
        distinct_prices = {o["price_twd"] for o in obs}
        if len(distinct_dates) < 2 and len(distinct_prices) < 2:
            continue

        first_o = obs[0]
        last_o = obs[-1]
        min_o = min(obs, key=lambda x: x["price_twd"])
        max_o = max(obs, key=lambda x: x["price_twd"])

        first_price = first_o["price_twd"]
        latest_price = last_o["price_twd"]
        diff_twd = latest_price - first_price
        diff_pct = round((diff_twd / first_price) * 100, 2) if first_price > 0 else 0.0
        peak_drop_twd = max_o["price_twd"] - min_o["price_twd"]
        peak_drop_pct = round((peak_drop_twd / max_o["price_twd"]) * 100, 2) if max_o["price_twd"] > 0 else 0.0

        status = "dropped" if diff_twd < 0 else ("rose" if diff_twd > 0 else "flat")
        price_drops.append(
            {
                "route": f"{origin} → {dest}",
                "origin": origin,
                "destination": dest,
                "depart_date": dep_date,
                "airline": last_o["airline"],
                "trip_days": last_o["trip_days"],
                "observations": len(obs),
                "first_post_date": first_o["post_date"],
                "first_post_datetime": first_o["post_datetime"],
                "first_days_before": first_o["days_before_depart"],
                "first_price": first_price,
                "latest_post_date": last_o["post_date"],
                "latest_post_datetime": last_o["post_datetime"],
                "latest_days_before": last_o["days_before_depart"],
                "latest_price": latest_price,
                "min_price": min_o["price_twd"],
                "max_price": max_o["price_twd"],
                "diff_twd": diff_twd,
                "diff_pct": diff_pct,
                "peak_drop_twd": peak_drop_twd,
                "peak_drop_pct": peak_drop_pct,
                "status": status,
                "history": [
                    {
                        "post_date": o["post_date"],
                        "post_datetime": o["post_datetime"],
                        "days_before_depart": o["days_before_depart"],
                        "price_twd": o["price_twd"],
                        "airline": o["airline"],
                        "group_name": o["group_name"],
                        "seats_left": o["seats_left"],
                    }
                    for o in obs
                ],
            }
        )

    price_drops.sort(key=lambda x: (x["diff_pct"], x["diff_twd"]))

    dropped_items = [x for x in price_drops if x["diff_twd"] < 0]
    rose_items = [x for x in price_drops if x["diff_twd"] > 0]
    flat_items = [x for x in price_drops if x["diff_twd"] == 0]

    drop_summary = {
        "tracked_departures": len(price_drops),
        "dropped_count": len(dropped_items),
        "flat_count": len(flat_items),
        "rose_count": len(rose_items),
        "dropped_ratio_pct": round(len(dropped_items) / len(price_drops) * 100, 1) if price_drops else 0.0,
        "avg_drop_twd": round(statistics.mean([abs(x["diff_twd"]) for x in dropped_items])) if dropped_items else 0,
        "avg_drop_pct": round(statistics.mean([abs(x["diff_pct"]) for x in dropped_items]), 1) if dropped_items else 0.0,
        "median_drop_pct": round(statistics.median([abs(x["diff_pct"]) for x in dropped_items]), 1) if dropped_items else 0.0,
        "max_drop_twd": max([abs(x["diff_twd"]) for x in dropped_items], default=0),
        "max_drop_pct": max([abs(x["diff_pct"]) for x in dropped_items], default=0.0),
        "biggest_drop_example": dropped_items[0] if dropped_items else None,
    }

    # --- 2. Lead-Time Price Decay Analysis (Raw + Route-Normalized Index!) ---
    route_prices_map: dict[str, list[int]] = defaultdict(list)
    for d in flight_only:
        if d["days_before_depart"] >= 0:
            route_prices_map[d["route"]].append(d["price_twd"])

    route_medians: dict[str, float] = {
        r: statistics.median(ps) for r, ps in route_prices_map.items() if len(ps) >= 3
    }

    bucket_raw: dict[tuple[int, str], list[int]] = defaultdict(list)
    bucket_norm: dict[tuple[int, str], list[float]] = defaultdict(list)
    route_bucket_raw: dict[str, dict[tuple[int, str], list[int]]] = defaultdict(lambda: defaultdict(list))
    scatter_points: list[dict[str, Any]] = []

    for d in flight_only:
        dbd = d["days_before_depart"]
        if dbd < 0 or dbd > 180:
            continue
        b = _lead_bucket(dbd)
        bucket_raw[b].append(d["price_twd"])
        route_bucket_raw[d["route"]][b].append(d["price_twd"])
        if d["route"] in route_medians and route_medians[d["route"]] > 0:
            idx = round((d["price_twd"] / route_medians[d["route"]]) * 100, 1)
            bucket_norm[b].append(idx)
        else:
            idx = None
        scatter_points.append(
            {
                "days_before": dbd,
                "price_twd": d["price_twd"],
                "route": d["route"],
                "airline": d["airline"],
                "depart_date": d["depart_date"],
                "post_date": d["post_date"],
                "norm_index": idx,
            }
        )

    lead_time_buckets: list[dict[str, Any]] = []
    for b_key in sorted(bucket_raw.keys()):
        ps = bucket_raw[b_key]
        norms = bucket_norm.get(b_key, [])
        lead_time_buckets.append(
            {
                "order": b_key[0],
                "label": b_key[1],
                "count": len(ps),
                "avg_price": round(statistics.mean(ps)),
                "median_price": round(statistics.median(ps)),
                "min_price": min(ps),
                "max_price": max(ps),
                "norm_index_avg": round(statistics.mean(norms), 1) if norms else None,
                "norm_index_median": round(statistics.median(norms), 1) if norms else None,
                "norm_sample_count": len(norms),
            }
        )

    route_lead_buckets: dict[str, list[dict[str, Any]]] = {}
    for route, bmap in route_bucket_raw.items():
        if sum(len(v) for v in bmap.values()) < 3:
            continue
        route_lead_buckets[route] = [
            {
                "order": bk[0],
                "label": bk[1],
                "count": len(bmap[bk]),
                "avg_price": round(statistics.mean(bmap[bk])),
                "median_price": round(statistics.median(bmap[bk])),
                "min_price": min(bmap[bk]),
            }
            for bk in sorted(bmap.keys())
        ]

    # --- 3. Route Trends (Daily Min / Avg by Route) ---
    route_daily: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    route_summary_raw: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for d in flight_only:
        route_daily[d["route"]][d["post_date"]].append(d["price_twd"])
        route_summary_raw[d["route"]].append(d)

    route_trends: list[dict[str, Any]] = []
    for route, items in route_summary_raw.items():
        all_prices = [x["price_twd"] for x in items]
        series = []
        for pdate in sorted(route_daily[route].keys()):
            ps = route_daily[route][pdate]
            series.append(
                {
                    "post_date": pdate,
                    "min_price": min(ps),
                    "avg_price": round(statistics.mean(ps)),
                    "max_price": max(ps),
                    "count": len(ps),
                }
            )
        latest_item = max(items, key=lambda x: x["post_datetime"])
        route_trends.append(
            {
                "route": route,
                "origin": latest_item["origin"],
                "destination": latest_item["destination"],
                "dest_country": latest_item["dest_country"],
                "count": len(items),
                "min_price": min(all_prices),
                "median_price": round(statistics.median(all_prices)),
                "avg_price": round(statistics.mean(all_prices)),
                "max_price": max(all_prices),
                "latest_price": latest_item["price_twd"],
                "latest_post_date": latest_item["post_date"],
                "series": series,
            }
        )

    route_trends.sort(key=lambda x: (-x["count"], x["min_price"]))

    # --- 4. Filter Facets ---
    origins = sorted({d["origin"] for d in deals if d["origin"]})
    destinations = sorted({d["destination"] for d in deals if d["destination"]})
    airlines = sorted({d["airline"] for d in deals if d["airline"]})
    groups = sorted({d["group_name"] for d in deals if d["group_name"]})
    depart_months = sorted({d["depart_date"][:7] for d in deals if d["depart_date"]})

    # Clean crawl logs
    crawl_logs = []
    for r in log_rows:
        item = dict(r)
        try:
            item["detail"] = json.loads(item["detail"]) if item["detail"] else {}
        except Exception:
            pass
        crawl_logs.append(item)

    # Overview KPIs
    latest_date = post_stats["latest_post_date"] if post_stats else None
    latest_day_flights = [d for d in flight_only if latest_date and d["post_date"] == latest_date]
    cheapest_flight = min(flight_only, key=lambda x: x["price_twd"]) if flight_only else None

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "overview": {
            "total_deal_posts": (post_stats["deal_posts"] or 0) if post_stats else 0,
            "parsed_posts": (post_stats["parsed_posts"] or 0) if post_stats else 0,
            "review_posts": (post_stats["review_posts"] or 0) if post_stats else 0,
            "total_deals": len(deals),
            "flight_deals_count": len(flight_only),
            "package_deals_count": sum(1 for d in deals if d["deal_type"] == "package"),
            "tour_deals_count": sum(1 for d in deals if d["deal_type"] == "tour"),
            "unique_routes": len(route_summary_raw),
            "earliest_post_date": post_stats["earliest_post_date"] if post_stats else None,
            "latest_post_date": latest_date,
            "latest_post_datetime": post_stats["latest_post_datetime"] if post_stats else None,
            "latest_day_flight_count": len(latest_day_flights),
            "cheapest_flight": {
                "route": cheapest_flight["route"],
                "price_twd": cheapest_flight["price_twd"],
                "depart_date": cheapest_flight["depart_date"],
                "airline": cheapest_flight["airline"],
            }
            if cheapest_flight
            else None,
        },
        "facets": {
            "origins": origins,
            "destinations": destinations,
            "airlines": airlines,
            "groups": groups,
            "depart_months": depart_months,
        },
        "deals": deals,
        "drop_summary": drop_summary,
        "price_drops": price_drops,
        "lead_time_buckets": lead_time_buckets,
        "route_lead_buckets": route_lead_buckets,
        "lead_time_scatter": scatter_points,
        "route_trends": route_trends,
        "needs_review": [dict(r) for r in review_rows],
        "crawl_logs": crawl_logs,
    }
