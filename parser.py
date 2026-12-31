from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from config import AIRLINES, DESTINATIONS, FLIGHT_PREFIX_TO_AIRLINE, ORIGINS

DATE_HEADER_RE = re.compile(r"^(\d{4})年(\d{1,2})月(\d{1,2})日$")
MSG_TAIL_TIME_RE = re.compile(r",\s*(上午|下午)\s*(\d{1,2}):(\d{2})$")
SYSTEM_MSG_RE = re.compile(r"(加入聊天|離開聊天|已收回訊息|已退出聊天|已設定公告|已被強制退出)$")

FLIGHT_NUM_RE = re.compile(r"\b([A-Z]{2}|7C|5J|B7)\s?(\d{2,4})\b")
FLIGHT_TIME_RE = re.compile(r"(\d{1,2})\s*:\s*(\d{2})|\b(\d{4})\b")

# Sorted longest-first to avoid partial alias shadowing (e.g., 高雄小港 before 高雄, 濟州島 before 濟州)
ORIGIN_KEYS = sorted(ORIGINS.keys(), key=len, reverse=True)
DEST_KEYS = sorted(DESTINATIONS.keys(), key=len, reverse=True)
AIRLINE_KEYS = sorted(AIRLINES.keys(), key=len, reverse=True)


def parse_12h_to_24h(ampm: str, hour_str: str, minute_str: str) -> str:
    h = int(hour_str)
    m = int(minute_str)
    if ampm == "上午":
        if h == 12:
            h = 0
    elif ampm == "下午":
        if h != 12:
            h += 12
    return f"{h:02d}:{m:02d}"


def infer_depart_date(post_date_str: str, month: int, day: int) -> tuple[str | None, int | None]:
    """Infer YYYY-MM-DD for an M/D departure date relative to post_date."""
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None, None
    pdate = datetime.strptime(post_date_str, "%Y-%m-%d").date()
    candidates: list[date] = []
    for yr in (pdate.year - 1, pdate.year, pdate.year + 1):
        try:
            candidates.append(date(yr, month, day))
        except ValueError:
            continue
    if not candidates:
        return None, None

    # Prefer dates on or after post_date - 14 days, closest forward
    best = None
    best_diff = None
    for c in candidates:
        diff = (c - pdate).days
        if -14 <= diff <= 330:
            if best is None or abs(diff) < abs(best_diff):
                best = c
                best_diff = diff
    if best is None:
        # Fallback: closest candidate
        best = min(candidates, key=lambda c: abs((c - pdate).days))
        best_diff = (best - pdate).days
    return best.strftime("%Y-%m-%d"), best_diff


def split_raw_messages(group_name: str, raw_messages: list[str], fallback_date: str | None = None) -> list[dict[str, Any]]:
    """Convert raw LcListView strings into structured message dicts with post_date & author."""
    current_date = fallback_date or date.today().strftime("%Y-%m-%d")
    parsed: list[dict[str, Any]] = []

    for line in raw_messages:
        s = (line or "").strip()
        if not s:
            continue
        m_date = DATE_HEADER_RE.match(s)
        if m_date:
            y, mo, d = int(m_date.group(1)), int(m_date.group(2)), int(m_date.group(3))
            current_date = f"{y:04d}-{mo:02d}-{d:02d}"
            continue

        if SYSTEM_MSG_RE.search(s):
            continue

        m_time = MSG_TAIL_TIME_RE.search(s)
        if not m_time:
            continue

        post_time = parse_12h_to_24h(m_time.group(1), m_time.group(2), m_time.group(3))
        head_and_body = s[: m_time.start()].strip()

        comma_idx = head_and_body.find(", ")
        if comma_idx == -1:
            continue
        author = head_and_body[:comma_idx].strip()
        body = head_and_body[comma_idx + 2 :].strip()
        if not body:
            continue

        parsed.append(
            {
                "group_name": group_name,
                "author": author,
                "post_date": current_date,
                "post_time": post_time,
                "post_datetime": f"{current_date} {post_time}",
                "raw_text": body,
            }
        )
    return parsed


def is_deal_post(body: str) -> bool:
    """Distinguish clearance flight/package/tour deal posts from ordinary user chat."""
    if len(body) < 35:
        return False
    has_price_cue = bool(re.search(r"(\$|💵|一口價|機票\s*\d{4,5}|直售價|每人\s*\$?\d)", body))
    has_num_price = bool(re.search(r"(?:\$|💵\s*[:：]?\s*|一口價\s*[:：]?\s*|每人\s*\$?)(\d{1,2},?\d{3,4})", body))
    has_travel_cue = bool(
        re.search(r"(機票|清倉|清艙|出發|去程|回程|託運|托運|團號|直售價|機\+酒|機酒|航班|來回)", body)
    )
    return (has_price_cue or has_num_price) and has_travel_cue


def _clean_text(text: str) -> str:
    # Remove object replacement char and variation selectors that break regexes
    t = text.replace("\ufffc", " ").replace("\ufe0f", "").replace("\u200d", "")
    # Normalize full-width digits
    fw_digits = str.maketrans("０１２３４５６７８９，：＄", "0123456789,:$")
    return t.translate(fw_digits)


def _find_airline(text: str) -> str | None:
    for k in AIRLINE_KEYS:
        if k in text:
            return AIRLINES[k]
    m = FLIGHT_NUM_RE.search(text)
    if m and m.group(1) in FLIGHT_PREFIX_TO_AIRLINE:
        return FLIGHT_PREFIX_TO_AIRLINE[m.group(1)]
    return None


def _find_origin(text: str) -> str | None:
    # Explicit departure patterns first
    m = re.search(r"(高雄小港|高雄|桃園|台中|台北|松山)\s*(?:出發|--|-|➔|➜|→|•|▪|｜|\||/|_|到)", text)
    if m:
        return ORIGINS[m.group(1)][0]
    m2 = re.search(r"去程\s*(?:[A-Z0-9]{2}\s*\d{2,4}\s*)?(高雄小港|高雄|桃園|台中|台北|松山)", text)
    if m2:
        return ORIGINS[m2.group(1)][0]
    m3 = re.search(r"(?:[A-Z]{2}|7C|5J)\s?\d{2,4}\s+(高雄小港|高雄|桃園|台中|台北|松山)", text)
    if m3:
        return ORIGINS[m3.group(1)][0]
    # Generic mention (avoid matching 日本松山 as Taiwan松山)
    for k in ("高雄小港", "小港", "高雄", "桃園", "台中", "台北", "TPE", "KHH", "RMQ"):
        if k in text:
            return ORIGINS[k][0]
    return None


def _find_destination(text: str) -> tuple[str | None, str]:
    # Prefer destination right after separator (-- / - / ｜ / _ / • / ➜ / →)
    m = re.search(r"(?:--|-|_|•|▪|｜|\||➜|→|➔)\s*([一-龥A-Za-z]{2,5})", text)
    if m:
        cand = m.group(1)
        for k in DEST_KEYS:
            if k in cand:
                city, _, country = DESTINATIONS[k]
                return city, country

    # Scan for destination keywords (preferring specific cities over region names like 九州/四國/北海道 when both appear)
    found: list[tuple[int, str, str, str]] = []
    for k in DEST_KEYS:
        idx = text.find(k)
        if idx != -1:
            city, _, country = DESTINATIONS[k]
            # Skip "松山" if it looks like Taiwan departure
            if k == "松山":
                continue
            found.append((idx, k, city, country))
    if not found:
        return None, ""
    # Prefer more specific city names if present alongside broad region names
    broad = {"四國", "九州", "關東", "關西", "北海道", "中部"}
    specific = [x for x in found if x[1] not in broad]
    chosen = min(specific, key=lambda x: x[0]) if specific else min(found, key=lambda x: x[0])
    return chosen[2], chosen[3]


def _extract_baggage(text: str) -> tuple[int | None, int | None]:
    checked = None
    carry = None
    m1 = re.search(r"(?:託運|托運)(?:行李)?\s*(\d{1,2})\s*(?:kg|KG|公斤)", text)
    if not m1:
        m1 = re.search(r"(\d{1,2})\s*(?:kg|KG|公斤)\s*(?:託運|托運)", text)
    if m1:
        checked = int(m1.group(1))

    m2 = re.search(r"手提(?:行李)?\s*(\d{1,2})\s*(?:kg|KG|公斤|公)", text)
    if not m2:
        m2 = re.search(r"(\d{1,2})\s*(?:kg|KG|公斤)\s*手提", text)
    if m2:
        carry = int(m2.group(1))
    return checked, carry


def _extract_flights(text: str) -> tuple[str, str]:
    """Extract concise outbound & return flight summary strings."""
    # Look for ▶去程 ... ▶回程 ...
    m_out = re.search(r"(?:▶?去程)\s*([^▶回程\n]{6,60}?)(?=\s*(?:▶?回程|---|🧳|🎒|✅|🔸|⭐|$))", text)
    m_ret = re.search(r"(?:▶?回程)\s*([^▶\n]{6,60}?)(?=\s*(?:---|🧳|🎒|✅|🔸|⭐|🔹|$))", text)
    if m_out or m_ret:
        return (m_out.group(1).strip() if m_out else ""), (m_ret.group(1).strip() if m_ret else "")

    # Otherwise match flight code pairs like "IT268 1450/1850 IT269 1940/2235"
    matches = list(
        re.finditer(
            r"\b((?:[A-Z]{2}|7C|5J|B7)\s?\d{2,4})\s+([^\s🔸⭐💵🌺🧳🔹…]{2,40}(?:\s+(?:➔|➜|→|--|/)\s*\d{1,2}:?\d{2}(?:\+1)?)?)",
            text,
        )
    )
    if len(matches) >= 2:
        out_s = f"{matches[0].group(1).replace(' ', '')} {matches[0].group(2)}".strip()
        ret_s = f"{matches[1].group(1).replace(' ', '')} {matches[1].group(2)}".strip()
        return out_s[:55], ret_s[:55]
    if len(matches) == 1:
        return f"{matches[0].group(1).replace(' ', '')} {matches[0].group(2)}".strip()[:55], ""
    return "", ""


def _extract_default_days(text: str) -> int | None:
    # Avoid matching "5/6日" as single day unless unambiguous
    if re.search(r"\d/\d\s*[日天]", text):
        return None
    m = re.search(r"(?:[一-龥A-Za-z_ ])(\d{1,2})\s*[日天](?![a-zA-Z0-9])", text)
    if m:
        d = int(m.group(1))
        if 2 <= d <= 15:
            return d
    # Chinese numeral days (五日/四日/六日)
    zh_map = {"二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    m_zh = re.search(r"([二三四五六七八九十])[日天]", text)
    if m_zh:
        return zh_map[m_zh.group(1)]
    return None


def _parse_date_list_expr(expr: str) -> list[dict[str, Any]]:
    """
    Parse date expressions like:
      '1/07(6)、1/14(2)'
      '2/13、24'
      '2🈷21、23'
      '1 /25'
      '1/02 (5天)、1/05 (4天)'
      '1/10、1/13 (各剩2席）'
      '1/08. (剩1)'
      '2/01(6)春節'
    """
    s = expr.replace("🈷", "/").replace("月", "/")
    # Normalize double slashes or spaces around slash: '1//07' or '1 /25' -> '1/07', '1/25'
    s = re.sub(r"(\d{1,2})\s*/+\s*(\d{1,2})", r"\1/\2", s)

    # Check shared seats hint like "(各剩2席)" or "(剩2)" at end of expression
    shared_seats = None
    m_shared = re.search(r"[（(]\s*(?:各剩|剩餘?|最後|僅剩)\s*(\d{1,2})\s*[席位張]?\s*[）)]", s)
    if m_shared:
        shared_seats = int(m_shared.group(1))

    # Tokenize by common list separators (、 , ， / whitespace when followed by M/D)
    results: list[dict[str, Any]] = []
    last_month: int | None = None

    # Find each date item: either M/D or standalone D after a comma/頓號
    pattern = re.compile(
        r"(?:(?P<m>\d{1,2})/(?P<d>\d{1,2})|(?:[、,，]\s*)(?P<d_only>\d{1,2})(?![/:0-9]))"
        r"(?:\s*[.。]?\s*[（(](?P<paren>[^）)]{1,14})[）)])?"
        r"(?P<tag>春節|過年|連假|寒假|暑假)?"
    )

    for m in pattern.finditer(s):
        if m.group("m"):
            mo = int(m.group("m"))
            dy = int(m.group("d"))
            if not (1 <= mo <= 12 and 1 <= dy <= 31):
                continue
            last_month = mo
        else:
            if last_month is None:
                continue
            mo = last_month
            dy = int(m.group("d_only"))
            if not (1 <= dy <= 31):
                continue

        seats = None
        days_override = None
        paren = (m.group("paren") or "").strip()
        if paren:
            m_days = re.search(r"(\d{1,2})\s*[天日]", paren)
            if m_days:
                days_override = int(m_days.group(1))
            else:
                m_seat = re.search(r"(?:各剩|剩餘?|最後|僅剩)?\s*(\d{1,2})\s*[席位張]?$", paren)
                if m_seat and not re.search(r"[一二三四五六日]$", paren):
                    seats = int(m_seat.group(1))

        if seats is None and shared_seats is not None:
            seats = shared_seats

        results.append(
            {
                "month": mo,
                "day": dy,
                "seats_left": seats,
                "trip_days_override": days_override,
                "tag": m.group("tag") or "",
            }
        )
    return results


def _extract_price(text: str) -> int | None:
    m = re.search(r"(?:\$|💵\s*[:：]?\s*|機票\s*\$?|每人\s*\$?|一口價\s*[:：]?\s*\$?)(\d{1,2},?\d{3,4})", text)
    if not m:
        return None
    val = int(m.group(1).replace(",", ""))
    if 1500 <= val <= 200000:
        return val
    return None


def _parse_bullet_summary(text: str, post_date: str, shared: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse list-style clearance summaries like '• 2/02 亞航. 北海道 6天 --$21,700'."""
    deals: list[dict[str, Any]] = []
    # Match bullet lines
    bullet_re = re.compile(
        r"[•·●▪]\s*(\d{1,2})\s*/\s*(\d{1,2})\s+([^•·●▪$]{3,45}?)\s*(?:--|—|-|：|:|\s)\s*\$?\s*(\d{1,2},?\d{3,4})"
    )
    for m in bullet_re.finditer(text):
        mo, dy = int(m.group(1)), int(m.group(2))
        desc = m.group(3).strip()
        price = int(m.group(4).replace(",", ""))
        if not (1500 <= price <= 200000):
            continue
        dep_date, dbd = infer_depart_date(post_date, mo, dy)
        if not dep_date:
            continue

        airline = _find_airline(desc) or shared.get("airline") or "未標明"
        origin = _find_origin(desc) or "桃園"  # Taiwan clearance summary lists default to Taipei/Taoyuan unless 高雄/台中 stated
        dest, country = _find_destination(desc)
        if not dest:
            continue
        days = _extract_default_days(desc)

        deals.append(
            {
                "deal_type": "flight",
                "airline": airline,
                "origin": origin,
                "destination": dest,
                "route": f"{origin} → {dest}",
                "dest_country": country,
                "trip_days": days,
                "depart_date": dep_date,
                "days_before_depart": dbd,
                "price_twd": price,
                "original_price_twd": None,
                "seats_left": None,
                "outbound_flight": "",
                "return_flight": "",
                "baggage_checked_kg": shared.get("baggage_checked_kg"),
                "baggage_carryon_kg": shared.get("baggage_carryon_kg"),
                "tax_included": shared.get("tax_included", True),
                "meal_included": shared.get("meal_included", False),
                "notes": "過年/清單清倉" if "過年" in text or "春節" in text else "清單清倉",
            }
        )
    return deals


def _parse_tour_post(text: str, post_date: str, shared: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse group tour cancellation / 一口價 posts from 馬上飛."""
    deals: list[dict[str, Any]] = []
    # Split multi-tour posts by '-----'
    chunks = [c.strip() for c in re.split(r"-{6,}", text) if c.strip()]
    base_airline = _find_airline(text) or "未標明"
    base_origin = _find_origin(text) or "高雄"
    base_dest, base_country = _find_destination(text)
    base_days = _extract_default_days(text)

    for chunk in chunks:
        if "一口價" not in chunk and "早鳥價" not in chunk and "直售價" not in chunk and "團號" not in chunk:
            continue
        m_price = re.search(r"(?:一口價|早鳥價)\s*[:：]?\s*\$?\s*(\d{1,2},?\d{3,4})", chunk)
        if not m_price:
            continue
        price = int(m_price.group(1).replace(",", ""))
        if not (5000 <= price <= 250000):
            continue

        orig_price = None
        m_orig = re.search(r"(?:直客價|直售價|售價)\s*[:：]?\s*\$?\s*(\d{1,2},?\d{3,4})", chunk)
        if m_orig:
            orig_price = int(m_orig.group(1).replace(",", ""))

        # Remove deadline dates like 開票D/L：12/31 before scanning departure dates
        chunk_no_dl = re.sub(r"開票\s*D/L\s*[:：]?\s*\d{1,2}/\d{1,2}", "", chunk)
        dates = _parse_date_list_expr(chunk_no_dl)
        if not dates:
            continue

        airline = _find_airline(chunk) or base_airline
        origin = _find_origin(chunk) or base_origin
        dest, country = _find_destination(chunk)
        if not dest:
            dest, country = base_dest, base_country
        if not dest:
            continue
        days = _extract_default_days(chunk) or base_days

        seats = None
        m_seat = re.search(r"(?:最後|剩餘?|僅剩)\s*(\d{1,2})\s*[席位]", chunk)
        if m_seat:
            seats = int(m_seat.group(1))

        # Only take the first cluster of departure dates (avoid trailing irrelevant dates)
        for dt in dates[:4]:
            dep_date, dbd = infer_depart_date(post_date, dt["month"], dt["day"])
            if not dep_date:
                continue
            deals.append(
                {
                    "deal_type": "tour",
                    "airline": airline,
                    "origin": origin,
                    "destination": dest,
                    "route": f"{origin} → {dest}",
                    "dest_country": country,
                    "trip_days": dt["trip_days_override"] or days,
                    "depart_date": dep_date,
                    "days_before_depart": dbd,
                    "price_twd": price,
                    "original_price_twd": orig_price,
                    "seats_left": dt["seats_left"] or seats,
                    "outbound_flight": "",
                    "return_flight": "",
                    "baggage_checked_kg": shared.get("baggage_checked_kg"),
                    "baggage_carryon_kg": shared.get("baggage_carryon_kg"),
                    "tax_included": True,
                    "meal_included": True,
                    "notes": "團體現金一口價",
                }
            )
    return deals


def _parse_flynow_flight_post(text: str, post_date: str, shared: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse 馬上飛 flight clearance posts containing 💵 and 🗓."""
    deals: list[dict[str, Any]] = []
    # Cut off footer after ▶去程 / ✅含稅 so dates like 11/20-3/14 (event dates) are never misread
    body_main = re.split(r"(?:▶\s*去程|✅\s*含稅|🎒\s*含)", text, maxsplit=1)[0]

    airline = _find_airline(text) or "未標明"
    origin = _find_origin(text) or "高雄"
    dest, country = _find_destination(body_main)
    if not dest:
        dest, country = _find_destination(text)
    if not dest:
        return []

    default_days = _extract_default_days(body_main)
    out_f, ret_f = _extract_flights(text)

    # Check global seat hint like "最後1席" or "快閃1席" or "只有1席" or "過年剩2席"
    global_seats = None
    m_gseat = re.search(r"(?:最後|快閃|只有|僅剩|過年剩|剩)\s*(\d{1,2})\s*席", body_main)
    if m_gseat:
        global_seats = int(m_gseat.group(1))

    # Split by 💵 blocks
    blocks = re.split(r"💵", body_main)[1:]
    base_price: int | None = None
    for blk in blocks:
        # Handle surcharge blocks like "💵純機票/機加酒再+1500 🗓：2/16"
        m_add = re.search(r"(?:再\s*\+|\+\s*)(\d{3,5})", blk[:30])
        if m_add and base_price is not None:
            price = base_price + int(m_add.group(1))
            price_end = m_add.end()
        else:
            m_price = re.search(r"[:：]?\s*\$?\s*(\d{1,2},?\d{3,4})", blk)
            if not m_price:
                continue
            price = int(m_price.group(1).replace(",", ""))
            price_end = m_price.end()
            if 2500 <= price <= 200000 and base_price is None:
                base_price = price

        if not (2500 <= price <= 200000):
            continue

        blk_days = default_days
        m_bday = re.search(r"(\d{1,2})\s*[天日]", blk)
        if m_bday:
            blk_days = int(m_bday.group(1))

        # Take text from 🗓 onward if present, else after price
        m_cal = re.search(r"🗓\s*[:：]?\s*(.+)$", blk)
        date_expr = m_cal.group(1) if m_cal else blk[price_end:]
        parsed_dates = _parse_date_list_expr(date_expr)
        for dt in parsed_dates:
            dep_date, dbd = infer_depart_date(post_date, dt["month"], dt["day"])
            if not dep_date:
                continue
            notes_parts = []
            if dt["tag"]:
                notes_parts.append(dt["tag"])
            if "現金" in text:
                notes_parts.append("現金價")
            deals.append(
                {
                    "deal_type": "flight",
                    "airline": airline,
                    "origin": origin,
                    "destination": dest,
                    "route": f"{origin} → {dest}",
                    "dest_country": country,
                    "trip_days": dt["trip_days_override"] or blk_days,
                    "depart_date": dep_date,
                    "days_before_depart": dbd,
                    "price_twd": price,
                    "original_price_twd": None,
                    "seats_left": dt["seats_left"] if dt["seats_left"] is not None else global_seats,
                    "outbound_flight": out_f,
                    "return_flight": ret_f,
                    "baggage_checked_kg": shared.get("baggage_checked_kg"),
                    "baggage_carryon_kg": shared.get("baggage_carryon_kg"),
                    "tax_included": shared.get("tax_included", True),
                    "meal_included": shared.get("meal_included", False),
                    "notes": " / ".join(notes_parts),
                }
            )
    return deals


def _parse_jerlun_segment(
    seg: str,
    post_date: str,
    shared: dict[str, Any],
    ctx: dict[str, Any],
) -> list[dict[str, Any]]:
    """Parse a single route segment from 台灣の日韓清艙機票."""
    # Strip trailing boilerplate footer inside segment
    main = re.split(r"(?:🧳|🔹|⛩️?請私|🇰🇷請私|\*\*飯店不可選|❇️)", seg, maxsplit=1)[0].strip()
    if not main:
        return []

    airline = _find_airline(main) or ctx.get("airline") or shared.get("airline") or "未標明"
    origin = _find_origin(main) or ctx.get("origin") or shared.get("origin") or "桃園"
    dest, country = _find_destination(main)
    if not dest:
        dest, country = ctx.get("destination"), ctx.get("dest_country", "")
    if not dest:
        return []

    days = _extract_default_days(main) or ctx.get("trip_days")
    out_f, ret_f = _extract_flights(main)
    if not out_f:
        out_f, ret_f = ctx.get("outbound_flight", ""), ctx.get("return_flight", "")

    # Update context for subsequent segments separated by ………
    ctx["airline"] = airline
    ctx["origin"] = origin
    ctx["destination"] = dest
    ctx["dest_country"] = country
    ctx["trip_days"] = days
    if out_f:
        ctx["outbound_flight"] = out_f
        ctx["return_flight"] = ret_f

    is_pkg_title = "機酒" in main[:30] or "機+酒" in main[:30]
    deals: list[dict[str, Any]] = []

    def _emit(
        deal_type: str,
        price: int,
        dt: dict[str, Any],
        extra_note: str = "",
    ) -> None:
        dep_date, dbd = infer_depart_date(post_date, dt["month"], dt["day"])
        if not dep_date:
            return
        notes_parts = []
        if dt.get("tag"):
            notes_parts.append(dt["tag"])
        if extra_note:
            notes_parts.append(extra_note)
        deals.append(
            {
                "deal_type": deal_type,
                "airline": airline,
                "origin": origin,
                "destination": dest,
                "route": f"{origin} → {dest}",
                "dest_country": country,
                "trip_days": dt["trip_days_override"] or days,
                "depart_date": dep_date,
                "days_before_depart": dbd,
                "price_twd": price,
                "original_price_twd": None,
                "seats_left": dt["seats_left"],
                "outbound_flight": out_f,
                "return_flight": ret_f,
                "baggage_checked_kg": shared.get("baggage_checked_kg"),
                "baggage_carryon_kg": shared.get("baggage_carryon_kg"),
                "tax_included": shared.get("tax_included", True),
                "meal_included": shared.get("meal_included", False),
                "notes": " / ".join(notes_parts),
            }
        )

    # Determine order of price & date markers (🔸 with actual price vs ⭐)
    first_star = main.find("⭐")
    m_dia_price = re.search(r"🔸\s*(?:機票)?\s*\$\s*\d{1,2},?\d{3,4}", main)
    first_dia_price = m_dia_price.start() if m_dia_price else -1

    # Mode A: Price-first (🔸$PRICE ⭐DATES) — e.g. Scoot Seoul, Tigerair Ishigaki
    if first_dia_price != -1 and (first_star == -1 or first_dia_price < first_star):
        chunks = re.split(r"🔸", main)[1:]
        for ch in chunks:
            m_p = re.search(r"(?:機票)?\s*\$?\s*(\d{1,2},?\d{3,4})", ch)
            if not m_p:
                continue
            price = int(m_p.group(1).replace(",", ""))
            if not (1500 <= price <= 200000):
                continue
            m_st = re.search(r"⭐\s*(.+)$", ch)
            date_expr = m_st.group(1) if m_st else ch[m_p.end() :]
            # Strip trailing 🌺機+酒 note if present
            pkg_match = re.search(r"🌺\s*機\+酒[^$]{0,20}\$\s*(\d{1,2},?\d{3,4})", date_expr)
            date_expr_clean = re.split(r"🌺", date_expr, maxsplit=1)[0]
            dts = _parse_date_list_expr(date_expr_clean)
            for dt in dts:
                _emit("package" if is_pkg_title else "flight", price, dt, "現金轉帳價")
                if pkg_match:
                    pkg_p = int(pkg_match.group(1).replace(",", ""))
                    if 2000 <= pkg_p <= 200000:
                        _emit("package", pkg_p, dt, "機+酒")
        if deals:
            return deals

    # Mode B: Date-first (⭐DATES 🔸機票$PRICE [🌺機+酒...$PKG_PRICE])
    if first_star != -1:
        chunks = re.split(r"⭐", main)[1:]
        for ch in chunks:
            # Dates appear before 🔸 or 🌺
            date_part = re.split(r"[🔸🌺]", ch, maxsplit=1)[0]
            dts = _parse_date_list_expr(date_part)
            if not dts:
                continue

            # Flight price (🔸)
            m_flight = re.search(r"🔸\s*(?:機票)?\s*\$?\s*(\d{1,2},?\d{3,4})", ch)
            if m_flight:
                fp = int(m_flight.group(1).replace(",", ""))
                if 1500 <= fp <= 200000:
                    for dt in dts:
                        _emit("flight", fp, dt, "現金轉帳價")

            # Package price (🌺機+酒)
            m_pkg = re.search(r"🌺\s*機\+酒[^$]{0,25}\$\s*(\d{1,2},?\d{3,4})", ch)
            if m_pkg:
                pp = int(m_pkg.group(1).replace(",", ""))
                if 2000 <= pp <= 200000:
                    for dt in dts:
                        _emit("package", pp, dt, "機+酒 雙人房" if "雙人房" in ch else "機+酒")

    return deals


def _dedupe_deals(deals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[tuple[Any, ...], dict[str, Any]] = {}
    for d in deals:
        key = (
            d["deal_type"],
            d["origin"],
            d["destination"],
            d["airline"],
            d["trip_days"],
            d["depart_date"],
            d["price_twd"],
            d["outbound_flight"],
        )
        if key not in seen:
            seen[key] = d
        else:
            # Keep whichever has seats_left populated
            if seen[key]["seats_left"] is None and d["seats_left"] is not None:
                seen[key] = d
    return list(seen.values())


def parse_post(post: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Parse a single LINE message dict.
    Returns (annotated_post, list_of_deal_dicts).
    """
    raw = post["raw_text"]
    text = _clean_text(raw)
    post_date = post["post_date"]

    if not is_deal_post(text):
        return {**post, "is_deal_post": False, "parse_status": "ignored", "parse_note": ""}, []

    checked_kg, carry_kg = _extract_baggage(text)
    shared = {
        "airline": _find_airline(text),
        "origin": _find_origin(text),
        "baggage_checked_kg": checked_kg,
        "baggage_carryon_kg": carry_kg,
        "tax_included": ("未稅" not in text),
        "meal_included": bool(re.search(r"含(?:機上)?餐|送機上餐", text)),
    }

    deals: list[dict[str, Any]] = []

    # 1. Bullet list summary (e.g., 🧧過年清倉票🧧)
    if len(re.findall(r"[•·●▪]\s*\d{1,2}/\d{1,2}", text)) >= 2:
        deals = _parse_bullet_summary(text, post_date, shared)

    # 2. Group tour cancellation post (團體現金一口價 / 團號 / 早鳥價)
    elif ("一口價" in text or "早鳥價" in text) and ("團號" in text or "團體現金" in text or "直售價" in text or "直客價" in text):
        deals = _parse_tour_post(text, post_date, shared)

    # 3. 馬上飛 flight post (💵 + 🗓)
    elif "💵" in text:
        deals = _parse_flynow_flight_post(text, post_date, shared)

    # 4. 台灣の日韓清艙機票 (Jerlun) single/multi-segment post
    else:
        # Handle accidental duplicate paste where footer appears twice
        footer_parts = text.split("請私--台灣清艙機票")
        working = footer_parts[0] if len(footer_parts) >= 2 else text
        # Split multi-route segments separated by 5+ ellipsis/dots (………)
        segments = [s.strip() for s in re.split(r"[…\.。]{5,}", working) if s.strip()]
        ctx: dict[str, Any] = {}
        for seg in segments:
            seg_deals = _parse_jerlun_segment(seg, post_date, shared, ctx)
            deals.extend(seg_deals)

    deals = _dedupe_deals(deals)

    if deals:
        annotated = {
            **post,
            "is_deal_post": True,
            "parse_status": "parsed",
            "parse_note": f"extracted {len(deals)} deals",
        }
    else:
        annotated = {
            **post,
            "is_deal_post": True,
            "parse_status": "needs_review",
            "parse_note": "無法自動解析出日期與價格，請於檢視區確認格式",
        }

    return annotated, deals
