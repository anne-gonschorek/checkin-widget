"""Saves the morning briefing's choices. The widget writes ~/.checkin/day/<date>.json, then runs this.

- Monday picks: active_week on chosen projects, "it's done" closes, "skip it" skips a proposed one.
- New projects become tracked entries for this week; the nightly scan and /track fill them in.
- Today's list (28 Oct): every item she picked for today is a to-do marked planned = today (made if it isn't one yet,
  next-step picks and calendar blocks included). The widget's midday card, postbox and evening close read that mark.
- Small tasks, ticked routine asks, waiting-project notes and chases become to-dos (asks without a project, and
  small tasks, go on a "Small tasks" entry). Anything on today's plan is due today, the rest by Friday.
- Every to-do saved here carries a src ("anne" unless it has its own id): the agreed mark make_briefing.py filters on.
  A "what's left" item Bosun pre-ticked and she left alone is "bosun-pick", never "anne" (Bosun, 2 Nov).
  Only what she ticks, adds or edits herself is "anne".
- A ticked routine ask is marked handled in its routine file, so it isn't offered again.
- The overnight front page: each finding filed, dropped or ignored is marked handled; desk cards she didn't answer
  stay for tomorrow. Briefs and actions become to-dos (on a tracked project, else Small tasks); learnings, rule
  changes and test ideas go to front-page/filed.jsonl for the Friday review; where her call differs from Bosun's,
  or she answered a desk card, a line goes to front-page/lessons.jsonl for the next sort. Ignore saves no lesson.
- Ideas she ticks on the paper go to front-page/picks.jsonl for Bosun to have drafted. Never a to-do (Anne, 30 Oct).
- What she did with the paper goes to front-page/feedback.jsonl for the Friday review: ideas ticked or skipped, focus
  tasks she unticked, and go-live style moves she overruled ("kept"). One row per item per day.
Run: ~/.checkin/venv/bin/python save_briefing.py <day file>. Self-check: python save_briefing.py --test
"""
import datetime as dt
import json
import os
import re
import sys
import tempfile

DATA = os.environ.get("CHECKIN_DIR", os.path.expanduser("~/.checkin"))


def write(path, obj):
    tmp = path + ".tmp"
    json.dump(obj, open(tmp, "w"), indent=2, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, path)


def apply(day):
    today, monday = day["date"], day["monday"]
    friday = (dt.date.fromisoformat(monday) + dt.timedelta(days=4)).isoformat()
    path = os.path.join(DATA, "projects.json")
    projects = json.load(open(path)) if os.path.exists(path) else []  # first run: no projects yet
    by = {p["id"]: p for p in projects}
    key = lambda t: t.strip().lower()[:100]  # whole text: a 16-character match merged asks that share an opening ("Post about it or skip: ")
    planned = {key(x["t"]) for x in day.get("plan", []) if not x.get("meet")} | {key(x["t"]) for x in day.get("today", []) if x.get("t") and not x.get("bosun")}  # today's list counts, now the day has no timed plan (2 Nov)

    def todo(pid, t, name=None, due=None, src=None, plan=False, stage=None, bosun=False):
        if pid not in by:  # a new entry: small tasks, or a project added this morning
            by[pid] = {"id": pid, "name": name or pid, "status": "tracked", "area": "Personal" if pid == "small-tasks" else "",
                       "active_week": "" if pid == "small-tasks" else monday, "last_touched": today, "source": "briefing", "todos": [], "next": "", "state": ""}
            projects.append(by[pid])
        if not t:
            return
        p = by[pid]
        p.setdefault("todos", [])
        due = today if key(t) in planned else due or friday
        hit = next((x for x in p["todos"] if not x.get("done") and ((src and x.get("src") == src) or key(x["t"]) == key(t))), None)
        if hit:  # already a to-do: only pull it forward when it's on today's plan
            if due == today and not hit.get("due"):
                hit["due"] = today
        else:
            hit = dict({"t": t, "done": False, "due": due}, **({"src": src} if src else {}))
            p["todos"].append(hit)
        if bosun:  # Bosun's pre-tick she left alone: still agreed for the list, but not her choice
            hit.setdefault("src", "bosun-pick")
        elif hit.get("src") == "bosun-pick":
            hit["src"] = "anne"  # she ticked it herself now
        hit.setdefault("src", "anne")  # she picked it on the briefing: agreed (make_briefing.py shows only agreed to-dos from 30 Oct)
        if plan:
            hit["planned"] = today
        if stage in ("make", "publish", "admin"):
            hit["stage"] = stage
        p["last_touched"] = today

    for pid, ch in (day.get("week") or {}).items():
        p = by.get(pid)
        if not p:
            continue
        if ch == "week":
            p["active_week"] = monday
        elif ch == "later" and p.get("active_week") == monday:
            p["active_week"] = ""
        elif ch == "done":
            p["status"], p["closed"] = "done", today
        elif ch == "drop":
            p["status"] = "skipped"

    for pid, items in (day.get("done") or {}).items():  # "already done" on the briefing: ticked off, and a win like any tick
        for x in by.get(pid, {}).get("todos", []):
            if x["t"] in items and not x.get("done"):
                x["done"] = True
                with open(os.path.join(DATA, "wins.jsonl"), "a") as w:
                    w.write(json.dumps({"date": today, "project": pid, "t": x["t"][:100]}, sort_keys=True) + "\n")

    for name in day.get("newProjects", []):
        pid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "new-project"
        todo(pid if pid not in by else pid + "-" + today, "", name)

    for t in day.get("tasks", []):
        todo("small-tasks", t, "Small tasks")
    bosun = day.get("bosunPicks") or {}  # pre-ticked by Bosun, untouched by her
    for pid, items in (day.get("left") or {}).items():  # what's-left items ticked for this week
        for t in items:
            if pid in by:
                todo(pid, t, bosun=t in bosun.get(pid, []))
    for w in day.get("wait", []):
        if w.get("id") in by:
            todo(w["id"], w.get("note") or ("Chase " + re.sub(r"(?i) (website )?rework$", "", by[w["id"]]["name"]) + " for feedback"))  # the same words the briefing shows
            if w.get("note"):  # "yes, it came in": the waiting items go, so the evening card doesn't ask again (as the widget's "it arrived")
                p = by[w["id"]]
                p["waiting_on"] = [x for x in p.get("waiting_on", []) if x.get("dropped")]
                if "wait" in (p.get("state") or "").lower()[:60]:
                    p["state"] = ("Their answer came in. Next: " + w["note"])[:300]

    for x in day.get("today", []):  # her list for today; a project that isn't one yet (a new one's 'new0') goes to Small tasks
        if x.get("bosun"):  # Bosun's pre-tick she never touched: not her task for today (Bosun, 2 Nov)
            continue
        pid = x.get("pid") if x.get("pid") in by else "small-tasks"
        todo(pid, (x.get("t") or "").strip(), "Small tasks", src=x.get("src") or None, plan=True, stage=x.get("stage"))

    for m in day.get("moves", []):  # a task that won't fit today: planned for the next working day instead (Anne, 30 Oct)
        p = by.get(m.get("pid"))
        hit = next((x for x in (p or {}).get("todos", []) if not x.get("done") and x["t"] == m.get("t")), None)
        if hit and m.get("to"):
            hit["planned"] = m["to"]

    handled = {}
    for a in day.get("asks", []):
        todo(a["project"] if a.get("project") in by else "small-tasks", a["t"], "Small tasks")
        handled.setdefault(a.get("routine", ""), set()).add(a["id"])

    fp = os.path.join(DATA, "front-page")
    def logged(f):  # ids already written; a damaged line is skipped, so it can't block the whole save
        ids = set()
        for l in open(os.path.join(fp, f)) if os.path.exists(os.path.join(fp, f)) else []:
            try:
                ids.add(json.loads(l)["id"])
            except (ValueError, KeyError, TypeError):
                pass
        return ids
    filed, lessons, picks = logged("filed.jsonl"), logged("lessons.jsonl"), logged("picks.jsonl")  # keyed by item id, so a second save adds nothing
    seen_fb = set()
    if os.path.exists(os.path.join(fp, "feedback.jsonl")):
        for l in open(os.path.join(fp, "feedback.jsonl")):
            try:
                r = json.loads(l); seen_fb.add((r["date"], r["kind"], r["t"]))
            except (ValueError, KeyError, TypeError):
                pass
    fb = [("idea ticked", x.get("t", "")) for x in day.get("ideas", [])] + [("idea skipped", t) for t in day.get("ideasSkipped", [])] + \
         [("focus task unticked", t) for t in day.get("focusUnticked", [])] + [("kept today", t) for t in day.get("keptToday", [])]
    for kind, t in fb:
        if t and (today, kind, t) not in seen_fb:
            os.makedirs(fp, exist_ok=True)
            with open(os.path.join(fp, "feedback.jsonl"), "a") as w:
                w.write(json.dumps({"date": today, "kind": kind, "t": t}, ensure_ascii=False, sort_keys=True) + "\n")
    for x in day.get("ideas", []):
        if x.get("id") and x["id"] not in picks:
            os.makedirs(fp, exist_ok=True)
            with open(os.path.join(fp, "picks.jsonl"), "a") as w:
                w.write(json.dumps({"date": today, "id": x["id"], "t": x.get("t", ""), "goal": x.get("goal", ""), "co": x.get("co", ""), "status": "for Bosun"}, ensure_ascii=False, sort_keys=True) + "\n")
    for x in day.get("front", []):
        if x["to"] == "desk" and not x.get("ignored") and not x.get("act"):
            continue  # unanswered desk card: stays unhandled, back on tomorrow's paper
        handled.setdefault(x["routine"], set()).add(x["id"])
        if x.get("ignored"):
            continue
        place = x["proj"] if x.get("proj") in by and by[x["proj"]].get("status") == "tracked" else "small-tasks"
        if x["to"] == "brief" or x.get("act"):
            todo(place, x.get("task") or x["t"], "Small tasks", today if x.get("act") == "today" else friday, x["id"])
        if x["to"] in ("learn", "change", "test") and x["id"] not in filed:
            os.makedirs(fp, exist_ok=True)
            with open(os.path.join(fp, "filed.jsonl"), "a") as w:
                w.write(json.dumps({"date": today, "id": x["id"], "routine": x["routine"], "co": x.get("co", ""), "kind": x["to"], "t": x["t"]}, ensure_ascii=False, sort_keys=True) + "\n")
        anne = x["to"] + (":" + x["proj"] if x["to"] == "brief" else "")
        bosun = x["bosun_to"] + (":" + x.get("bosun_proj", "") if x["bosun_to"] == "brief" else "")
        if anne != bosun and x["id"] not in lessons:
            os.makedirs(fp, exist_ok=True)
            with open(os.path.join(fp, "lessons.jsonl"), "a") as w:
                w.write(json.dumps({"date": today, "id": x["id"], "routine": x["routine"], "t": x["t"], "bosun_to": bosun, "anne_to": anne, "yes": bool(x.get("yes"))}, ensure_ascii=False, sort_keys=True) + "\n")
    write(path, projects)

    for routine, ids in handled.items():
        f = os.path.join(DATA, "routines", os.path.basename(routine) + ".json")
        if not os.path.exists(f):
            continue  # the learning review lives in its own file; its card clears when it's read
        m = json.load(open(f))
        for i in m.get("items", []):
            if i.get("id") in ids:
                i["handled"] = True
        write(f, m)


def _test():
    global DATA
    DATA = tempfile.mkdtemp()
    os.makedirs(DATA + "/routines")
    write(DATA + "/projects.json", [
        {"id": "a", "name": "A", "status": "tracked", "todos": [{"t": "Write the intro", "done": False}]},
        {"id": "b", "name": "Sam rework", "status": "tracked", "active_week": "2026-10-26", "todos": []},
        {"id": "c", "name": "C", "status": "tracked", "state": "Waiting for C's legal team", "waiting_on": [{"who": "C", "what": "legal", "since": "2026-10-20"}], "todos": [{"t": "Old thing", "done": False}]},
        {"id": "n", "name": "N", "status": "proposed", "todos": []},
        {"id": "q", "name": "Q", "status": "proposed", "todos": [{"t": "Post the first post", "done": False, "added": "2026-10-26"}]}])  # started mid-week, not this week's
    write(DATA + "/routines/radar.json", {"items": [{"id": x, "handled": False} for x in ("r1", "r2", "f1", "f2", "f3", "f4", "f5", "f6")]})
    os.makedirs(DATA + "/front-page")
    open(DATA + "/front-page/filed.jsonl", "w").write('{"id": "old"}\n{"broken\n')  # a damaged line mustn't block the save
    apply({"date": "2026-10-26", "monday": "2026-10-26",
           "plan": [{"t": "Write the intro"}, {"t": "Send the invoice"}, {"t": "Board", "meet": True}],
           "week": {"a": "week", "b": "later", "c": "done", "n": "drop"},
           "newProjects": ["Gift shop"], "tasks": ["Send the invoice", "Book dentist"],
           "left": {"a": ["Write the intro"]}, "wait": [{"id": "b"}, {"id": "c", "note": "Fold in the legal edits"}], "done": {"c": ["Old thing"]},
           "today": [{"pid": "a", "t": "Write the intro"}, {"pid": "a", "t": "Mine in my words", "stage": "publish"},
                     {"pid": "new0", "t": "Gift shop sign"}, {"pid": "", "t": "New workshop", "src": "cal-2026-10-26-540"},
                     {"pid": "", "t": "New workshop", "src": "cal-2026-10-26-540"},
                     {"pid": "q", "t": "Post the first post"}, {"pid": "small-tasks", "t": "Book dentist"}],  # her own to-dos ticked for today (29 Oct)
           "asks": [{"id": "r1", "routine": "radar", "project": "", "t": "Post about it or skip: gold fell"},
                    {"id": "r2", "routine": "radar", "project": "", "t": "Post about it or skip: fitch disagrees"}],
           "moves": [{"pid": "a", "t": "Mine in my words", "to": "2026-10-27"}],
           "ideas": [{"id": "i1", "t": "A medical aid post for HR", "goal": "Brand awareness", "co": "Work"}], "ideasSkipped": ["A referral fee"], "focusUnticked": ["Write the intro twice"],
           "front": [{"id": "f1", "routine": "radar", "t": "Gold fell", "to": "brief", "proj": "a", "act": "", "ignored": False, "bosun_to": "drop", "bosun_proj": ""},
                     {"id": "f2", "routine": "radar", "t": "Desk card", "to": "desk", "proj": "", "act": "", "ignored": False, "bosun_to": "desk", "bosun_proj": ""},
                     {"id": "f5", "routine": "radar", "t": "Desk with action", "to": "desk", "proj": "", "act": "today", "ignored": False, "bosun_to": "desk", "bosun_proj": ""},
                     {"id": "f6", "routine": "radar", "t": "Fitch", "task": "Check the bond angle", "to": "brief", "proj": "small-tasks", "act": "week", "ignored": False, "bosun_to": "desk", "bosun_proj": "", "yes": True},
                     {"id": "f3", "routine": "radar", "t": "Mention", "to": "learn", "proj": "", "act": "week", "ignored": False, "bosun_to": "learn", "bosun_proj": ""},
                     {"id": "f4", "routine": "radar", "t": "Ignored one", "to": "drop", "proj": "", "act": "", "ignored": True, "bosun_to": "brief", "bosun_proj": "a"}]})
    p = {x["id"]: x for x in json.load(open(DATA + "/projects.json"))}
    assert p["a"]["active_week"] == "2026-10-26" and p["a"]["todos"][0] == {"t": "Write the intro", "done": False, "due": "2026-10-26", "planned": "2026-10-26", "src": "anne"}
    assert p["b"]["active_week"] == "" and p["b"]["todos"][0]["t"] == "Chase Sam for feedback"  # as the briefing words it
    assert p["c"].get("waiting_on") == [] and p["c"]["state"].startswith("Their answer came in")  # "yes, it came in" clears waiting
    assert p["c"]["status"] == "done" and p["n"]["status"] == "skipped" and p["c"]["todos"][0]["done"]
    assert "Old thing" in open(DATA + "/wins.jsonl").read()
    assert p["gift-shop"]["active_week"] == "2026-10-26" and p["gift-shop"]["todos"] == []
    st = {x["t"]: x["due"] for x in p["small-tasks"]["todos"]}
    st = {k: v for k, v in st.items() if k not in ("Gift shop sign", "New workshop")}  # today's-list items, checked below
    assert st == {"Send the invoice": "2026-10-26", "Book dentist": "2026-10-26", "Post about it or skip: gold fell": "2026-10-30",
                  "Post about it or skip: fitch disagrees": "2026-10-30", "Mention": "2026-10-30",
                  "Desk with action": "2026-10-26", "Check the bond angle": "2026-10-30"}, st  # two asks with the same opening stay two to-dos
    r = json.load(open(DATA + "/routines/radar.json"))["items"]
    assert [i["handled"] for i in r] == [True, True, True, False, True, True, True, True]  # the unanswered desk card stays
    assert [t["t"] for t in p["a"]["todos"]] == ["Write the intro", "Mine in my words", "Gold fell"] and p["a"]["todos"][2]["src"] == "f1"
    assert "Mention" in st and st["Mention"] == "2026-10-30"  # an action from the paper, this week
    assert st["Desk with action"] == "2026-10-26" and st["Check the bond angle"] == "2026-10-30"  # a desk card with an action; yes files the guess's wording
    lessons = [json.loads(l) for l in open(DATA + "/front-page/lessons.jsonl")]
    assert [(x["id"], x["bosun_to"], x["anne_to"], x["yes"]) for x in lessons] == [("f1", "drop", "brief:a", False), ("f6", "desk", "brief:small-tasks", True)]  # ignore saves none
    assert [l for l in open(DATA + "/front-page/filed.jsonl")][-1].count('"f3"')
    fbk = [json.loads(l)["kind"] for l in open(DATA + "/front-page/feedback.jsonl")]
    assert fbk.count("idea ticked") == 1 and "idea skipped" in fbk and "focus task unticked" in fbk  # a second save adds nothing
    assert '"i1"' in open(DATA + "/front-page/picks.jsonl").read() and not any(t["t"] == "A medical aid post for HR" for x in p.values() for t in x.get("todos", []))  # a picked idea goes to Bosun, never her list
    pa = {t["t"]: t for t in p["a"]["todos"]}
    assert pa["Write the intro"]["planned"] == "2026-10-26" and pa["Mine in my words"]["stage"] == "publish" and pa["Mine in my words"]["planned"] == "2026-10-27"  # moved: won't fit today
    assert "new0" not in p and [t for t in p["small-tasks"]["todos"] if t["t"] == "Gift shop sign"][0]["planned"] == "2026-10-26"
    cal = [t for t in p["small-tasks"]["todos"] if t.get("src") == "cal-2026-10-26-540"]
    assert len(cal) == 1 and cal[0]["planned"] == "2026-10-26"  # a calendar block picked twice is one to-do
    assert all(t.get("src") for x in p.values() for t in x.get("todos", []) if t["t"] != "Old thing")  # every to-do she picked carries a src: agreed
    assert [(t["t"], t.get("planned")) for t in p["q"]["todos"]] == [("Post the first post", "2026-10-26")]  # a to-do on a project not on this week: planned, not duplicated
    assert [t.get("planned") for t in p["small-tasks"]["todos"] if t["t"] == "Book dentist"] == ["2026-10-26"]  # an earlier small task: planned, still one
    apply({"date": "2026-10-27", "monday": "2026-10-26", "left": {"q": ["Pre-ticked", "Her tick"]}, "bosunPicks": {"q": ["Pre-ticked"]}})
    pq = {t["t"]: t.get("src") for x in json.load(open(DATA + "/projects.json")) if x["id"] == "q" for t in x["todos"]}
    assert pq["Pre-ticked"] == "bosun-pick" and pq["Her tick"] == "anne"  # Bosun's untouched pick is never marked hers
    apply({"date": "2026-10-28", "monday": "2026-10-26", "left": {"q": ["Pre-ticked"]}, "today": [{"pid": "q", "t": "Bosun's today pick", "bosun": True}]})
    assert not [t for x in json.load(open(DATA + "/projects.json")) for t in x.get("todos", []) if t["t"] == "Bosun's today pick"]  # an untouched pre-tick never becomes her task
    assert [t.get("src") for x in json.load(open(DATA + "/projects.json")) if x["id"] == "q" for t in x["todos"] if t["t"] == "Pre-ticked"] == ["anne"]  # ticked by her later
    print("ok")


if __name__ == "__main__":
    _test() if sys.argv[1:] == ["--test"] else apply(json.load(open(sys.argv[1])))
