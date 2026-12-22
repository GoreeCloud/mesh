# SPDX-License-Identifier: Apache-2.0
"""Strict projection of one owner status response, run by the confined worker.

The only accepted owner contract is Wardveil's wardveil.status.v1. The input
is one frame: the three-digit HTTP status, a newline and the exact body.
"""
import re
from datetime import datetime, timezone

MAX_BODY = 256
MAX_FRAME = 4 + MAX_BODY
MAX_SKEW_SECONDS = 30
# The owner's exact encoding. A general JSON parser would silently accept
# duplicate keys, reordering and extra fields.
FRAME = re.compile(
    rb'(200|503)\n\{"schema_version":"wardveil\.status\.v1","state":"(ok|degraded)",'
    rb'"observed_at":"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})\.([0-9]{3})Z"\}\n')


def project(frame, now):
    """Return "ok" or "degraded" for a fresh, consistent response, else None."""
    if len(frame) > MAX_FRAME:
        return None
    match = FRAME.fullmatch(frame)
    if match is None:
        return None
    code, state, *date, millis = match.groups()
    if (code == b"200") != (state == b"ok"):
        return None
    try:
        observed = datetime(*map(int, date), int(millis) * 1000, tzinfo=timezone.utc).timestamp()
    except (ValueError, OverflowError):
        return None
    if abs(now - observed) > MAX_SKEW_SECONDS:
        return None
    return state.decode("ascii")
