"""Writes the overnight front page, ~/.checkin/front-page/<date>.json, from the morning sort's calls.

Usage: python front_page.py write < calls.json, where calls.json is
  {"date": "2026-10-28", "items": [...], "held": ["<id>", ...]}
Each item: {id, t (the headline, plain words), to: desk|brief|learn|change|test|drop, why,
            proj (a tracked project id or "small-tasks", for a brief), guess and yes (for a desk card)}.
yes is what a "yes, do that" files: {"t": "<the to-do, in Bosun's guess's words>", "proj": "<tracked project id or small-tasks>", "act": "today"|"week"|""}.
Held items stay unhandled and aren't shown. Drops never go on the paper (Anne, 29 Oct: noise): they are marked
handled and logged to front-page/dropped.jsonl. Anything already on an earlier paper isn't shown again and is marked
handled, so an unsaved morning can't bring yesterday's findings back. The script fills in routine, company and source from the routine
files, and refuses unknown or handled ids, parked tasks (chief-of-staff-inbox, they never go on the paper),
briefs on projects that aren't tracked, drops without a reason and desk cards without a guess.
The paper Anne reads (30 Oct, her template; voice in paper-voice.md): calls may carry "paper": {
  "focus": [{"proj", "say", "tasks": ["<her to-do, word for word>"]}],  1 to 3 projects for today
  "ideas": [{"goal", "co", "say", "picks": [{"id", "t"}]}],         agents' ideas by goal, a tick list
  "headsup": {"for": "Monday 2 Nov", "items": ["<sentence>"]}}     the next working day
"say" is Bosun's sentence to her; links sit inside it as [what it opens ↗](target), where the target is an existing
local file, a live claude:// chat or an https link, and the words say what opens ("go-live walkthrough", never "here").
Each task must be one of her open, agreed to-dos on that project, word for word. The project's chat link ("chat") is
filled in here from projects.json, and only when that chat is live (not archived). Older rows with "what"/"ready"/"proof"
still pass. No em dashes anywhere in it. Without a paper, make_briefing.py builds a plain one from projects.json (Mondays, or a missed sort).
Also: "front_page.py free" prints today's free working time (08:00 to 17:00, from cal.py) and how many focus projects that
day can carry; "front_page.py picks" prints the ideas Anne ticked that Bosun hasn't had yet; "front_page.py picks --sent" marks them sent.
CHECKIN_DIR overrides ~/.checkin, as in the widget. Self-check: python front_page.py --test
"""
import glob
import re
import json
import os
import sys
import tempfile

# Your project areas and their colours, from "areas" in ~/.checkin/settings.json (see settings.example.json). One word each; the first is your main area.
def load_settings(d):
    try: return json.load(open(os.path.join(d, "settings.json")))
    except (OSError, ValueError): return {}


def load_areas(d):
    return load_settings(d).get("areas") or {"Work": "#549e45", "Clients": "#6b94d1", "Side": "#d97857", "Personal": "#c4b5ff"}

TO = {"desk", "brief", "learn", "change", "test", "drop"}
PARKED = "chief-of-staff-inbox"


def build(calls, data):
    projects = json.load(open(os.path.join(data, "projects.json")))
    live = {p["id"]: p for p in projects if p.get("status") == "tracked"}
    area = {p["id"]: (p.get("area") or "").split(" ")[0] for p in projects}
    found = {}  # unhandled routine items by id
    for f in glob.glob(os.path.join(data, "routines", "*.json")):
        routine = os.path.basename(f)[:-5]
        for i in json.load(open(f)).get("items", []):
            if not i.get("handled"):
                found[i["id"]] = (routine, i)

    def where(pid):  # a brief needs a live tracked project; anything else goes on Small tasks
        if pid in live:
            return pid, live[pid]["name"]
        if pid == "small-tasks":
            return pid, "Small tasks"
        sys.exit(f"not a tracked project: {pid}")

    shown = set()  # ids on earlier papers
    for f in glob.glob(os.path.join(data, "front-page", "*.json")):
        if os.path.basename(f) != calls["date"] + ".json":
            shown |= {x["id"] for x in json.load(open(f)).get("items", [])}
    items, seen, gone = [], set(), []
    for c in calls.get("items", []):
        if c.get("id") not in found:
            sys.exit(f"no unhandled routine item: {c.get('id')}")
        routine, i = found[c["id"]]
        if routine == PARKED:
            sys.exit(f"parked tasks never go on the paper: {c['id']}")
        if c["id"] in seen or c.get("to") not in TO or not (c.get("t") or "").strip():
            sys.exit(f"bad item: {c}")
        if c["to"] == "drop" and not c.get("why"):
            sys.exit(f"a drop needs a reason: {c['id']}")
        seen.add(c["id"])
        if c["to"] == "drop" or c["id"] in shown:
            gone.append({"id": c["id"], "routine": routine, "t": c["t"].strip(), "why": c.get("why") or "already on an earlier paper"})
            continue
        co = area.get(i.get("project", "")) or next((x for x in load_areas(data) if x.lower() in routine), "Personal")
        row = {"id": c["id"], "routine": routine, "src": routine.replace("-", " ").capitalize(), "co": co,
               "t": c["t"].strip(), "to": c["to"], "why": c.get("why", ""), "open": i.get("open", "")}
        if c["to"] == "brief":
            row["proj"], row["projName"] = where(c.get("proj", ""))
        if c["to"] == "desk":
            y = c.get("yes") or {}
            if not c.get("guess") or not y.get("proj") or not (y.get("t") or "").strip() or y.get("act", "") not in ("today", "week", ""):
                sys.exit(f"a desk card needs a guess and what yes files (t, proj, act): {c['id']}")
            row["guess"] = c["guess"]
            row["yes"] = dict(zip(("proj", "projName"), where(y["proj"])), act=y.get("act", ""), t=y["t"].strip())
        items.append(row)
    held = [h for h in calls.get("held", []) if h in found and h not in seen and found[h][0] != PARKED]
    page = {"date": calls["date"], "items": items, "held": held}
    if calls.get("paper"):
        page["paper"] = paper(dict(calls["paper"], date=calls["date"]), live, {p["id"]: p for p in projects if p.get("status") == "bosun"})
        tools = os.path.join(data, "front-page", "tools-" + calls["date"] + ".json")  # the morning tool check: "sign in to X" goes first (17 Nov)
        if os.path.exists(tools) and json.load(open(tools)).get("line"):
            page["paper"]["notice"] = json.load(open(tools))["line"]
    return page, gone


LINK = ("claude://", "https://")
MD = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
VAGUE = re.compile(r"(?i)^\s*(here|this|link|open|it|waiting for you|click)\s*(↗)?\s*$")
SESSIONS = os.path.expanduser("~/Library/Application Support/Claude/claude-code-sessions")


def chat_live(link):  # the same test as the widget's chatIsLive: the app has the chat and it isn't archived
    m = re.search(r"local_[0-9a-f-]+$", link or "")
    if not m:
        return False
    for f in glob.glob(os.path.join(SESSIONS, "*", "*", m.group(0) + ".json")):
        try:
            return json.load(open(f)).get("isArchived") is not True
        except ValueError:
            return False
    return False


def agreed(t):  # as make_briefing.py: she agreed it when it carries a src, or it predates 30 Oct
    return bool(t.get("src")) or (t.get("added") or "") < "2026-10-30"


def titled(task, suggest, where):
    """A task as she sees it: a short complete title (8 words at most) and the rest of her wording in full. Never cut
    (Anne, 30 Oct: a task cut mid-sentence "is still just words"). The title is the sort's "short", else the project's
    "suggest" line her task starts with, else her task itself when it is short enough."""
    t = task if isinstance(task, str) else task.get("t", "")
    short = "" if isinstance(task, str) else (task.get("short") or "").strip()
    if not short:
        short = next((x for x in suggest if t.startswith(x)), "") or (t if len(t.split()) <= 8 else "")
    if not short:
        sys.exit(f"a task over 8 words needs a short title: {t!r} ({where})")
    if len(short.split()) > 8 or short.endswith(("…", "...")):
        sys.exit(f"a short title is 8 words at most and never cut: {short!r} ({where})")
    rest = t[len(short):].lstrip(" ,:;") if t.startswith(short) else t
    detail = rest[:1].upper() + rest[1:] if rest and rest != t else rest
    if not isinstance(task, str) and task.get("detail"):  # the sort's plain-words detail: what it is, why, where it waits (Anne, 30 Oct)
        detail = task["detail"]
        links(detail, where)
    out = {"t": t, "title": short, "detail": "" if detail == short else detail}
    if not isinstance(task, str) and task.get("today") is False:  # agreed for today but won't fit: shown unticked, with why
        out["today"] = False
    return out


def links(text, where):
    for label, target in MD.findall(text or ""):
        if VAGUE.match(label):
            sys.exit(f"a link must say what it opens, not '{label}': {where}")
        if target.startswith("claude://"):
            if not chat_live(target):
                sys.exit(f"not a live chat: {target} ({where})")
        elif not target.startswith("https://") and not os.path.exists(os.path.expanduser(target)):
            sys.exit(f"link goes nowhere: {target} ({where})")
    return MD.sub(lambda m: m.group(1), text or "")


def paper(p, live, mine=None):
    day = p.get("date") or "9999"
    if "\u2014" in json.dumps(p, ensure_ascii=False):
        sys.exit("no em dashes on the paper")
    focus = p.get("focus") or []
    if not 1 <= len(focus) <= 3:
        sys.exit("the paper needs 1 to 3 focus projects")
    for f in focus:
        if f.get("proj") not in live or not ((f.get("what") or "").strip() or (f.get("say") or "").strip()):
            sys.exit(f"a focus row needs a tracked project and what it is: {f}")
        pr = live[f["proj"]]
        f["name"] = (f.get("name") or "").strip() or pr["name"]  # a plain name she knows it by ("Social media experiment"), else the tracker's
        if f.get("say"):
            f["what"] = links(f["say"], f["proj"])  # plain text, for anything that can't show links
        sl = pr.get("session_link", "")
        f["chat"] = sl if chat_live(sl) else ""  # an archived chat is a dead end: no link (Anne, 30 Oct)
        open_t = {t["t"] for t in pr.get("todos", []) if not t.get("done") and not t.get("dropped") and agreed(t) and (t.get("planned") or "") <= day}  # a day she set wins (Anne, 30 Oct)
        f["tasks"] = [titled(t, pr.get("suggest") or [], f["proj"]) for t in f.get("tasks") or []]
        for t in f["tasks"]:
            if t["t"] not in open_t:
                sys.exit(f"not one of her open, agreed to-dos, word for word: {t['t']!r} ({f['proj']})")
        f["link"] = f.get("link") or f["chat"]
        if f["link"] and not f["link"].startswith(LINK):
            sys.exit(f"not a link she can open: {f['link']}")
        if f.get("ready"):
            proof = f.get("proof") or []
            bad = [x for x in proof if not x.startswith(LINK) and not os.path.exists(os.path.expanduser(x))]
            if not proof or bad:
                sys.exit(f"'ready' needs proof that exists: {f['proj']} {bad}")
    also, mine = [], mine or {}
    for a in p.get("also") or []:
        pr = live.get(a.get("proj")) or mine.get(a.get("proj")) or {}  # her own to-do on a project Bosun runs counts too (the Webflow token)
        if not pr or not (a.get("why") or "").strip():
            sys.exit(f"an 'also' task needs a tracked project and why it matters: {a}")
        open_t = {t["t"] for t in pr.get("todos", []) if not t.get("done") and not t.get("dropped") and agreed(t) and (t.get("planned") or "") <= day}  # a day she set wins (Anne, 30 Oct)
        x = titled(a, pr.get("suggest") or [], a["proj"])
        if x["t"] not in open_t:
            sys.exit(f"not one of her open, agreed to-dos, word for word: {x['t']!r}")
        links(a["why"], a["proj"])
        also.append(dict(x, proj=a["proj"], name=a.get("name") or pr["name"], why=a["why"]))
    ids = set()
    for g in p.get("ideas") or []:
        links(g.get("say"), g.get("goal"))
        if not (g.get("goal") or "").strip() or not g.get("picks"):
            sys.exit(f"an idea group needs a goal and picks: {g}")
        for x in g["picks"]:
            if not x.get("id") or x["id"] in ids or not (x.get("t") or "").strip():
                sys.exit(f"bad idea: {x}")
            if len(x["t"].split()) > 8:
                sys.exit(f"an idea's title is 8 words at most, the rest goes in its detail: {x['t']!r}")
            links(x.get("detail"), x["id"])
            ids.add(x["id"])
    h = p.get("headsup") or {}
    for x in h.get("items") or []:
        links(x, "heads-up")
    if h and (not h.get("for") or not h.get("items")):
        sys.exit("a heads-up needs the day it's for and its items")
    return {"focus": focus, "also": also, "ideas": p.get("ideas") or [], "headsup": h, "moves": p.get("moves") or []}


def focus_room(events, day0=480, day1=1020):
    """Free minutes in the working day (meetings merged, gaps of 30 minutes or more), and the focus projects it carries: under 2 hours, 2; under 1, 1."""
    busy = sorted((max(e["s"], day0), min(e["e"], day1)) for e in events if e["e"] > day0 and e["s"] < day1)
    free, t = 0, day0
    for s_, e in busy:
        if s_ - t >= 30:  # as make_briefing.py: a gap under 30 minutes isn't free time
            free += s_ - t
        t = max(t, e)
    free += day1 - t if day1 - t >= 30 else 0
    return free, 3 if free >= 120 else 2 if free >= 60 else 1


def picks(data, mark=False):
    """Ideas she ticked that Bosun hasn't had. Printed; marked sent only with mark=True, after the message to Bosun went out."""
    any_new = False
    for name, fmt in (("picks.jsonl", lambda r: f"- {r.get('co', '')}, {r.get('goal', '')}: {r.get('t', '')} (ticked {r.get('date', '')})"),
                      ("feedback.jsonl", lambda r: f"- Anne said ({r.get('screen', '')}{', on ' + repr(r['item']) if r.get('item') else ''}, {r.get('date', '')}): {r.get('t', '')}")):
        f = os.path.join(data, "front-page", name)
        rows = [json.loads(l) for l in open(f) if l.strip()] if os.path.exists(f) else []
        ackf = os.path.join(data, "front-page", "feedback-ack.jsonl")  # lines Bosun's watcher already put in his chat (fb_watch.sh)
        acked = {json.loads(l).get("ack") for l in open(ackf) if l.strip()} if os.path.exists(ackf) else set()
        new = [r for r in rows if r.get("status") == "for Bosun" and r.get("id") not in acked]  # only what he hasn't had; her ticks and skips (no status) stay for the review
        for r in new:
            print(fmt(r))
            if mark:
                r["status"] = "sent to Bosun"
        any_new = any_new or bool(new)
        if new and mark:
            tmp = f + ".tmp"
            with open(tmp, "w") as w:
                w.write("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows))
            os.replace(tmp, f)
    if not any_new:
        print("no new picks or feedback")


def write(calls, data):
    page, gone = build(calls, data)
    for routine in {g["routine"] for g in gone}:  # mark drops and repeats handled in their routine file
        f = os.path.join(data, "routines", routine + ".json")
        r = json.load(open(f))
        ids = {g["id"] for g in gone if g["routine"] == routine}
        for i in r.get("items", []):
            if i["id"] in ids:
                i["handled"] = True
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(f), suffix=".tmp")
        with os.fdopen(fd, "w") as w:
            json.dump(r, w, indent=2, ensure_ascii=False)
        os.replace(tmp, f)
    d = os.path.join(data, "front-page")
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")  # temp file then move, so the briefing never reads half a page
    with os.fdopen(fd, "w") as f:
        json.dump(page, f, indent=2, ensure_ascii=False)
    os.replace(tmp, os.path.join(d, page["date"] + ".json"))
    with open(os.path.join(d, "dropped.jsonl"), "a") as w:
        for g in gone:
            w.write(json.dumps(dict(g, date=page["date"]), ensure_ascii=False) + "\n")
    print(f"front page {page['date']}: {len(page['items'])} items, {len(gone)} dropped or repeats kept off, {sum(i['to'] == 'desk' for i in page['items'])} on the desk, {len(page['held'])} held")


def _test():
    data = tempfile.mkdtemp()
    os.makedirs(data + "/routines")
    json.dump([{"id": "seo", "name": "Monthly SEO fixes", "status": "tracked", "area": "Work"},
               {"id": "old", "name": "Old", "status": "done"}], open(data + "/projects.json", "w"))
    json.dump({"items": [{"id": "r1", "title": "a", "handled": False}, {"id": "r2", "title": "b", "handled": False},
                         {"id": "r3", "title": "c", "handled": True}]}, open(data + "/routines/side-daily-news-radar.json", "w"))
    json.dump({"items": [{"id": "p1", "title": "d", "handled": False}]}, open(data + "/routines/chief-of-staff-inbox.json", "w"))
    ok = {"date": "2026-10-28", "items": [
        {"id": "r1", "t": "Fitch", "to": "desk", "guess": "Hold it", "yes": {"t": "Check the bond angle", "proj": "small-tasks", "act": "week"}},
        {"id": "r2", "t": "Gold", "to": "brief", "proj": "seo"}], "held": ["p1", "r9"]}
    write(ok, data)
    page = json.load(open(data + "/front-page/2026-10-28.json"))
    assert page["items"][0]["co"] == "Side" and page["items"][0]["yes"] == {"proj": "small-tasks", "projName": "Small tasks", "act": "week", "t": "Check the bond angle"}
    assert page["items"][1]["projName"] == "Monthly SEO fixes" and page["held"] == []
    json.dump({"items": [{"id": "r4", "handled": False}, {"id": "r5", "handled": False}]}, open(data + "/routines/work-monthly-seo.json", "w"))
    write({"date": "2026-10-29", "items": [{"id": "r2", "t": "Gold again", "to": "brief", "proj": "seo"},
                                           {"id": "r4", "t": "Done", "to": "drop", "why": "done"},
                                           {"id": "r5", "t": "New", "to": "brief", "proj": "seo"}]}, data)
    page = json.load(open(data + "/front-page/2026-10-29.json"))
    assert [i["id"] for i in page["items"]] == ["r5"], page  # repeat and drop kept off
    assert [i["handled"] for i in json.load(open(data + "/routines/work-monthly-seo.json"))["items"]] == [True, False]
    for bad in ({"id": "p1", "t": "x", "to": "drop", "why": "y"},  # parked task
                {"id": "r3", "t": "x", "to": "drop", "why": "y"},  # already handled
                {"id": "r1", "t": "x", "to": "drop"},  # no reason
                {"id": "r1", "t": "x", "to": "brief", "proj": "old"},  # not a tracked project
                {"id": "r1", "t": "x", "to": "desk", "guess": "g"},  # no yes
                {"id": "r1", "t": "x", "to": "desk", "guess": "g", "yes": {"proj": "seo", "act": "week"}}):  # yes without its wording
        try:
            build({"date": "2026-10-28", "items": [bad]}, data)
            raise AssertionError(f"accepted {bad}")
        except SystemExit:
            pass
    good = {"focus": [{"proj": "seo", "what": "The monthly fixes", "ready": "Fix list", "proof": [data + "/projects.json"]}],
            "ideas": [{"goal": "Brand awareness", "co": "Work", "picks": [{"id": "i1", "t": "A post"}]}],
            "headsup": {"for": "Monday 2 Nov", "items": ["Paid test goes live"]}}
    write({"date": "2026-10-30", "items": [], "paper": good}, data)
    page = json.load(open(data + "/front-page/2026-10-30.json"))
    assert page["paper"]["focus"][0]["name"] == "Monthly SEO fixes" and page["paper"]["headsup"]["for"] == "Monday 2 Nov"
    talk = {"focus": [{"proj": "seo", "say": "Fixes are due. The [fix list ↗](" + data + "/projects.json) is ready.", "tasks": ["Fix the titles"]}],
            "headsup": {"for": "Monday 2 Nov", "items": ["The test starts."]}}
    pj = json.load(open(data + "/projects.json")); pj[0]["todos"] = [{"t": "Fix the titles", "src": "anne"}, {"t": "Idea from a chat", "added": "2026-10-31"}]
    json.dump(pj, open(data + "/projects.json", "w"))
    pg = build({"date": "2026-10-30", "items": [], "paper": talk}, data)[0]["paper"]
    assert pg["focus"][0]["tasks"] == [{"t": "Fix the titles", "title": "Fix the titles", "detail": ""}]
    assert titled("Export the two reels for the paid test: A and B", ["Export the two reels"], "x") == {"t": "Export the two reels for the paid test: A and B", "title": "Export the two reels", "detail": "For the paid test: A and B"}
    assert titled({"t": "Make a Webflow token so the publish step, the next build, can start", "short": "Make a Webflow token"}, [], "x")["detail"] == "So the publish step, the next build, can start"
    w = titled({"t": "Fix the titles", "detail": "So pages rank. [The list ↗](https://a.b)", "today": False}, [], "x")
    assert w["detail"].startswith("So pages rank") and w["today"] is False
    assert pg["focus"][0]["what"] == "Fixes are due. The fix list ↗ is ready." and pg["focus"][0]["chat"] == ""
    assert "notice" not in pg
    json.dump({"line": "Sign in to Make in Chrome: today's checks can't run without it."}, open(data + "/front-page/tools-2026-10-30.json", "w"))
    assert build({"date": "2026-10-30", "items": [], "paper": talk}, data)[0]["paper"]["notice"].startswith("Sign in to Make")
    for bad in ({"focus": [{"proj": "seo", "say": "x [here](https://a.b)"}]},  # a link that doesn't say what opens
                {"focus": [{"proj": "seo", "say": "x [the list ↗](/nope/list.md)"}]},  # a link to nothing
                {"focus": [{"proj": "seo", "say": "x [the chat ↗](claude://claude.ai/epitaxy/local_0000)"}]},  # not a live chat
                {"focus": [{"proj": "seo", "say": "x", "tasks": ["Fix titles"]}]},  # reworded task
                {"focus": [{"proj": "seo", "say": "x", "tasks": ["Idea from a chat"]}]},  # a task she never agreed
                {"focus": [{"proj": "seo", "say": "x", "tasks": [{"t": "Fix the titles", "short": "Fix the titles of every page on the site now"}]}]},  # title over 8 words
                {"focus": []},  # no focus
                {"focus": [{"proj": "old", "what": "x"}]},  # not tracked
                {"focus": [{"proj": "seo", "what": "x", "ready": "Draft done", "proof": ["/nope/draft.md"]}]},  # ready without proof
                {"focus": [{"proj": "seo", "what": "x", "ready": "Draft done"}]},
                {"focus": [{"proj": "seo", "what": "x \u2014 y"}]},  # em dash
                {"focus": [{"proj": "seo", "what": "x"}], "ideas": [{"goal": "g", "picks": [{"id": "a", "t": "1"}, {"id": "a", "t": "2"}]}]}):  # same id twice
        try:
            build({"date": "2026-10-30", "items": [], "paper": bad}, data)
            raise AssertionError(f"accepted {bad}")
        except SystemExit:
            pass
    assert focus_room([{"s": 600, "e": 900}, {"s": 750, "e": 780}, {"s": 930, "e": 975}, {"s": 990, "e": 1005}]) == (150, 3)
    assert focus_room([{"s": 480, "e": 960}]) == (60, 2) and focus_room([{"s": 480, "e": 1000}]) == (0, 1)
    open(data + "/front-page/picks.jsonl", "w").write('{"id": "i1", "t": "A post", "status": "for Bosun"}\n{"id": "i0", "status": "sent to Bosun"}\n')
    picks(data)
    assert '"for Bosun"' in open(data + "/front-page/picks.jsonl").read()  # printing alone sends nothing
    open(data + "/front-page/feedback.jsonl", "w").write('{"kind": "feedback", "t": "Too many cards", "status": "for Bosun"}\n{"kind": "idea ticked", "t": "x"}\n')
    picks(data, mark=True)
    fb = [json.loads(l) for l in open(data + "/front-page/feedback.jsonl")]
    assert fb[0]["status"] == "sent to Bosun" and "status" not in fb[1]  # her feedback goes once; logged ticks stay as they were
    assert '"for Bosun"' not in open(data + "/front-page/picks.jsonl").read()
    print("ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        _test()
    elif sys.argv[1:] == ["free"]:
        import subprocess
        out = subprocess.run([os.path.expanduser("~/.checkin/venv/bin/python"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "cal.py")], capture_output=True, text=True, timeout=90)
        free, n = focus_room(json.loads(out.stdout)["events"])
        print(f"free today: {free // 60}h{free % 60:02d}; focus projects: up to {n}")
    elif sys.argv[1:2] == ["picks"]:
        picks(os.environ.get("CHECKIN_DIR") or os.path.expanduser("~/.checkin"), mark=sys.argv[2:] == ["--sent"])
    elif sys.argv[1:] == ["write"]:
        write(json.load(sys.stdin), os.environ.get("CHECKIN_DIR") or os.path.expanduser("~/.checkin"))
    else:
        sys.exit(__doc__)
