"""Keeps query strings out of everything that is saved: they can hold session tokens or personal
data.

The values are replaced by a short tag made with a random key, so two addresses that differed still
differ (the detectors compare them) and the values cannot be worked out. The real address is kept
only in this process's memory, for the checks that load a page again at the end of a run.
"""

import hashlib
import hmac
import re
import secrets

_KEY = secrets.token_bytes(16)
# A "?" stuck to an address with something after it; a question in plain text has a space there.
_QUERY = re.compile(r"(?<=[\w/.%\-])\?(?!h=[0-9a-f]{8}(?![\w&=]))[^\s\"'<>#]+")
_TOKEN_FRAGMENT = re.compile(r"#[^\s\"'<>#?]*=[^\s\"'<>#]*")
_REAL: dict[str, str] = {}


def _tag(match: re.Match) -> str:
    return "?h=" + hmac.new(_KEY, match[0].encode(), hashlib.sha256).hexdigest()[:8]


def scrub(value):
    """A copy of a string, list or dict with no query values or token fragments in it."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if not isinstance(value, str):
        return value
    clean = _QUERY.sub(_tag, _TOKEN_FRAGMENT.sub("", value))
    if clean != value and value.startswith(("http://", "https://")) and " " not in value:
        _REAL[clean] = value
    return clean


def real_url(stored: str) -> str:
    """The address to load for a saved one. Without the real one in memory, the tag is dropped."""
    return _REAL.get(stored) or re.sub(r"\?h=[0-9a-f]{8}", "", stored)
