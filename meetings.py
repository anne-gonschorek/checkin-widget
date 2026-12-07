"""Prints meetings (someone else on them) for the given dates, for the nightly scan's work log step.

Usage: ~/.checkin/venv/bin/python meetings.py 2026-10-19 2026-10-20
Reuses cal.py's fetch and events_on(); cal.py's own output is swallowed. Exits 1 if the calendar can't be fetched.
"""
import contextlib
import datetime as dt
import io
import json
import os
import runpy
import sys

with contextlib.redirect_stdout(io.StringIO()):
    ns = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cal.py"))
print(json.dumps({d: [e["t"] for e in ns["events_on"](dt.date.fromisoformat(d))] for d in sys.argv[1:]}))
