import pytest

from agentflow.auth.devices import device_info, parse_user_agent

CHROME_WIN = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)
EDGE_WIN = CHROME_WIN + " Edg/140.0.3485.54"
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
SAFARI_MAC = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Safari/605.1.15"
)
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)
CHROME_ANDROID = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/139.0.0.0 Mobile Safari/537.36"
)
CHROME_IOS = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) CriOS/126.0.6478.153 Mobile/15E148 Safari/604.1"
)
OPERA = CHROME_WIN + " OPR/118.0.0.0"
IPAD = (
    "Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)
CHROMEOS = (
    "Mozilla/5.0 (X11; CrOS x86_64 14541.0.0) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)


@pytest.mark.parametrize(
    ("agent", "browser", "os"),
    [
        (CHROME_WIN, "Chrome 140", "Windows 10/11"),
        (EDGE_WIN, "Edge 140", "Windows 10/11"),
        (FIREFOX_LINUX, "Firefox 128", "Linux"),
        (SAFARI_MAC, "Safari 17", "macOS"),
        (SAFARI_IPHONE, "Safari 17", "iOS 17.5"),
        (CHROME_ANDROID, "Chrome 139", "Android 14"),
        (CHROME_IOS, "Chrome 126", "iOS 17.5"),
        (OPERA, "Opera 118", "Windows 10/11"),
        (IPAD, "Safari 17", "iPadOS"),
        (CHROMEOS, "Chrome 140", "ChromeOS"),
        ("curl/8.7.1", "curl 8.7", "Unknown"),
        ("python-httpx/0.28.1", "python-httpx 0.28", "Unknown"),
    ],
)
def test_known_agents(agent, browser, os):
    assert parse_user_agent(agent) == {"browser": browser, "os": os}


def test_edge_is_not_reported_as_chrome():
    assert parse_user_agent(EDGE_WIN)["browser"].startswith("Edge")


def test_android_is_not_reported_as_linux():
    assert parse_user_agent(CHROME_ANDROID)["os"].startswith("Android")


def test_iphone_is_not_reported_as_macos():
    assert parse_user_agent(SAFARI_IPHONE)["os"].startswith("iOS")


@pytest.mark.parametrize("agent", [None, "", "   ", "totally-unknown-client"])
def test_unknown_agents_fall_back_to_unknown(agent):
    result = parse_user_agent(agent)
    assert result["browser"] == "Unknown"
    assert result["os"] == "Unknown"


def test_old_windows_versions_are_named():
    ua = "Mozilla/5.0 (Windows NT 6.1; Win64; x64) AppleWebKit/537.36 Chrome/109.0.0.0 Safari/537.36"
    assert parse_user_agent(ua) == {"browser": "Chrome 109", "os": "Windows 7"}


def test_a_hostile_header_cannot_blow_up_the_parser():
    result = parse_user_agent("A" * 100_000)
    assert set(result) == {"browser", "os"}


def test_device_info_has_all_four_fields_and_clips_the_agent():
    info = device_info(CHROME_WIN + " x" * 400, "10.1.2.3")
    assert set(info) == {"user_agent", "browser", "os", "ip"}
    assert info["ip"] == "10.1.2.3"
    assert len(info["user_agent"]) <= 300
    assert info["browser"] == "Chrome 140"


def test_device_info_without_a_user_agent():
    info = device_info(None, "127.0.0.1")
    assert info["user_agent"] is None
    assert info["browser"] == "Unknown"
