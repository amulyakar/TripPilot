"""Text helpers shared by the travel agents.

Two jobs live here. `quick_parse` reads the one sentence the frontend composes
(docs/TRAVEL_CONTRACT.md section 2) with regular expressions, so a plan can be
labelled before any model runs and intake still works when the model is down.
The rest is formatting: money, times and dates are rendered the same way in
every claim, so a figure quoted in one task reads the same in the next.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")

_ROUTE = re.compile(
    r"\bfrom\s+(?P<origin>[^,]+?)\s+to\s+(?P<dest>[^,.]+?)"
    r"(?=\s*(?:,|\.|\bdepart|\bleav|\bon\b|\bfor\b|\bwith\b|$))",
    re.I,
)
_TRAVELLERS = re.compile(
    r"\b(?P<n>\d+|one|two|three|four|five|six|seven|eight|nine)\s+"
    r"(?:traveller|traveler|passenger|adult|person|people|guest)s?\b",
    re.I,
)
_BUDGET = re.compile(
    r"\bbudget\b[^0-9A-Za-z₹$€£]*(?:of|is)?\s*"
    r"(?:(?P<cur>[A-Za-z]{3})\b\s*|(?P<sym>[₹$€£])\s*)?"
    r"(?P<amt>\d[\d,]*(?:\.\d+)?)",
    re.I,
)
# The list ends at the end of the line, or where the `Style:` clause begins.
_INTERESTS = re.compile(r"\binterests?\s*:\s*(?P<items>[^\n]+?)(?=\s+style\s*:|\n|$)", re.I)

# The `Interests: a, b, c.` sentence alone (up to its full stop), so wording after it still counts.
_INTEREST_SENTENCE = re.compile(r"\binterests?\s*:[^\n]*?(?:\.(?=\s|$)|$)", re.I)

# The clause the trip form appends: ` Style: cheapest.` / `budget-friendly` / `luxury`.
_STYLE_CLAUSE = re.compile(
    r"\bstyle\s*:\s*(?P<style>cheapest|cheap|budget[- ]?friendly|balanced|luxury)\b", re.I
)
# Free wording, used only when there is no `Style:` clause. The first one in the text wins.
_STYLE_WORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "cheapest",
        re.compile(
            r"\b(?:cheapest|cheap(?:ly)?|lowest\s+(?:price|cost|fares?)|rock[- ]bottom|shoestring"
            r"|as\s+little\s+as\s+possible)\b",
            re.I,
        ),
    ),
    (
        "luxury",
        re.compile(
            r"\b(?:luxury|luxurious|lavish|five[- ]star|5[- ]star|splurge|high[- ]end|premium)\b",
            re.I,
        ),
    ),
    (
        "balanced",
        re.compile(
            r"\b(?:budget[- ]?friendly|balanced|mid[- ]range|good\s+value|value\s+for\s+money)\b",
            re.I,
        ),
    ),
)
_STYLE_BY_CLAUSE = {
    "cheapest": "cheapest",
    "cheap": "cheapest",
    "budgetfriendly": "balanced",
    "balanced": "balanced",
    "luxury": "luxury",
}

_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9,
}
_SYMBOL_CURRENCY = {"₹": "INR", "$": "USD", "€": "EUR", "£": "GBP"}

#: A currency amount inside free text. Used to keep model-written notes free of
#: prices: the model arranges days, it never states what anything costs.
PRICE_IN_TEXT = re.compile(
    r"(?:[₹$€£]\s?\d|\b(?:rs\.?|inr|usd|eur|gbp)\s?\d|"
    r"\d[\d,.]*\s?(?:rupees|inr|usd|eur|gbp|dollars|euros|pounds)\b)",
    re.I,
)


def parse_style(text: str) -> tuple[str | None, bool]:
    """`(style, explicit)` from a request sentence.

    `explicit` is True when the sentence carries the form's `Style:` clause, which always
    wins. Otherwise free wording ("the cheapest possible", "a luxury trip") is read, with
    the `Interests:` clause left out so an interest can never set the style. `(None, False)`
    when the request says nothing about it, which means `balanced`.
    """
    if not text:
        return None, False
    clause = _STYLE_CLAUSE.search(text)
    if clause:
        key = re.sub(r"[- ]", "", clause.group("style").lower())
        return _STYLE_BY_CLAUSE[key], True
    body = _INTEREST_SENTENCE.sub(" ", text)
    best: tuple[int, str] | None = None
    for style, pattern in _STYLE_WORDS:
        found = pattern.search(body)
        if found and (best is None or found.start() < best[0]):
            best = (found.start(), style)
    return (best[1], False) if best else (None, False)


def quick_parse(text: str) -> dict[str, Any]:
    """Read whatever the contract sentence says. Returns only fields it found."""
    found: dict[str, Any] = {}
    if not text:
        return found

    route = _ROUTE.search(text)
    if route:
        found["origin_city"] = route.group("origin").strip(" ,.")
        found["destination_city"] = route.group("dest").strip(" ,.")

    dates = _ISO_DATE.findall(text)
    if dates:
        found["depart_date"] = dates[0]
    if len(dates) > 1:
        found["return_date"] = dates[1]

    travellers = _TRAVELLERS.search(text)
    if travellers:
        raw = travellers.group("n").lower()
        found["travellers"] = _NUMBER_WORDS.get(raw) or int(raw)

    budget = _BUDGET.search(text)
    if budget:
        try:
            found["budget"] = float(budget.group("amt").replace(",", ""))
        except ValueError:
            pass
        currency = budget.group("cur") or _SYMBOL_CURRENCY.get(budget.group("sym") or "")
        if currency:
            found["currency"] = currency.upper()

    interests = _INTERESTS.search(text)
    if interests:
        items = re.split(r",|\band\b|;", interests.group("items"))
        cleaned = [i.strip(" .") for i in items if i.strip(" .")]
        if cleaned:
            found["interests"] = cleaned

    style, _explicit = parse_style(text)
    if style:
        found["style"] = style

    return found


# --- formatting ---------------------------------------------------------------


def number(value: float | int) -> int | float:
    """An int when the value is whole, else rounded to cents, for JSON output."""
    value = float(value)
    return int(value) if value.is_integer() else round(value, 2)


def plain_number(value: float | int) -> str:
    """A number with no thousands separator.

    Verification re-reads figures out of claim text with a plain-number
    pattern, so a calculated figure is quoted as `23000`, never `23,000`.
    """
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    value = float(value)
    return str(int(value)) if value.is_integer() else repr(value)


def money(value: float | int) -> str:
    value = float(value)
    return f"{value:,.0f}" if value.is_integer() else f"{value:,.2f}"


def amount(currency: str, value: float | int) -> str:
    return f"{currency} {money(value)}"


def hhmm(timestamp: str) -> str:
    """`2026-12-20T06:15` -> `06:15`. Falls back to the input if unparsable."""
    stamp = _parse_stamp(timestamp)
    return stamp.strftime("%H:%M") if stamp else str(timestamp)


def _parse_stamp(timestamp: Any) -> datetime | None:
    if not isinstance(timestamp, str) or len(timestamp) < 10:
        return None
    candidate = timestamp.strip().replace("Z", "")
    for cut in (candidate, candidate[:19], candidate[:16], candidate[:10]):
        try:
            return datetime.fromisoformat(cut)
        except ValueError:
            continue
    return None


def parse_stamp(timestamp: Any) -> datetime | None:
    """Parse a local ISO timestamp, ignoring any offset. None when unreadable."""
    return _parse_stamp(timestamp)


def fmt_date(iso: str) -> str:
    """`2026-12-20` -> `20 Dec 2026`."""
    try:
        d = date.fromisoformat(iso)
    except (TypeError, ValueError):
        return str(iso)
    return f"{d.day} {d:%b %Y}"


def fmt_duration(minutes: int | None) -> str:
    if not minutes:
        return ""
    hours, mins = divmod(int(minutes), 60)
    return f"{hours}h {mins:02d}m" if hours else f"{mins}m"


def stops_label(stops: int | None) -> str:
    if not stops:
        return "non-stop"
    return "1 stop" if stops == 1 else f"{stops} stops"


def clean(text: Any, limit: int = 120) -> str:
    """Collapse whitespace, drop control characters, and cap the length.

    Provider text (a venue name from OpenStreetMap, say) ends up inside a model
    prompt and inside Markdown, so a newline or a stray fence must not survive.
    """
    value = "".join(ch if ch.isprintable() else " " for ch in str(text or ""))
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) > limit:
        value = value[: limit - 1].rstrip() + "…"
    return value


def split_name(full_name: str) -> tuple[str, str]:
    """`Asha Rao` -> (`Asha`, `Rao`). One word becomes the given name."""
    parts = clean(full_name, 80).split(" ")
    parts = [p for p in parts if p]
    if not parts:
        return "Sandbox", "Traveller"
    if len(parts) == 1:
        return parts[0], "Traveller"
    return parts[0], " ".join(parts[1:])


def maps_search_url(name: str, city: str = "") -> str:
    """A browsable Google Maps search link, used only when a provider gave none."""
    from urllib.parse import quote_plus

    query = f"{name} {city}".strip()
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"


def osm_url(lat: float | None, lon: float | None) -> str | None:
    if lat is None or lon is None:
        return None
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=17/{lat}/{lon}"


def google_flights_url(origin: str, destination: str, day: str) -> str:
    from urllib.parse import quote

    query = quote(f"Flights from {origin} to {destination} on {day}")
    return f"https://www.google.com/travel/flights?q={query}"


def safe_md(text: Any, limit: int = 120) -> str:
    """`clean`, plus the characters that would let provider text act as Markdown.

    Venue and hotel names, and error messages, are written by strangers and end
    up in the final answer, which the web page and the PDF both render. Square
    brackets and angle brackets are what make a link, an image or a tag, so they
    become look-alikes; a pipe would break out of a table cell. This is applied
    to provider text only; the answer's own `[201]` citations are added after.
    """
    value = clean(text, limit)
    for old, new in (("[", "("), ("]", ")"), ("<", "‹"), (">", "›"), ("|", "/"), ("`", "'")):
        value = value.replace(old, new)
    return value
