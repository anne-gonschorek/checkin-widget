"""Prints today's timed events from the Google Calendar secret iCal addresses in ~/.checkin/calendar-url.

Output: {"events": [{"s": start, "e": end, "t": title}] for today (minutes from local midnight),
"next_week": [meeting hours Mon..Fri of next week]} for the Friday look-ahead, and "focus": [{"s", "e"}] for today's
focus blocks (with their titles, for the briefing's calendar suggestions): any timed event with nobody else on it (you book focus time as "Busy", "planning prep" and so on). Exits 1 if there's no address
or the fetch fails, so the widget keeps its last good result. Runs in ~/.checkin/venv (recurring-ical-events, certifi).
"""
import datetime as dt
import json
import os
import ssl
import sys
import urllib.request

import certifi  # python.org Python ships without root certificates
import icalendar
import recurring_ical_events

# One secret address per line, one line per Google calendar. A calendar that fails is skipped; all failing exits 1.
cals, errs = [], []
try:
    urls = [u.strip().replace("webcal://", "https://", 1) for u in open(os.path.expanduser("~/.checkin/calendar-url")) if u.strip()]
except OSError as e:
    sys.exit(f"calendar fetch failed: {type(e).__name__}")
for url in urls:
    try:
        ics = urllib.request.urlopen(url, timeout=20, context=ssl.create_default_context(cafile=certifi.where())).read()
        cals.append(icalendar.Calendar.from_ical(ics))
    except Exception as e:
        errs.append(type(e).__name__)  # never print the address itself
if not cals:
    sys.exit(f"calendar fetch failed: {', '.join(errs) or 'no addresses'}")

def events_on(day, focus=False):
    """Meetings that day (someone else on them), or with focus=True the solo focus blocks."""
    start = dt.datetime.combine(day, dt.time()).astimezone()
    out = []
    for cal in cals:
        me = "mailto:" + str(cal.get("X-WR-CALNAME", "")).lower()  # a Google calendar's name is its owner's address
        for ev in recurring_ical_events.of(cal).at(day):
            s, e = ev["DTSTART"].dt, ev.get("DTEND", ev["DTSTART"]).dt
            att = ev.get("ATTENDEE", [])
            att = att if isinstance(att, list) else [att]
            # A meeting has someone else on it: skips Busy, Focus time, Out of office, "meeting free" blocks and all-day items.
            title = str(ev.get("SUMMARY", ""))
            if not isinstance(s, dt.datetime) or (len(att) < 2) != focus:
                continue
            if str(ev.get("TRANSP", "")).upper() == "TRANSPARENT":  # shown as free (a day-long conference, a hold): doesn't block the day
                continue
            if any(str(a).lower() == me and a.params.get("PARTSTAT") == "DECLINED" for a in att):
                continue
            mins = lambda t: int(((t if t.tzinfo else t.astimezone()) - start).total_seconds() // 60)
            out.append({"s": max(0, mins(s)), "e": min(1440, mins(e)), "t": title})
    return sorted(out, key=lambda x: x["s"])


today = dt.date.today()
monday = today if today.weekday() == 0 else today + dt.timedelta(days=7 - today.weekday()) # Monday: this week
# Summed like the log's meeting_hours (overlaps count twice), so next week compares like for like.
week = [round(sum(e["e"] - e["s"] for e in events_on(monday + dt.timedelta(days=i))) / 60, 1) for i in range(5)]
print(json.dumps({"events": events_on(today), "next_week": week, "focus": [{"s": f["s"], "e": f["e"], "t": f["t"]} for f in events_on(today, focus=True)]}))
