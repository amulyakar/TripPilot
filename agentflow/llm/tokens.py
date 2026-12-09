"""Token counting, used to size requests: the router reserves bucket capacity from it and
the injection guard splits long input into chunks that fit the classifier's window.
Nothing is counted for storage; token usage is not recorded anywhere.
"""

from typing import Any

# Rough characters-per-token for the fallback path. Conservative on purpose: better
# to under-fill the context than to overflow it.
_CHARS_PER_TOKEN = 4

_UNSET = object()
_encoding_cache: Any = _UNSET


def _get_encoding() -> Any:
    """Return a tiktoken encoding, or None if one cannot be loaded.

    tiktoken fetches its encoding file on first use. That must never be a hard
    dependency of the test suite or of a workflow run, so a failure here
    degrades to a character heuristic rather than raising.
    """
    global _encoding_cache
    if _encoding_cache is _UNSET:
        try:
            import tiktoken

            # o200k_base is the GPT-OSS family's closest public approximation.
            _encoding_cache = tiktoken.get_encoding("o200k_base")
        except Exception:
            _encoding_cache = None
    return _encoding_cache


def count_tokens(text: str) -> int:
    """Approximate token count. Exact under tiktoken, heuristic without it."""
    if not text:
        return 0
    encoding = _get_encoding()
    if encoding is None:
        return max(1, len(text) // _CHARS_PER_TOKEN)
    return len(encoding.encode(text))
