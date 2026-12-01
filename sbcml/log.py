"""Warnings that a person can see.

In GitHub Actions a line starting with ::warning:: becomes an annotation on
the run's summary page; a plain "warning:" line is buried in the step log
where nobody looks. Everywhere else it is a plain line on stderr.
"""

from __future__ import annotations

import os
import sys


def warn(msg: str) -> None:
    msg = " ".join(str(msg).split())  # one line: an annotation ends at the newline
    # unit tests make warnings on purpose; they must not land on the run's page
    if os.environ.get("GITHUB_ACTIONS") == "true" and "unittest" not in sys.modules:
        print(f"::warning::{msg}", flush=True)
    else:
        print(f"warning: {msg}", file=sys.stderr, flush=True)
