from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from parser import parse_post, split_raw_messages


def main() -> None:
    sample_path = ROOT / "data" / "sample_dump.json"
    data = json.loads(sample_path.read_text(encoding="utf-8-sig"))

    total_msgs = 0
    total_deal_posts = 0
    parsed_posts = 0
    review_posts = 0
    total_deals = 0
    by_type = {"flight": 0, "package": 0, "tour": 0}

    for grp in data:
        gname = grp["group"]
        msgs = split_raw_messages(gname, grp["messages"])
        print(f"\n=== {gname} ({len(msgs)} non-system messages) ===")
        for m in msgs:
            total_msgs += 1
            ann, deals = parse_post(m)
            if ann["is_deal_post"]:
                total_deal_posts += 1
                if ann["parse_status"] == "parsed":
                    parsed_posts += 1
                else:
                    review_posts += 1
                    print(f"  [NEEDS REVIEW] {m['post_datetime']} {m['author']}: {m['raw_text'][:90]}...")
                total_deals += len(deals)
                for d in deals:
                    by_type[d["deal_type"]] = by_type.get(d["deal_type"], 0) + 1
                sample_str = ", ".join(
                    f"{d['deal_type']}:{d['route']}({d['airline']}) {d['depart_date']}(D-{d['days_before_depart']}) ${d['price_twd']}"
                    for d in deals[:3]
                )
                more = f" (+{len(deals)-3} more)" if len(deals) > 3 else ""
                print(f"  [OK x{len(deals):2d}] {m['post_datetime']} {m['author'][:8]} -> {sample_str}{more}")
            else:
                print(f"  [SKIP] {m['post_datetime']} {m['author']}: {m['raw_text'][:50]}")

    print("\n================ SUMMARY ================")
    print(f"Total non-system msgs: {total_msgs}")
    print(f"Deal posts detected:   {total_deal_posts}")
    print(f"Parsed successfully:   {parsed_posts} / {total_deal_posts} ({parsed_posts/max(total_deal_posts,1)*100:.1f}%)")
    print(f"Needs review:          {review_posts}")
    print(f"Total extracted deals: {total_deals}  (by type: {by_type})")
    assert review_posts == 0, f"Expected 0 review_posts on sample_dump, got {review_posts}"


if __name__ == "__main__":
    main()
