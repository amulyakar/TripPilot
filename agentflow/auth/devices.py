"""Turn a User-Agent header into the short device label shown in "my devices".

Deliberately small and dependency-free: it recognises the browsers and systems people
actually use and falls back to "Unknown" for anything else, instead of pretending to
be a full user-agent database.

Two honest limits of the header itself, not of this code:
* Windows 10 and Windows 11 both report "Windows NT 10.0", so they are shown as
  "Windows 10/11".
* macOS browsers freeze their version at 10_15_7, so macOS is shown without a version.
"""

from __future__ import annotations

import re

UNKNOWN = "Unknown"

# Order matters: the first rule that matches wins. Chromium-based browsers also say
# "Chrome/" and "Safari/", so the specific ones must come first.
_BROWSERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Edge", re.compile(r"\bEdg(?:e|A|iOS)?/(\d+)")),
    ("Opera", re.compile(r"\bOPR/(\d+)")),
    ("Samsung Internet", re.compile(r"\bSamsungBrowser/(\d+)")),
    ("Firefox", re.compile(r"\b(?:Firefox|FxiOS)/(\d+)")),
    ("Chrome", re.compile(r"\b(?:Chrome|CriOS)/(\d+)")),
    ("Safari", re.compile(r"\bVersion/(\d+)[\d.]*\s+(?:Mobile/\S+\s+)?Safari/")),
    ("curl", re.compile(r"^curl/(\d+(?:\.\d+)?)")),
    ("python-httpx", re.compile(r"^python-httpx/(\d+(?:\.\d+)?)")),
    ("python-requests", re.compile(r"^python-requests/(\d+(?:\.\d+)?)")),
)

_MAX_UA = 300


def _browser(ua: str) -> str:
    for name, pattern in _BROWSERS:
        match = pattern.search(ua)
        if match:
            return f"{name} {match.group(1)}"
    return UNKNOWN


def _os(ua: str) -> str:
    # Mobile first: Android UAs also say "Linux", iPhone UAs also say "Mac OS X".
    match = re.search(r"Android (\d+(?:\.\d+)?)", ua)
    if match:
        return f"Android {match.group(1)}"
    if "Android" in ua:
        return "Android"
    match = re.search(r"(?:iPhone|CPU) OS (\d+)[_.](\d+)", ua)
    if "iPhone" in ua and match:
        return f"iOS {match.group(1)}.{match.group(2)}"
    if "iPad" in ua:
        return "iPadOS"
    if "iPhone" in ua:
        return "iOS"
    match = re.search(r"Windows NT (\d+)\.(\d+)", ua)
    if match:
        return {
            ("10", "0"): "Windows 10/11",
            ("6", "3"): "Windows 8.1",
            ("6", "2"): "Windows 8",
            ("6", "1"): "Windows 7",
        }.get((match.group(1), match.group(2)), "Windows")
    if "Windows" in ua:
        return "Windows"
    if "Macintosh" in ua or "Mac OS X" in ua:
        return "macOS"
    if "CrOS" in ua:
        return "ChromeOS"
    if "Linux" in ua or "X11" in ua:
        return "Linux"
    return UNKNOWN


def parse_user_agent(user_agent: str | None) -> dict[str, str]:
    """`{"browser": "Chrome 140", "os": "Windows 10/11"}` from a User-Agent string.

    Always returns both keys; an empty or unrecognised header gives "Unknown".
    """
    ua = (user_agent or "").strip()[:_MAX_UA]
    if not ua:
        return {"browser": UNKNOWN, "os": UNKNOWN}
    return {"browser": _browser(ua), "os": _os(ua)}


def device_info(user_agent: str | None, ip: str | None) -> dict[str, str | None]:
    """The `device` sub-document stored on a session."""
    ua = (user_agent or "").strip()[:_MAX_UA] or None
    return {"user_agent": ua, **parse_user_agent(ua), "ip": ip}
