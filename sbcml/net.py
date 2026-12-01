"""HTTPS with certificate checks wherever Python runs.

python.org's macOS builds ship without access to the system trust store, so
plain urlopen fails verification there; certifi's bundle is used when it is
installed. Verification is never turned off.
"""

from __future__ import annotations

import ssl
import urllib.request

try:
    import certifi
    _CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # system Python (CI): its own trust store
    _CTX = ssl.create_default_context()


def urlopen(req, timeout: int = 60):
    return urllib.request.urlopen(req, timeout=timeout, context=_CTX)
