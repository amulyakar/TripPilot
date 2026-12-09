"""The PDF report.

Rendered on demand from the stored trip (`trips`, `itineraries` and `bookings`),
not produced by an agent tool. That is deliberate: if a report only existed when
an agent happened to produce one, most trips would have none and any test for it
would be flaky.

It carries what a traveller wants to keep: the trip summary, the flights, the
hotel, the budget, the day-by-day plan with the weather, the bookings (with a
SANDBOX banner when no money moved), the written plan, the numbered sources and
the verification checks. It says nothing about how the plan was computed: no
steps, no models, no token counts, no cost, because none of that is stored.

The written plan is Markdown; it is rendered (headings, bullets, pipe tables,
bold/italic/code/links), never printed as raw `##` text.

Text is never allowed to crash the render. Helvetica covers everything cp1252
can encode, which is almost all Latin text including dashes, bullets and curly
quotes. Any other character (an arrow, the rupee sign, Devanagari) is drawn from
a system Unicode font when one is present, and substituted when none is. Only
the odd run is switched to that font, so ordinary text stays Helvetica and stays
machine-readable. If the full layout still cannot be built, a plain version with
just the written plan is returned.
"""

import io
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from agentflow.logging import get_logger

log = get_logger("agentflow.reports.pdf")

BASE_FONT = "Helvetica"
BASE_FONT_BOLD = "Helvetica-Bold"

PAGE_MARGIN = 38
CONTENT_WIDTH = A4[0] - 2 * PAGE_MARGIN

REPORT_TITLE = "TripPilot — Trip Report"

INK = colors.HexColor("#1f3b57")
GRID = colors.HexColor("#9fb3c8")
HEAD_FILL = colors.HexColor("#e8eef4")
LINK = "#1f5fbf"


# --- fonts -------------------------------------------------------------------

_WIN = "C:/Windows/Fonts/"
_DEJAVU = "/usr/share/fonts/truetype/dejavu/"

# (regular, bold, italic, bold-italic, subfont index) in order of preference.
# The first one found is the primary Unicode font; the rest are consulted, in
# order, for any character the earlier ones lack. At most _MAX_FONTS are loaded.
_FONT_CANDIDATES: tuple[tuple[str, str | None, str | None, str | None, int], ...] = (
    (_WIN + "arialuni.ttf", None, None, None, 0),
    (_WIN + "arial.ttf", _WIN + "arialbd.ttf", _WIN + "ariali.ttf", _WIN + "arialbi.ttf", 0),
    (
        _DEJAVU + "DejaVuSans.ttf",
        _DEJAVU + "DejaVuSans-Bold.ttf",
        _DEJAVU + "DejaVuSans-Oblique.ttf",
        _DEJAVU + "DejaVuSans-BoldOblique.ttf",
        0,
    ),
    (
        _WIN + "DejaVuSans.ttf",
        _WIN + "DejaVuSans-Bold.ttf",
        _WIN + "DejaVuSans-Oblique.ttf",
        _WIN + "DejaVuSans-BoldOblique.ttf",
        0,
    ),
    (_WIN + "Nirmala.ttc", None, None, None, 0),  # Devanagari and other Indic scripts
    (_WIN + "malgun.ttf", _WIN + "malgunbd.ttf", None, None, 0),  # Hangul and CJK
    ("/Library/Fonts/Arial Unicode.ttf", None, None, None, 0),
    ("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf", None, None, None, 0),
)
_MAX_FONTS = 4

_FONT_CHAIN: list[str] | None = None  # registered font names, primary first

#: Typographic characters with a plain-text stand-in, used only when no Unicode
#: font has them. Without this the arrow in "Delhi → Goa" would print "?".
_TRANSLITERATE = {
    "\u2192": "->",
    "\u2190": "<-",
    "\u2191": "^",
    "\u2193": "v",
    "\u20b9": "Rs ",
    "\u2265": ">=",
    "\u2264": "<=",
    "\u2011": "-",  # non-breaking hyphen
    "\u202f": " ",  # narrow no-break space
    "\u2009": " ",  # thin space
}


def _register_font_chain() -> list[str]:
    """Register the available Unicode fonts once; return their names."""
    global _FONT_CHAIN
    if _FONT_CHAIN is not None:
        return _FONT_CHAIN
    chain: list[str] = []
    for regular, bold, italic, bold_italic, index in _FONT_CANDIDATES:
        if len(chain) >= _MAX_FONTS:
            break
        try:
            if not Path(regular).exists():
                continue
            name = f"AFUnicode{len(chain) + 1}"
            pdfmetrics.registerFont(TTFont(name, regular, subfontIndex=index))
            variants = {"B": name, "I": name, "BI": name}
            for suffix, path in (("B", bold), ("I", italic), ("BI", bold_italic)):
                if path and Path(path).exists():
                    try:
                        pdfmetrics.registerFont(TTFont(f"{name}-{suffix}", path))
                        variants[suffix] = f"{name}-{suffix}"
                    except Exception:
                        pass
            # Without a family, a `<b>` around a run set in this font raises.
            pdfmetrics.registerFontFamily(
                name,
                normal=name,
                bold=variants["B"],
                italic=variants["I"],
                boldItalic=variants["BI"],
            )
            chain.append(name)
        except Exception:
            continue
    _FONT_CHAIN = chain
    return chain


@lru_cache(maxsize=8192)
def _has_glyph(font_name: str, char: str) -> bool:
    try:
        return ord(char) in pdfmetrics.getFont(font_name).face.charToGlyph
    except Exception:
        return False


def _is_winansi(char: str) -> bool:
    try:
        char.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _safe(value: Any) -> str:
    """Escape for reportlab's mini-markup and keep it renderable.

    Never raises, whatever the input. Characters outside cp1252 are wrapped in a
    `<font>` for a Unicode font that has them; if none does, or none exists, they
    are transliterated or replaced with "?".
    """
    text = _CONTROL.sub("", str(value if value is not None else ""))
    text = escape(text)
    # Loaded on the first character Helvetica cannot draw, so a report that is
    # all ordinary Latin text never pays for parsing the system fonts.
    chain: list[str] | None = None

    out: list[str] = []
    run_font: str | None = None
    run: list[str] = []

    def close_run() -> None:
        nonlocal run_font, run
        if run:
            out.append(f'<font name="{run_font}">{"".join(run)}</font>')
        run_font, run = None, []

    for char in text:
        if char == "\n":
            close_run()
            out.append("<br/>")
            continue
        if _is_winansi(char):
            close_run()
            out.append(char)
            continue
        if chain is None:
            chain = _register_font_chain()
        font = next((name for name in chain if _has_glyph(name, char)), None)
        if font is None:
            close_run()
            out.append(_TRANSLITERATE.get(char, "?"))
            continue
        if font != run_font:
            close_run()
            run_font = font
        run.append(char)
    close_run()
    return "".join(out)


def _link(url: str, label: str | None = None) -> str:
    """A clickable link, or plain escaped text when the URL is not http(s)."""
    url = (url or "").strip()
    shown = _safe(label if label is not None else url)
    if not re.match(r"https?://", url, re.I):
        return shown
    href = url.replace("&", "&amp;").replace("<", "%3C").replace(">", "%3E")
    href = href.replace('"', "%22").replace("'", "%27")
    return f'<a href="{href}" color="{LINK}">{shown}</a>'


# --- styles and small building blocks ----------------------------------------

def _styles() -> dict[str, ParagraphStyle]:
    sheet = getSampleStyleSheet()
    body = sheet["BodyText"]
    return {
        "title": ParagraphStyle(
            "AFTitle",
            parent=sheet["Title"],
            alignment=TA_CENTER,
            fontSize=19,
            leading=23,
            spaceAfter=16,
            textColor=INK,
        ),
        "heading": ParagraphStyle(
            "AFHeading",
            parent=sheet["Heading2"],
            fontSize=13,
            leading=17,
            spaceBefore=14,
            spaceAfter=6,
            textColor=INK,
            keepWithNext=1,
        ),
        "subheading": ParagraphStyle(
            "AFSubheading",
            parent=sheet["Heading3"],
            fontSize=10.5,
            leading=14,
            spaceBefore=9,
            spaceAfter=3,
            textColor=INK,
            keepWithNext=1,
        ),
        "body": ParagraphStyle("AFBody", parent=body, fontSize=9.5, leading=13.5),
        "small": ParagraphStyle("AFSmall", parent=body, fontSize=8, leading=11),
        "warn": ParagraphStyle(
            "AFWarn",
            parent=body,
            fontSize=9,
            leading=12.5,
            textColor=colors.HexColor("#8a4b00"),
        ),
        "cell": ParagraphStyle("AFCell", parent=body, fontSize=8, leading=10.5),
        "cell_bold": ParagraphStyle(
            "AFCellBold", parent=body, fontSize=8, leading=10.5, fontName=BASE_FONT_BOLD
        ),
        "cell_right": ParagraphStyle(
            "AFCellRight", parent=body, fontSize=8, leading=10.5, alignment=TA_RIGHT
        ),
        "cell_right_bold": ParagraphStyle(
            "AFCellRightBold",
            parent=body,
            fontSize=8,
            leading=10.5,
            alignment=TA_RIGHT,
            fontName=BASE_FONT_BOLD,
        ),
        "bullet": ParagraphStyle(
            "AFBullet",
            parent=body,
            fontSize=9.5,
            leading=13.5,
            leftIndent=16,
            bulletIndent=5,
            spaceAfter=1.5,
        ),
        "md1": ParagraphStyle(
            "AFMd1",
            parent=sheet["Heading1"],
            fontSize=14,
            leading=18,
            spaceBefore=6,
            spaceAfter=6,
            textColor=INK,
            keepWithNext=1,
        ),
        "md2": ParagraphStyle(
            "AFMd2",
            parent=sheet["Heading2"],
            fontSize=11.5,
            leading=15,
            spaceBefore=10,
            spaceAfter=4,
            textColor=INK,
            keepWithNext=1,
        ),
        "md3": ParagraphStyle(
            "AFMd3",
            parent=sheet["Heading3"],
            fontSize=10,
            leading=13.5,
            spaceBefore=8,
            spaceAfter=3,
            textColor=INK,
            keepWithNext=1,
        ),
        "md4": ParagraphStyle(
            "AFMd4",
            parent=body,
            fontSize=9.5,
            leading=13,
            spaceBefore=6,
            spaceAfter=2,
            fontName=BASE_FONT_BOLD,
            keepWithNext=1,
        ),
        "code": ParagraphStyle(
            "AFCode",
            parent=body,
            fontName="Courier",
            fontSize=8,
            leading=10.5,
            backColor=colors.HexColor("#f3f5f7"),
            leftIndent=6,
            rightIndent=6,
            spaceBefore=3,
            spaceAfter=3,
        ),
        "badge": ParagraphStyle(
            "AFBadge",
            parent=body,
            fontName=BASE_FONT_BOLD,
            fontSize=9.5,
            leading=13,
            textColor=colors.HexColor("#6b3d00"),
        ),
    }


def _para(text: Any, style: ParagraphStyle) -> Paragraph:
    """A paragraph of untrusted text. Everything is escaped."""
    return _rendered(_safe(text), style)


def _rich(template: str, **values: Any) -> str:
    """Build reportlab markup, escaping every interpolated value.

    Markup and content have to be escaped separately. Escaping the finished
    string turns the `<b>` tags the caller deliberately wrote into visible
    `< b >` text, so every header label in the report would print its own tags.
    """
    return template.format(**{key: _safe(value) for key, value in values.items()})


def _rendered(markup: str, style: ParagraphStyle) -> Paragraph:
    """A paragraph of already-escaped markup."""
    return Paragraph(markup or "&nbsp;", style)


def _grid_style(*, header: bool = True, zebra: bool = False) -> TableStyle:
    commands: list[tuple] = [
        ("GRID", (0, 0), (-1, -1), 0.4, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]
    if header:
        commands.append(("BACKGROUND", (0, 0), (-1, 0), HEAD_FILL))
    if zebra:
        commands.append(
            (
                "ROWBACKGROUNDS",
                (0, 1 if header else 0),
                (-1, -1),
                [colors.white, colors.HexColor("#f5f8fb")],
            )
        )
    return TableStyle(commands)


#: A single cell this long would be taller than a page and make the layout
#: engine raise, so cell text is truncated rather than allowed to.
_MAX_CELL_CHARS = 1500


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_CELL_CHARS else text[:_MAX_CELL_CHARS] + "…"


def _cell(content: Any, style: ParagraphStyle) -> Any:
    if hasattr(content, "wrap"):  # already a flowable
        return content
    return _para(_clip(str(content if content is not None else "")), style)


def _grid(
    rows: list[list[Any]],
    widths: list[float],
    styles: dict[str, ParagraphStyle],
    *,
    header: bool = True,
    right: tuple[int, ...] = (),
    zebra: bool = False,
    label_col: bool = False,
    fill: bool = True,
) -> Table:
    """A bordered table whose cells are paragraphs (so text wraps and escapes).

    A cell may be a string (escaped for you) or a ready-made flowable. Column
    widths are proportions: with `fill` the table spans the page, otherwise it
    keeps the widths given (shrunk only if they would overflow).
    """
    built: list[list[Any]] = []
    for r, row in enumerate(rows):
        out: list[Any] = []
        for c, content in enumerate(row):
            is_head = header and r == 0
            bold = is_head or (label_col and c == 0)
            if c in right:
                style = styles["cell_right_bold" if bold else "cell_right"]
            else:
                style = styles["cell_bold" if bold else "cell"]
            out.append(_cell(content, style))
        built.append(out)
    if fill or sum(widths) > CONTENT_WIDTH:
        scale = CONTENT_WIDTH / sum(widths)
    else:
        scale = 1
    table = Table(
        built,
        colWidths=[w * scale for w in widths],
        repeatRows=1 if header else 0,
        hAlign="LEFT",
    )
    table.setStyle(_grid_style(header=header, zebra=zebra))
    if label_col:
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), HEAD_FILL)]))
    return table


def _kv_table(pairs: list[tuple[str, Any]], styles: dict[str, ParagraphStyle]) -> Table:
    """Two-column label/value table."""
    return _grid(
        [[label, value] for label, value in pairs],
        [130, CONTENT_WIDTH - 130],
        styles,
        header=False,
        label_col=True,
    )


# --- formatting helpers ------------------------------------------------------

def _money(amount: Any, currency: str | None = None) -> str:
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return "-"
    text = f"{value:,.0f}" if abs(value - round(value)) < 0.005 else f"{value:,.2f}"
    return f"{currency} {text}".strip() if currency else text


def _fmt_when(value: Any) -> str:
    """'2026-12-20T06:15' -> '20 Dec 2026, 06:15'; anything unparseable is kept as is."""
    text = str(value or "").strip()
    if not text:
        return "-"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return text
    if "T" in text or " " in text:
        return parsed.strftime("%d %b %Y, %H:%M")
    return parsed.strftime("%d %b %Y")


def _fmt_duration(minutes: Any) -> str:
    try:
        total = int(minutes)
    except (TypeError, ValueError):
        return "-"
    hours, mins = divmod(total, 60)
    return f"{hours}h {mins:02d}m" if hours else f"{mins}m"


def _stops(value: Any) -> str:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return "-"
    return "Non-stop" if n == 0 else f"{n} stop{'s' if n != 1 else ''}"


def _plural(n: Any, word: str) -> str:
    try:
        count = int(n)
    except (TypeError, ValueError):
        return f"{n} {word}s"
    return f"{count} {word}{'' if count == 1 else 's'}"


def _degrees(value: Any) -> str:
    return f"{value:.0f}°C" if isinstance(value, (int, float)) else "-"


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


# --- inline and block Markdown -----------------------------------------------

_INLINE = re.compile(
    r"\*\*(?=\S)(?P<bold>.+?)(?<=\S)\*\*"
    r"|`(?P<code>[^`\n]+)`"
    r"|\[(?P<label>[^\]\n]+)\]\((?P<url>https?://[^)\s]+)\)"
    r"|(?<![\w*])\*(?=\S)(?P<italic>[^*\n]*?\S)\*(?![\w*])"
    # `_italic_` is what the response agent writes. The word-boundary guards keep
    # snake_case identifiers (research_agent, ord_0000x) from being italicised.
    r"|(?<![\w_])_(?=\S)(?P<uitalic>[^_\n]*?\S)_(?![\w_])"
)


def _inline_md(raw: str) -> str:
    """Markdown inline syntax to reportlab markup, escaping every piece of text.

    Citations such as `[201]` are left alone: a link needs a `(http...)` part.
    """
    out: list[str] = []
    pos = 0
    for match in _INLINE.finditer(raw):
        out.append(_safe(raw[pos : match.start()]))
        if match.group("bold") is not None:
            out.append(f"<b>{_inline_md(match.group('bold'))}</b>")
        elif match.group("code") is not None:
            out.append(f'<font face="Courier">{_safe(match.group("code"))}</font>')
        elif match.group("url") is not None:
            out.append(_link(match.group("url"), match.group("label")))
        else:
            inner = match.group("italic") or match.group("uitalic")
            out.append(f"<i>{_inline_md(inner)}</i>")
        pos = match.end()
    out.append(_safe(raw[pos:]))
    return "".join(out)


_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_LIST_ITEM = re.compile(r"^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _split_row(line: str) -> list[str]:
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", inner)]


def _markdown_table(lines: list[str], styles: dict[str, ParagraphStyle]) -> Table:
    rows = [_split_row(line) for line in lines]
    has_header = len(rows) > 1 and bool(_TABLE_SEPARATOR.match(lines[1]))
    alignments: list[str] = []
    if has_header:
        for cell in _split_row(lines[1]):
            if cell.endswith(":") and not cell.startswith(":"):
                alignments.append("right")
            elif cell.startswith(":") and cell.endswith(":"):
                alignments.append("center")
            else:
                alignments.append("left")
        rows = [rows[0]] + rows[2:]
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]

    # Column widths follow content length, bounded so no column is squeezed to a
    # sliver or hogs the page.
    weights = [min(max(max(len(r[c]) for r in rows), 6), 48) ** 0.8 for c in range(width)]
    total = sum(weights)
    col_widths = [max(34.0, CONTENT_WIDTH * w / total) for w in weights]
    scale = CONTENT_WIDTH / sum(col_widths)
    col_widths = [w * scale for w in col_widths]

    cells: list[list[Any]] = []
    for r, row in enumerate(rows):
        built = []
        for c, text in enumerate(row):
            is_head = has_header and r == 0
            align = alignments[c] if c < len(alignments) else "left"
            base = styles["cell_bold" if is_head else "cell"]
            if align != "left":
                base = ParagraphStyle(
                    f"{base.name}_{align}",
                    parent=base,
                    alignment=TA_RIGHT if align == "right" else TA_CENTER,
                )
            built.append(_rendered(_inline_md(_clip(text)), base))
        cells.append(built)
    table = Table(
        cells, colWidths=col_widths, repeatRows=1 if has_header else 0, hAlign="LEFT"
    )
    table.setStyle(_grid_style(header=has_header, zebra=has_header))
    return table


def _markdown(text: str, styles: dict[str, ParagraphStyle]) -> list[Any]:
    """Render Markdown to flowables.

    Supports ATX headings, paragraphs, bullet and numbered lists (nested by
    indent), pipe tables, fenced code, horizontal rules and inline bold, italic,
    code and links. That is everything the response agent emits; anything else
    degrades to a plain paragraph rather than failing.
    """
    lines = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    flow: list[Any] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            flow.append(_rendered(_inline_md(" ".join(paragraph)), styles["body"]))
            flow.append(Spacer(1, 3))
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            flush()
            block: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1  # closing fence (or end of input)
            flow.append(_rendered(_safe("\n".join(block)), styles["code"]))
            continue

        if not stripped:
            flush()
            i += 1
            continue

        heading = _HEADING.match(stripped)
        if heading:
            flush()
            level = min(len(heading.group(1)), 4)
            flow.append(_rendered(_inline_md(heading.group(2)), styles[f"md{level}"]))
            i += 1
            continue

        if _RULE.match(stripped):
            flush()
            flow.append(
                HRFlowable(width="100%", thickness=0.5, color=GRID, spaceBefore=4, spaceAfter=4)
            )
            i += 1
            continue

        if stripped.startswith("|") and stripped.count("|") >= 2:
            flush()
            block = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i])
                i += 1
            flow.append(_markdown_table(block, styles))
            flow.append(Spacer(1, 6))
            continue

        item = _LIST_ITEM.match(line)
        if item:
            flush()
            indent = len(item.group(1).replace("\t", "    "))
            level = min(indent // 2, 4)
            marker = item.group(2)
            bullet = "•" if marker in "-*+" else marker
            style = ParagraphStyle(
                f"AFBullet{level}",
                parent=styles["bullet"],
                leftIndent=16 + 14 * level,
                bulletIndent=5 + 14 * level,
            )
            flow.append(
                Paragraph(_inline_md(item.group(3)) or "&nbsp;", style, bulletText=bullet)
            )
            i += 1
            continue

        paragraph.append(stripped)
        i += 1

    flush()
    return flow


# --- travel sections ---------------------------------------------------------

def _trip_summary(trip: dict, budget: dict, styles: dict) -> list[Any]:
    currency = trip.get("currency") or budget.get("currency")
    origin = trip.get("origin_city") or "?"
    destination = trip.get("destination_city") or "?"
    if trip.get("origin_iata"):
        origin = f"{origin} ({trip['origin_iata']})"
    if trip.get("destination_iata"):
        destination = f"{destination} ({trip['destination_iata']})"
    when = f"{_fmt_when(trip.get('depart_date'))}  to  {_fmt_when(trip.get('return_date'))}"
    if trip.get("nights") is not None:
        when += f"  ({_plural(trip['nights'], 'night')})"
    pairs: list[tuple[str, Any]] = [
        ("Route", f"{origin} → {destination}"),
        ("Dates", when),
        ("Travellers", str(trip["travellers"]) if trip.get("travellers") is not None else "-"),
        (
            "Total budget",
            _money(
                trip["budget"] if trip.get("budget") is not None else budget.get("total_budget"),
                currency,
            ),
        ),
    ]
    if trip.get("interests"):
        pairs.append(("Interests", ", ".join(str(i) for i in trip["interests"])))
    return [_kv_table(pairs, styles)]


def _flight_table(flight: dict, budget: dict, trip: dict, styles: dict) -> list[Any]:
    rows: list[list[Any]] = [
        ["Leg", "Route", "Departs", "Arrives", "Flight", "Stops", "Duration", "Price pp"]
    ]
    for label, key in (("Outbound", "outbound"), ("Return", "inbound")):
        leg = _as_dict(flight.get(key))
        if not leg:
            continue
        rows.append(
            [
                label,
                f"{leg.get('origin', '?')} → {leg.get('destination', '?')}",
                _fmt_when(leg.get("departure_time")),
                _fmt_when(leg.get("arrival_time")),
                f"{leg.get('airline', '')} {leg.get('flight_number', '')}".strip() or "-",
                _stops(leg.get("stops")),
                _fmt_duration(leg.get("duration_minutes")),
                _money(leg.get("price"), leg.get("currency")),
            ]
        )
    if len(rows) == 1:
        return [_para("No flight legs were recorded.", styles["body"])]
    note = "Fares are per person, as listed when the search ran, and can change."
    if budget.get("flights") is not None:
        who = f" for {_plural(trip['travellers'], 'traveller')}" if trip.get("travellers") else ""
        note = f"Total flights{who}: {_money(budget['flights'], budget.get('currency'))}. " + note
    return [
        _grid(rows, [48, 62, 72, 72, 82, 46, 46, 60], styles, right=(7,)),
        Spacer(1, 3),
        _para(note, styles["small"]),
    ]


def _hotel_block(hotel: dict, trip: dict, budget: dict, styles: dict) -> list[Any]:
    quality = []
    if hotel.get("stars"):
        quality.append(f"{hotel['stars']:g} stars")
    if hotel.get("rating"):
        quality.append(f"guest rating {hotel['rating']}/10")
    pairs: list[tuple[str, Any]] = [("Hotel", hotel.get("name") or "-")]
    if hotel.get("address"):
        pairs.append(("Address", hotel["address"]))
    if quality:
        pairs.append(("Rating", ", ".join(quality)))
    if hotel.get("room_name"):
        pairs.append(("Room", hotel["room_name"]))
    if hotel.get("board"):
        pairs.append(("Board", hotel["board"]))
    if trip.get("depart_date") and trip.get("return_date"):
        pairs.append(
            ("Stay", f"{_fmt_when(trip['depart_date'])}  to  {_fmt_when(trip['return_date'])}")
        )
    if hotel.get("refundable") is not None:
        pairs.append(("Cancellation", "Refundable" if hotel["refundable"] else "Non-refundable"))
    price = _money(hotel.get("total_price"), hotel.get("currency") or budget.get("currency"))
    if hotel.get("rooms"):
        price += f"  ({_plural(hotel['rooms'], 'room')})"
    pairs.append(("Total price", price))

    out: list[Any] = [_kv_table(pairs, styles)]
    if hotel.get("map_url"):
        out += [Spacer(1, 3), _rendered(f"Map: {_link(hotel['map_url'])}", styles["small"])]
    return out


def _budget_table(budget: dict, styles: dict) -> list[Any]:
    currency = budget.get("currency")
    within = budget.get("within_budget")
    try:
        remaining = float(budget.get("remaining"))
    except (TypeError, ValueError):
        remaining = None

    rows: list[list[Any]] = [
        ["Item", "Amount"],
        ["Total budget", _money(budget.get("total_budget"), currency)],
        ["Flights (all travellers)", _money(budget.get("flights"), currency)],
        ["Hotel", _money(budget.get("hotel"), currency)],
        ["Spent on flights and hotel", _money(budget.get("spent"), currency)],
    ]
    if remaining is not None and remaining < 0:
        rows.append(["Over budget by", _money(abs(remaining), currency)])
    else:
        rows.append(["Remaining", _money(remaining, currency)])
    if budget.get("daily_allowance") is not None:
        rows.append(
            [
                "Left per day for food, local transport and activities",
                _money(budget["daily_allowance"], currency),
            ]
        )

    out: list[Any] = [_grid(rows, [330, 140], styles, right=(1,))]
    if within is True:
        out += [Spacer(1, 3), _para("Within budget.", styles["small"])]
    elif within is False:
        out += [
            Spacer(1, 3),
            _para("Over budget: nothing is booked when the plan exceeds the budget.", styles["small"]),
        ]
    return out


def _weather_table(weather: list[dict], styles: dict) -> list[Any]:
    rows: list[list[Any]] = [["Date", "High", "Low", "Rain chance", "Basis"]]
    for day in weather:
        rain = day.get("precipitation_probability")
        rows.append(
            [
                _fmt_when(day.get("date")),
                _degrees(day.get("temp_max_c")),
                _degrees(day.get("temp_min_c")),
                f"{rain}%" if rain is not None else "-",
                "Forecast" if day.get("is_forecast", True) else "Typical (last year)",
            ]
        )
    return [_grid(rows, [100, 60, 60, 80, 120], styles, zebra=True)]


_SLOT_LABEL = {"morning": "Morning", "afternoon": "Afternoon", "evening": "Evening", "transit": "Travel"}
_KIND_LABEL = {"flight": "Flight", "hotel": "Stay", "sight": "Sight", "food": "Food", "free": "Free time"}


def _day_plan(days: list[dict], styles: dict) -> list[Any]:
    out: list[Any] = []
    for day in days:
        weather = _as_dict(day.get("weather"))
        head = f"Day {day.get('day', '?')} — {_fmt_when(day.get('date'))}"
        if day.get("title"):
            head += f" — {day['title']}"
        parts: list[Any] = [_para(head, styles["subheading"])]
        if isinstance(weather.get("temp_max_c"), (int, float)):
            line = f"Weather: {_degrees(weather['temp_max_c'])} / {_degrees(weather.get('temp_min_c'))}"
            if weather.get("precipitation_probability") is not None:
                line += f", {weather['precipitation_probability']}% chance of rain"
            if not weather.get("is_forecast", True):
                line += " (typical for the date, not a live forecast)"
            parts += [_para(line, styles["small"]), Spacer(1, 2)]

        rows: list[list[Any]] = [["When", "Activity", "Notes"]]
        for raw in day.get("items") or []:
            item = _as_dict(raw)
            place = _as_dict(item.get("place"))
            when = _SLOT_LABEL.get(str(item.get("slot")), str(item.get("slot") or "-").title())
            activity = f"<b>{_safe(item.get('title', ''))}</b>"
            kind = _KIND_LABEL.get(str(item.get("kind")))
            if kind:
                activity = f"{_safe(kind)}: {activity}"
            if place.get("address"):
                activity += f"<br/>{_safe(place['address'])}"
            notes = _safe(item.get("note", ""))
            if place.get("map_url"):
                notes += (" " if notes else "") + _link(place["map_url"], "map")
            rows.append(
                [when, _rendered(activity, styles["cell"]), _rendered(notes, styles["cell"])]
            )
        if len(rows) > 1:
            parts.append(_grid(rows, [62, 215, 190], styles))
        else:
            parts.append(_para("Nothing planned for this day.", styles["small"]))
        out.append(KeepTogether(parts))
    return out




# --- bookings ----------------------------------------------------------------

_BOOKING_STATUS = {
    "confirmed": "Confirmed",
    "pending": "Started, outcome not recorded",
    "failed": "Failed",
    "cancelled": "Cancelled",
}

_OUTCOME_LABEL = {
    "booked": "Booked",
    "partial": "Partly booked",
    "skipped": "Not booked",
    "failed": "Failed",
}


def _sandbox_banner(sandbox: Any, styles: dict) -> Table:
    if sandbox is True:
        text = (
            "SANDBOX BOOKING — test records only. No money moved and no real "
            "ticket or room exists."
        )
        fill = colors.HexColor("#fff3d6")
    elif sandbox is False:
        text = "LIVE BOOKING — real money may have moved. Check the provider confirmations."
        fill = colors.HexColor("#fde2e2")
    else:
        text = "Booking mode was not recorded for this trip."
        fill = colors.HexColor("#eceff3")
    banner = Table([[_para(text, styles["badge"])]], colWidths=[CONTENT_WIDTH], hAlign="LEFT")
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), fill),
                ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#c9a23a")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return banner


def _failed_attempts(row: dict, styles: dict) -> list[Any]:
    """What was tried before this booking ended as it did (the booking history)."""
    out: list[Any] = []
    attempts = [a for a in row.get("attempts") or [] if isinstance(a, dict)]
    for attempt in attempts:
        if attempt.get("outcome") == "ok":
            continue
        out.append(
            _para(
                f"An offer could not be booked: {attempt.get('message') or 'no reason given'}",
                styles["small"],
            )
        )
    return out


def _flight_booking(row: dict, styles: dict) -> list[Any]:
    reference = _as_dict(row.get("reference"))
    price = _as_dict(row.get("price"))
    pairs: list[tuple[str, Any]] = [
        ("Status", _BOOKING_STATUS.get(str(row.get("status")), row.get("status", "-")))
    ]
    if row.get("provider"):
        pairs.append(("Provider", row["provider"]))
    if reference.get("code"):
        pairs.append(("Booking reference", reference["code"]))
    if reference.get("provider_order_id"):
        pairs.append(("Order id", reference["provider_order_id"]))
    if price.get("amount") is not None:
        pairs.append(("Amount", _money(price["amount"], price.get("currency"))))
    names = [
        f"{p.get('given_name', '')} {p.get('family_name', '')}".strip()
        for p in row.get("travellers") or []
        if isinstance(p, dict)
    ]
    if names:
        pairs.append(("Passengers", ", ".join(names)))
    out: list[Any] = [_kv_table(pairs, styles)]

    slices = [s for s in _as_dict(row.get("flight")).get("slices") or [] if isinstance(s, dict)]
    if slices:
        rows: list[list[Any]] = [["Route", "Departs", "Arrives", "Carrier", "Flight", "Duration"]]
        for s in slices:
            rows.append(
                [
                    f"{s.get('origin', '?')} → {s.get('destination', '?')}",
                    _fmt_when(s.get("departing_at")),
                    _fmt_when(s.get("arriving_at")),
                    s.get("carrier", "-"),
                    s.get("flight_number", "-"),
                    _fmt_duration(s.get("duration_minutes")),
                ]
            )
        out += [Spacer(1, 4), _grid(rows, [62, 90, 90, 100, 60, 60], styles)]
    out += _failed_attempts(row, styles)
    if row.get("source_url"):
        out.append(_rendered(f"Provider record: {_link(row['source_url'])}", styles["small"]))
    return out


def _hotel_booking(row: dict, styles: dict) -> list[Any]:
    reference = _as_dict(row.get("reference"))
    hotel = _as_dict(row.get("hotel"))
    price = _as_dict(row.get("price"))
    pairs: list[tuple[str, Any]] = [
        ("Status", _BOOKING_STATUS.get(str(row.get("status")), row.get("status", "-")))
    ]
    if row.get("provider"):
        pairs.append(("Provider", row["provider"]))
    if hotel.get("name"):
        pairs.append(("Hotel", hotel["name"]))
    if reference.get("confirmation_code"):
        pairs.append(("Confirmation code", reference["confirmation_code"]))
    if reference.get("code"):
        pairs.append(("Booking id", reference["code"]))
    if hotel.get("checkin") or hotel.get("checkout"):
        pairs.append(
            ("Stay", f"{_fmt_when(hotel.get('checkin'))}  to  {_fmt_when(hotel.get('checkout'))}")
        )
    if price.get("amount") is not None:
        pairs.append(("Amount", _money(price["amount"], price.get("currency"))))
    out: list[Any] = [_kv_table(pairs, styles)]
    out += _failed_attempts(row, styles)
    if row.get("source_url"):
        out.append(_rendered(f"Provider record: {_link(row['source_url'])}", styles["small"]))
    return out


def _booking_section(trip: dict, bookings: list[dict], styles: dict) -> list[Any]:
    stored = _as_dict(trip.get("booking"))
    rows = {str(b.get("kind")): b for b in bookings if isinstance(b, dict)}
    if stored.get("status") in ("pending", "booking"):
        # Review before booking: nothing is booked yet, so there is nothing to caveat.
        text = (
            "Booking is in progress. Open the trip to see the confirmation."
            if stored["status"] == "booking"
            else "Not booked yet. Review the plan, then book it when you are happy."
        )
        return [_para(text, styles["body"])]
    sandbox = stored.get("sandbox")
    if sandbox is None and rows:
        sandbox = all(b.get("sandbox", True) is not False for b in rows.values())

    out: list[Any] = [_sandbox_banner(sandbox, styles), Spacer(1, 6)]
    outcome = stored.get("status")
    if outcome:
        out.append(
            _rendered(
                _rich("<b>Overall:</b> {s}", s=_OUTCOME_LABEL.get(str(outcome), outcome)),
                styles["body"],
            )
        )

    legs = _as_dict(stored.get("legs"))
    for kind, title, render, empty in (
        ("flight", "Flight booking", _flight_booking, "No flight was booked."),
        ("hotel", "Hotel booking", _hotel_booking, "No hotel was booked."),
    ):
        out.append(_para(title, styles["subheading"]))
        row = rows.get(kind)
        if row:
            out += render(row, styles)
            continue
        out.append(_para(empty, styles["body"]))
        reason = _as_dict(legs.get(kind)).get("message")
        if reason:  # why the booking step skipped or failed this leg
            out.append(_para(reason, styles["small"]))

    for note in stored.get("notes") or []:
        out.append(_para(f"Note: {note}", styles["small"]))
    return out


# --- the report --------------------------------------------------------------

def _footer(canvas: Any, doc: Any) -> None:
    canvas.saveState()
    canvas.setFont(BASE_FONT, 7.5)
    canvas.setFillColor(colors.HexColor("#6b7a8a"))
    canvas.drawString(PAGE_MARGIN, 20, "TripPilot - Trip Report")
    canvas.drawRightString(A4[0] - PAGE_MARGIN, 20, f"Page {doc.page}")
    canvas.restoreState()


def _request_fields(trip: dict) -> dict:
    """The stored request in the flat shape the summary table reads."""
    request = _as_dict(trip.get("request"))
    origin, destination = _as_dict(request.get("origin")), _as_dict(request.get("destination"))
    budget = _as_dict(request.get("budget"))
    return {
        "origin_city": origin.get("city"),
        "origin_iata": origin.get("iata"),
        "destination_city": destination.get("city"),
        "destination_iata": destination.get("iata"),
        "depart_date": request.get("depart_date"),
        "return_date": request.get("return_date"),
        "nights": request.get("nights"),
        "travellers": request.get("travellers"),
        "budget": budget.get("amount"),
        "currency": budget.get("currency"),
        "interests": request.get("interests") or [],
    }


def _verification_section(trip: dict, styles: dict) -> list[Any]:
    verification = _as_dict(trip.get("verification"))
    checks = [c for c in verification.get("checks") or [] if isinstance(c, dict)]
    if not verification:
        return [
            _para(
                "No verification result was stored for this trip, so its figures were not "
                "independently checked.",
                styles["body"],
            )
        ]
    out: list[Any] = []
    if checks:
        rows: list[list[Any]] = [["Check", "Result"]]
        for check in checks:
            rows.append(
                [
                    check.get("label") or check.get("key") or "-",
                    "Passed" if check.get("passed") else "Failed",
                ]
            )
        out.append(_grid(rows, [380, 90], styles, zebra=True))
    if verification.get("review"):
        out += [Spacer(1, 3), _para(verification["review"], styles["small"])]
    for issue in verification.get("issues") or []:
        out.append(_para(f"! {issue}", styles["warn"]))
    if not out:
        out.append(_para("Verification ran and recorded no checks.", styles["body"]))
    return out


def _build_story(
    trip: dict, itinerary: dict | None, bookings: list[dict], trip_id: str
) -> list[Any]:
    styles = _styles()
    itinerary = _as_dict(itinerary)
    story: list[Any] = []
    counter = {"n": 0}

    def heading(title: str) -> Paragraph:
        counter["n"] += 1
        return _para(f"{counter['n']}. {title}", styles["heading"])

    request = _as_dict(trip.get("request"))
    planning = _as_dict(trip.get("planning"))

    # header
    story.append(_para(REPORT_TITLE, styles["title"]))
    story.append(
        _rendered(
            _rich("<b>Request:</b> {request}", request=request.get("source_text", "")),
            styles["body"],
        )
    )
    story.append(
        _rendered(
            _rich(
                "<b>Status:</b> {status} &nbsp;&nbsp; "
                "<b>Trip:</b> {tid} &nbsp;&nbsp; "
                "<b>Generated:</b> {when}",
                status=str(trip.get("status") or planning.get("state") or "unknown").replace("_", " "),
                tid=trip_id,
                when=datetime.now(UTC).strftime("%d %B %Y %H:%M UTC"),
            ),
            styles["small"],
        )
    )
    story.append(Spacer(1, 10))

    fields = _request_fields(trip)
    budget = _as_dict(itinerary.get("budget"))
    selection = _as_dict(itinerary.get("selection"))

    if fields["destination_city"]:
        story.append(heading("Trip summary"))
        story += _trip_summary(fields, budget, styles)

    if not itinerary:
        story.append(heading("Plan"))
        story.append(
            _para(
                "No itinerary was produced for this trip"
                + (
                    " yet: planning is still running."
                    if planning.get("state") in ("queued", "running")
                    else ". The warnings below say what stopped it."
                ),
                styles["body"],
            )
        )
    else:
        story.append(heading("Flights"))
        flight = _as_dict(selection.get("flight"))
        if flight.get("outbound") or flight.get("inbound"):
            story += _flight_table(flight, budget, fields, styles)
        else:
            story.append(
                _para(
                    "No flight was selected: the flight search did not return a usable result.",
                    styles["body"],
                )
            )

        story.append(heading("Hotel"))
        hotel = _as_dict(selection.get("hotel"))
        if hotel:
            story += _hotel_block(hotel, fields, budget, styles)
        else:
            story.append(
                _para(
                    "No hotel was selected: the hotel search did not return a usable result.",
                    styles["body"],
                )
            )

        if budget:
            story.append(heading("Budget"))
            story += _budget_table(budget, styles)

        days = [d for d in itinerary.get("days") or [] if isinstance(d, dict)]
        story.append(heading("Day-by-day plan"))
        if days:
            story += _day_plan(days, styles)
        else:
            story.append(_para("No day-by-day plan was produced.", styles["body"]))

        weather = [w for w in itinerary.get("weather") or [] if isinstance(w, dict)]
        if weather:
            story.append(heading("Weather"))
            story += _weather_table(weather, styles)

        for note in itinerary.get("notes") or []:
            story.append(_para(f"Note: {note}", styles["small"]))

    if bookings or _as_dict(trip.get("booking")):
        story.append(heading("Bookings"))
        story += _booking_section(trip, bookings, styles)

    # the written plan
    story.append(heading("Trip plan"))
    answer = itinerary.get("summary_markdown")
    if answer:
        story += _markdown(str(answer), styles)
    else:
        story.append(_para("No written plan was produced.", styles["body"]))

    # numbered sources
    story.append(heading("Sources"))
    sources = []
    for source in itinerary.get("sources") or []:
        if isinstance(source, dict) and source.get("n") is not None:
            try:
                sources.append((int(source["n"]), source))
            except (TypeError, ValueError):
                continue
    if sources:
        for number, source in sorted(sources, key=lambda pair: pair[0]):
            story.append(
                _rendered(
                    f"[{number}] {_safe(source.get('title', ''))} — {_link(source.get('url', ''))}",
                    styles["small"],
                )
            )
    else:
        story.append(_para("No sources were recorded for this trip.", styles["body"]))

    story.append(heading("Verification"))
    story += _verification_section(trip, styles)

    warnings = trip.get("warnings") or []
    if warnings:
        story.append(heading("Warnings"))
        for warning in warnings[:60]:
            story.append(_para(f"! {warning}", styles["warn"]))

    sandbox_note = (
        " Bookings marked SANDBOX are test records in the providers' sandboxes."
        if (
            _as_dict(trip.get("booking")).get("sandbox") is True
            and _as_dict(trip.get("booking")).get("status") not in ("pending", "booking")
        )
        or any(b.get("sandbox") is True for b in bookings)
        else ""
    )
    story.append(Spacer(1, 14))
    story.append(
        _para(
            "Generated by TripPilot from the saved trip. Prices were read from the providers "
            "when the plan was made and can change." + sandbox_note,
            styles["small"],
        )
    )
    return story


def _fallback_story(trip: dict, itinerary: dict | None, trip_id: str) -> list[Any]:
    """The bare minimum, used only if the full layout cannot be built."""
    styles = _styles()
    answer = str(_as_dict(itinerary).get("summary_markdown") or "No written plan was produced.")
    return [
        _para(REPORT_TITLE, styles["title"]),
        _para(f"Trip {trip_id} — {trip.get('status', 'unknown')}", styles["small"]),
        _para(
            "The full report layout failed, so only the written plan is shown, as plain text.",
            styles["warn"],
        ),
        *[_para(chunk, styles["small"]) for chunk in answer.split("\n\n")[:400]],
    ]


def _build_pdf(story: list[Any], target: Any, trip: dict, trip_id: str) -> None:
    subject = _as_dict(trip.get("request")).get("source_text") or trip.get("title") or ""
    SimpleDocTemplate(
        target,
        pagesize=A4,
        rightMargin=PAGE_MARGIN,
        leftMargin=PAGE_MARGIN,
        topMargin=PAGE_MARGIN,
        bottomMargin=PAGE_MARGIN + 6,
        title=f"TripPilot trip report {trip_id}",
        author="TripPilot",
        subject=str(subject)[:200],
    ).build(story, onFirstPage=_footer, onLaterPages=_footer)


def render_trip_pdf_bytes(
    trip: dict, itinerary: dict | None = None, bookings: list[dict] | None = None
) -> bytes:
    """Render one trip to PDF and return the bytes.

    Built from the `trips`, `itineraries` and `bookings` documents. A trip with
    no itinerary (it failed early, or is still planning) still gets a report: its
    request, status and warnings. Never raises on odd text; if the full layout
    cannot be built, a plain version with just the written plan is returned.
    """
    bookings = bookings or []
    trip_id = str(trip.get("_id", "trip"))

    def build(story: list[Any]) -> bytes:
        buffer = io.BytesIO()
        _build_pdf(story, buffer, trip, trip_id)
        return buffer.getvalue()

    try:
        return build(_build_story(trip, itinerary, bookings, trip_id))
    except Exception as exc:  # a report that fails is worse than a plainer one
        log.warning("pdf_layout_fallback", trip_id=trip_id, error=str(exc))
        return build(_fallback_story(trip, itinerary, trip_id))


def render_trip_pdf(
    trip: dict,
    itinerary: dict | None,
    bookings: list[dict] | None,
    out_dir: Path,
) -> Path:
    """Render one trip to a PDF file in `out_dir` and return the path."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    path = out_dir / f"trippilot-{trip.get('_id', 'trip')}-{stamp}.pdf"
    path.write_bytes(render_trip_pdf_bytes(trip, itinerary, bookings))
    return path
