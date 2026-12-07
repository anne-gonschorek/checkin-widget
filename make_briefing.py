"""Builds the morning briefing from real data: ~/.checkin/projects.json, routine manifests, log.jsonl and today's calendar.

Writes ~/.checkin/briefing.html (briefing-template.html with the data dropped in). Nothing is written by hand,
so what the page says is what the files say. Run: ~/.checkin/venv/bin/python make_briefing.py
"""
import datetime as dt
import glob
import json
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("CHECKIN_DIR", os.path.expanduser("~/.checkin"))
# Your project areas and their colours, from "areas" in ~/.checkin/settings.json (see settings.example.json). One word each; the first is your main area.
def load_settings(d):
    try: return json.load(open(os.path.join(d, "settings.json")))
    except (OSError, ValueError): return {}


def load_areas(d):
    return load_settings(d).get("areas") or {"Work": "#549e45", "Clients": "#6b94d1", "Side": "#d97857", "Personal": "#c4b5ff"}
AREAS = load_areas(DATA)
MAIN = next(iter(AREAS), "")
DAY0, DAY1 = 480, 1020  # work hours 08:00 to 17:00

today = dt.date.fromisoformat(os.environ["CHECKIN_TODAY"]) if os.environ.get("CHECKIN_TODAY") else dt.date.today()  # CHECKIN_TODAY: try another day, e.g. a Monday
monday = today - dt.timedelta(days=today.weekday())
last_monday = monday - dt.timedelta(days=7)
iso = lambda d: d.isoformat()


def first_sentence(t, n=120):
    t = (t or "").strip()
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    s = m.group(1) if m else t
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def gist(t, n=58):
    """One short line: drops a leading date ("Mon 26 Oct: "), stops at the first clause break."""
    t = re.sub(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w* \d{1,2} \w{3}:?\s*", "", (t or "").strip())
    t = re.split(r"[;:(]| - | – ", t)[0].strip().rstrip(",.")
    t = re.sub(r"(?i)^ask anne (if|whether) ", "check whether ", t)  # written to her, not about her
    t = re.sub(r"(?i)^sit with anne and ", "", re.sub(r"\s+with Anne\b", "", t)).replace("Anne", "you")
    t = t[:1].upper() + t[1:]
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


PUBLISH = re.compile(r"(?i)\b(schedule|send|post|publish|go live|live page|webflow|paste|embed|upload|share|launch|list size|mailchimp|ads manager|paid test|boost)")
ADMIN = re.compile(r"(?i)\b(log|chase|invoice|book|screenshots?|skip rates?|result|tracker|check rules|reflection|learning review)\b")


WAITING = re.compile(r"(?i)^\s*(wait(ing)?\s+(for|on|until)|await(ing)?\b|pending\b)")


def stage(t):
    """Where a to-do sits: waiting on someone else, admin around the thing, getting it out, or making it. The scan and /track can set it exactly.
    Waiting comes first: a "Wait for…" line is never hers to do, so it's never "make" or "needs you" (Anne, 28 Oct)."""
    return "waiting" if WAITING.search(t) else "admin" if ADMIN.search(t) else "publish" if PUBLISH.search(t) else "make"


def level(t):
    """A to-do's level: waiting wording wins over a stored stage (a "Wait for…" stored as admin must not reach the postbox)."""
    return "waiting" if WAITING.search(t["t"]) else t.get("stage") or stage(t["t"])


def agreed(t):  # Anne, 29 Oct: the briefing shows only to-dos she agreed to. Every path where she adds one sets a src
    return bool(t.get("src")) or (t.get("added") or "") < "2026-10-30"  # (briefing, widget, close); older ones stay as they were


assert agreed({"t": "a"}) and agreed({"t": "a", "added": "2026-10-29"}) and agreed({"t": "a", "added": "2026-11-02", "src": "anne"})
assert not agreed({"t": "a", "added": "2026-10-30"})  # added by a chat or the scan: an idea, not her list


def short(t, n=90):
    t = (t or "").strip()
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def load_projects():  # a fresh read each time; an empty list on the first run
    f = os.path.join(DATA, "projects.json")
    return json.load(open(f)) if os.path.exists(f) else []


projects = load_projects()
rows = []
for p in projects:
    if p.get("status") not in ("tracked", "proposed"):
        continue
    state = p.get("state", "")
    live_wait = [w for w in p.get("waiting_on", []) if not w.get("dropped")]  # a dropped waiting item is kept, dated, and skipped
    waiting = bool(live_wait) or "wait" in state.lower()[:60]
    touched = p.get("last_touched") or "2000-01-01"
    group = ("new" if p["status"] == "proposed" else "waiting" if waiting
             else "moved" if touched >= iso(last_monday) else "quiet")
    open_todos = [t for t in p.get("todos", []) if not t.get("done") and not t.get("dropped") and agreed(t)]
    if p["id"] in ("morning-briefing", "small-tasks"):
        continue  # she's in the one; the other is loose tasks, shown as tasks, not a project
    sug = p.get("suggest") or []
    left = [{"t": t["t"], "due": t.get("due", ""), "stage": level(t), "suggest": any(t["t"].startswith(x) for x in sug)} for t in open_todos if not t["t"].lower().startswith("each month")]
    done = [t["t"] for t in p.get("todos", []) if t.get("done") and not t.get("dropped")][-4:]  # a dropped task isn't "already done"
    score = (3 if p.get("active_week") == iso(last_monday) else 0) + (2 if any(t.get("due") and t["due"] <= iso(today) for t in open_todos) else 0) + (1 if group == "moved" else 0) - (2 if group == "quiet" else 0)
    rows.append({"summary": p.get("summary") or first_sentence(state, 200), "test": p.get("test"), "left": left, "done": done, "score": score,
        "id": p["id"], "name": p["name"], "area": (p.get("area") or "").split(" ")[0], "kind": p.get("kind") or "",
        "now": first_sentence(state), "next": re.sub(r"(?i)^ask anne (if|whether) ", "Check whether ", p.get("next") or "").replace("Anne", "you"),  # full text, as "due": the page wraps it "gist": gist(p.get("next")) or gist(state), "group": group,
        "touched": touched, "recurring": p.get("cadence") or "",
        "lastWeek": p.get("active_week") == iso(last_monday), "thisWeek": p.get("active_week") == iso(monday),
        "agent": short(p.get("agent_job"), 110), "agentGist": gist(p.get("agent_job"), 70), "link": p.get("session_link") or "",
        "due": [{"t": t["t"], "due": t["due"], "stage": level(t)} for t in open_todos if t.get("due") and t["due"] <= iso(today)],  # never ahead of its day (Anne, 30 Oct)
        "waiting": [w.get("who", "") + ": " + w.get("what", "") for w in live_wait],
    })

AREA = {p["id"]: (p.get("area") or "").split(" ")[0] for p in projects}  # which company each project is for
# Routine asks that need Anne, attached to their project when they name one.
asks, unhandled = [], set()
for f in glob.glob(os.path.join(DATA, "routines", "*.json")):
    try:
        m = json.load(open(f))
    except Exception:
        continue
    for i in m.get("items", []):
        if not i.get("handled"):
            unhandled.add(i["id"])
        if i.get("kind") in ("dec", "use") and not i.get("handled"):
            title = i["title"]
            if "radar" in f:  # news: a decision to make, not a fact to read
                title = "Post about it or skip: " + title[:1].lower() + title[1:]
            elif not re.match(r"(?i)^(add|approve|build|check|choose|confirm|decide|do|drop|fill|find|fix|go|log|make|open|pick|post|read|run|save|say|send|set|share|sign|start|strip|work|write)\b", title):
                title = "Look at: " + title[:1].lower() + title[1:]
            co = AREA.get(i.get("project", "")) or next((c for c in AREAS if c.lower() in f), "Personal")
            asks.append({"id": i["id"], "project": i.get("project", ""), "co": co, "stage": stage(title) if stage(title) != "make" else "admin", "kind": i["kind"], "t": title, "sub": short(i.get("sub", ""), 110), "routine": os.path.basename(f)[:-5], "open": i.get("open", "")})  # where it waits: the paper links it
lr = os.path.join(DATA, "learning-review.json")
if os.path.exists(lr):
    r = json.load(open(lr))
    ticked = {t["t"] for p in projects for t in p.get("todos", []) if t.get("done")}  # she did it already this week: don't ask again
    if r.get("date", "") >= iso(last_monday) and r.get("headline", "") not in ticked:
        asks.append({"id": "review-" + r["date"], "project": "project-workflow", "co": "Personal", "kind": "dec", "t": r.get("headline", "Weekly learning review"), "sub": "from the Friday learning review", "routine": "weekly-learning-review"})

# This morning's front page (front_page.py), when the sort ran: rows already handled drop off, so reopening the
# briefing never shows or saves them twice, and its items and held asks leave the plain routine list.
front = None
fp = os.path.join(DATA, "front-page", iso(today) + ".json")
if os.path.exists(fp) and today.weekday() != 0:  # Monday has no "since" step, so a Monday paper would be applied unseen
    page = json.load(open(fp))
    front = [x for x in page.get("items", []) if x["id"] in unhandled] or None  # all handled: no paper, not an empty one
    skip = {x["id"] for x in page.get("items", [])} | set(page.get("held", []))
    asks = [a for a in asks if a["id"] not in skip]

# The paper she reads first (her template, 30 Oct): today's focus, the agents' ideas, a heads-up for the next working day.
# The sort writes it; when it didn't run (always on a Monday, the sort runs Tue to Fri) it's built here from the files,
# and on a Monday the heads-up she got on Friday comes back as today's reminders.
def next_workday(d):
    return d + dt.timedelta(days=3 if d.weekday() == 4 else 2 if d.weekday() == 5 else 1)


def day_name(d):
    return d.strftime("%A ") + str(d.day) + d.strftime(" %b")


def due_on(day):  # agreed, open to-dos due or planned that day, by project
    out = {}
    for p in projects:
        if p.get("status") != "tracked" and p["id"] != "small-tasks":
            continue
        for t in p.get("todos", []):
            if not t.get("done") and not t.get("dropped") and agreed(t) and day in (t.get("due"), t.get("planned")) and level(t) != "waiting":
                xs = out.setdefault(p["id"], [])
                if not any(x[:40].lower() == t["t"][:40].lower() for x in xs):  # the same to-do saved twice, once cut short
                    xs.append(t["t"])
    return out


def auto_paper():
    by = {p["id"]: p for p in projects}
    focus = []
    for pid, xs in sorted(due_on(iso(today)).items(), key=lambda kv: -len(kv[1])):
        p = by[pid]
        if pid == "small-tasks":
            continue
        focus.append({"proj": pid, "name": p["name"], "what": p.get("summary") or first_sentence(p.get("state"), 200),
                      "today": xs, "link": p.get("session_link") or ""})
    friday = None
    if today.weekday() == 0:
        prev = os.path.join(DATA, "front-page", iso(today - dt.timedelta(days=3)) + ".json")
        if os.path.exists(prev):
            friday = (json.load(open(prev)).get("paper") or {}).get("headsup") or None
    nxt = next_workday(today)
    items = [by[pid]["name"] + ": " + "; ".join(xs) if pid != "small-tasks" else "; ".join(xs) for pid, xs in due_on(iso(nxt)).items()]
    notice = ("There's no overnight sort on Mondays yet, so this is made from your lists, with Friday's heads-up." if today.weekday() == 0
              else "The overnight sort didn't run, so this is made from your lists.")  # say why it's thinner, never a silent fallback
    return {"focus": focus, "ideas": [], "headsup": {"for": day_name(nxt), "items": items} if items else {},
            "friday": friday, "auto": True, "notice": notice}


paper = None
if os.path.exists(fp):
    paper = json.load(open(fp)).get("paper")
paper = paper or auto_paper()


def follow(paper, projects, day):
    """Her edits win over the overnight paper (Anne, 30 Oct): a task she reworded shows her words, one she deleted or
    finished goes, one she moved to another day leaves today's paper. Matched by text, or by the words she replaced (was_t)."""
    by = {p["id"]: p.get("todos", []) for p in projects}
    def live(pid, t):
        xs = [x for x in by.get(pid, []) if x.get("t") == t or x.get("was_t") == t]
        x = next((x for x in xs if not x.get("done")), None)
        if not x or x.get("dropped") or (x.get("planned") or day) > day:
            return None
        return x
    def fix(pid, k):
        x = live(pid, k["t"])
        if x and x["t"] != k["t"]:
            k.update(t=x["t"], title=x["t"], detail="")
        return x is not None
    for f in paper.get("focus", []):
        f["tasks"] = [k for k in f.get("tasks", []) if fix(f.get("proj"), k)]
    paper["also"] = [k for k in paper.get("also", []) if fix(k.get("proj"), k)]
    return paper


_ps = [{"id": "a", "todos": [{"t": "New words", "was_t": "Old words", "done": False}, {"t": "Gone", "done": True, "dropped": "2026-10-30"},
                             {"t": "Later", "done": False, "planned": "2026-11-02"}]}]
_pp = follow({"focus": [{"proj": "a", "tasks": [{"t": "Old words", "title": "Old"}, {"t": "Gone"}, {"t": "Later"}]}], "also": []}, _ps, "2026-10-30")
assert _pp["focus"][0]["tasks"] == [{"t": "New words", "title": "New words", "detail": ""}]
paper = follow(paper, load_projects(), iso(today))


def week_focus(paper, projects, mine, monday_iso):
    """Anne, 24 Nov: "really all active projects if we haven't picked any for the week then all projects that aren't done".
    The paper's focus always holds this week's few, or with none picked every project that's going; ones the paper
    didn't mention are added with their next step in her words (mine.json) or the agents' cleaned line."""
    going = [p for p in projects if p.get("status") == "tracked" and p["id"] != "small-tasks"]
    picked = [p for p in going if p.get("active_week") == monday_iso]
    want = picked or going
    paper["week"] = "picked" if picked else "none"
    focus = paper.setdefault("focus", [])
    have = {f.get("proj") for f in focus}
    for p in want:
        if p["id"] not in have:
            her = (mine.get(p["id"]) or {}).get("line")
            line = her or clean(p.get("next") or "") or first_sentence(p.get("state"), 200)
            bad = None if her else SYSTEM.search(line)  # a line in words she never uses gives way to a prompt to put it in hers (must-never 2)
            name_bad = SYSTEM.search(p.get("name") or "")  # a name like that keeps its line and gets a small rename prompt
            focus.append({"proj": p["id"], "name": p.get("name") or p["id"], "what": "" if bad else line, "fix": bad.group(0) if bad else "",
                          "renameWord": name_bad.group(0) if name_bad else "", "tasks": [], "chat": p.get("session_link") or ""})
    return paper


from make_projects import SYSTEM, clean  # the same cleaning the projects page uses: links as words, no file paths
_wf = week_focus({"focus": [{"proj": "a", "tasks": []}]}, [{"id": "a", "status": "tracked"}, {"id": "lab", "name": "Social lab", "status": "tracked", "next": "Pick the reels"},
                 {"id": "old", "status": "done"}, {"id": "small-tasks", "status": "tracked"}], {"lab": {"line": "Finish this week's reel scheduling"}}, "2026-11-23")
assert [f["proj"] for f in _wf["focus"]] == ["a", "lab"] and _wf["focus"][1]["what"] == "Finish this week's reel scheduling"  # none picked: every project that's going
_wf = week_focus({"focus": []}, [{"id": "a", "status": "tracked", "active_week": "2026-11-23"}, {"id": "b", "status": "tracked"}], {}, "2026-11-23")
assert [f["proj"] for f in _wf["focus"]] == ["a"] and _wf["week"] == "picked"  # picked: just this week's few
_wf = week_focus({"focus": []}, [{"id": "s", "name": "SEO", "status": "tracked", "next": "Work from card 1"}, {"id": "l", "name": "Lab loop", "status": "tracked", "next": "Schedule the reels"}], {}, "2026-11-23")
assert _wf["focus"][0]["what"] == "" and _wf["focus"][0]["fix"] == "card" and _wf["week"] == "none"
assert _wf["focus"][1]["what"] == "Schedule the reels" and _wf["focus"][1]["renameWord"] == "loop"  # a bad name keeps its line
_mine = {}
try:
    _mine = json.load(open(os.path.join(DATA, "mine.json")))
except (OSError, ValueError):
    pass
paper = week_focus(paper, load_projects(), _mine, iso(monday))
picked = set()  # ideas she already sent on
if os.path.exists(os.path.join(DATA, "front-page", "picks.jsonl")):
    for l in open(os.path.join(DATA, "front-page", "picks.jsonl")):
        try:
            picked.add(json.loads(l)["id"])
        except (ValueError, KeyError, TypeError):
            pass
paper["sent"] = sorted(picked)
paper["nextDay"] = day_name(next_workday(today))

# Free time today, 08:00 to 17:00, from the calendar (meetings merged so overlaps don't count twice).
free, meetings, blocks = [], [], []
try:
    cache = os.path.join(DATA, "cal-cache.json")  # the widget's own once-a-day fetch, as the card uses: opens in under 3 s, not 7 (test 1, 30 Oct)
    if os.path.exists(cache) and dt.date.fromtimestamp(os.path.getmtime(cache)) == today:
        cal = json.load(open(cache))
    else:
        out = subprocess.run([os.path.expanduser("~/.checkin/venv/bin/python"), os.path.join(HERE, "cal.py")], capture_output=True, text=True, timeout=60)
        cal = json.loads(out.stdout)
    ev = cal["events"]
    busy = sorted((max(e["s"], DAY0), min(e["e"], DAY1)) for e in ev if e["e"] > DAY0 and e["s"] < DAY1)
    merged = []
    for s, e in busy:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    t = DAY0
    for s, e in merged:
        if s - t >= 30:
            free.append([t, s])
        t = max(t, e)
    if DAY1 - t >= 30:
        free.append([t, DAY1])
    meetings = [{"s": e["s"], "e": e["e"], "t": e["t"]} for e in sorted(ev, key=lambda x: x["s"])]
    # Her own blocks (nobody else invited) become suggestions, unless the title names no task ("Busy", "Focus time").
    GENERIC = re.compile(r"(?i)^\s*(busy|focus( time)?|deep work|block(ed)?|hold|lunch|ooo|out of office|meeting[- ]free|no meetings)(\s+(mon|tues|wednes|thurs|fri)day)?\s*$")  # the whole title, so "Focus: FFP deck" still counts
    blocks = [{"s": max(b["s"], DAY0), "e": min(b["e"], DAY1), "t": b["t"].strip()} for b in cal.get("focus", [])
              if b.get("t") and not GENERIC.match(b["t"]) and b["e"] > DAY0 and b["s"] < DAY1]
except Exception:
    free = None  # calendar unavailable: the page says so rather than guessing

# Carried: open to-dos planned for an earlier day or moved to today by "not today", from any project, small tasks included.
carried = [{"pid": p["id"], "name": p["name"], "co": (p.get("area") or "").split(" ")[0], "t": t["t"], "planned": t["planned"], "stage": level(t)}
           for p in projects if p.get("status") in ("tracked", "proposed") or p["id"] == "small-tasks"
           for t in p.get("todos", []) if not t.get("done") and not t.get("dropped") and t.get("planned") and t["planned"] <= iso(today)]

# Her open small tasks, so any can go on today's list, not only the ones already planned (29 Oct).
small = [{"t": t["t"], "due": t.get("due", ""), "stage": level(t)} for p in projects if p["id"] == "small-tasks"
         for t in p.get("todos", []) if not t.get("done") and not t.get("dropped") and agreed(t)]

# The postbox: Bosun's small asks (admin-level to-dos) she hasn't put on a day's list. The widget shows them from the drawer bar.
postbox = sum(1 for p in projects if p.get("status") == "tracked" or p["id"] == "small-tasks"
              for t in p.get("todos", []) if not t.get("done") and not t.get("dropped") and not t.get("planned") and (level(t)) == "admin")

# Questions chats are waiting on her for, kept live by ~/.claude/hooks/waiting.py (17 Nov): oldest first, each with its chat link.
try:
    waiting = sorted((json.loads(l) for l in open(os.path.join(DATA, "waiting.jsonl")) if l.strip()), key=lambda r: r.get("at", ""))
except Exception:
    waiting = []

# The paper's first screen at a glance (Bosun for Anne, 30 Nov: "a WALL of text, I can't easily just get context"):
# every running project as one short row, needs-you first, then this week's, then the rest (her drawer pick, "C, needs
# you first"). Detail opens on a tap. Hard caps so a row can never become a paragraph again.
STANDS_MAX, ACT_MAX = 48, 96  # 48: one line at the paper's width (~370px at 15px); 96: her one action fits on two


NOT_HERS = re.compile(r"(?i)\b(gather|scan|routine|agent|loop|card)\b")  # words from the system's side, not hers


def unit(t, n):
    """A whole short line or nothing: the first sentence, else its first clause, if it fits; never cut mid-way (qc, 30 Nov)."""
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t or "")
    t = re.sub(r"(?:claude|https?)://\S+", "", t)
    t = re.sub(r"^(?:[\w&'-]+ )?[\w&'-]+: ", "", re.sub(r"\s+", " ", t).strip())  # "Call analysis: say yes" -> "say yes"
    for part in (re.split(r"(?<=[.!?])\s", t)[0], re.split(r"[;:(]| - | – |, (?:then|and|so|but|with|which)\b|\. ", t)[0]):
        part = re.sub(r"\s*\([^)]*\)?\s*$", "", part.strip().rstrip(",;:. ")).strip().rstrip(",;:. ")
        if part and len(part) <= n and not SYSTEM.search(part) and not NOT_HERS.search(part):
            return part[:1].upper() + part[1:]
    return ""


cap = unit


def stands(state, summary=""):
    """Where a project stands, in a few words: the first whole clause of its state, else of its summary, that fits; never cut (tiles, 30 Nov)."""
    for src in (state, summary):
        t = re.sub(r"^\d{1,2} \w{3}( \d{4})?:\s*", "", (src or "").strip())
        for sent in re.split(r"(?<=[.!?])\s+", t):
            part = re.split(r"[;(]| - | – |, (?:the|so|but|and|with|which|as)\b", sent)[0]  # a sentence's own opening, never a mid-sentence scrap
            if re.search(r"(?i)\b(yesterday|tonight|this morning)\b", part):
                continue  # a relative day in an old note is wrong by morning
            u = unit(part, STANDS_MAX)
            if u and len(u.split()) >= 4 and u.count("(") == u.count(")"):
                return u
    return ""


def ago(d):
    n = (today - dt.date.fromisoformat(d)).days if d else 999
    return ("today" if n <= 0 else f"{n}d ago") if n < 7 else f"{n}d quiet"


def glance(projects, waiting, mine, paper, monday_iso):
    focus = {f.get("proj"): f for f in paper.get("focus", [])}
    sid = lambda link: (link or "").rsplit("/", 1)[-1]
    going = [p for p in projects if p.get("status") == "tracked" and p["id"] not in ("small-tasks", "morning-briefing")]
    by_sess = {sid(p.get("session_link")): p["id"] for p in going if p.get("session_link")}
    by_sess.update({c: p["id"] for p in going for c in p.get("chats") or []})  # other chats a project owns, listed by id in the tracker (never guessed from titles)
    by_name = {(p.get("name") or "").lower(): p["id"] for p in going}
    need, sug, week, rest, asked, loose = [], [], [], [], set(), []  # needs you: real questions only; the agents' steps sit apart (must-never 1)
    for w in waiting:  # a chat's open question: tied to its project by session id or a project field, never by guessing from titles
        title = re.sub(r"\s*\((personal|work) account\)$", "", w.get("title") or "")
        pid = w.get("project") or by_sess.get(w.get("session")) or by_name.get(title.lower())  # exact name only: no guessing
        if not pid:
            loose.append({"name": title or "A chat", "act": unit(w.get("ask"), ACT_MAX) or "A question for you", "age": ago((w.get("at") or "")[:10]), "open": w.get("link", "")})
            continue
        asked.add(pid)
        name = next((p["name"] for p in going if p["id"] == pid), None) or re.sub(r"\s*\((personal|work) account\)$", "", w.get("title") or "A chat")
        need.append({"id": pid or "ask-" + (w.get("session") or ""), "name": name, "kind": "ask", "act": cap(w.get("ask"), ACT_MAX), "age": ago((w.get("at") or "")[:10]), "open": w.get("link", ""), "co": AREA.get(pid, "") if pid else "",
                     "stands": (lambda q: unit(q.get("glance"), STANDS_MAX) or stands(q.get("state"), q.get("summary")))(next((p for p in going if p["id"] == pid), {}))})
    for p in sorted(going, key=lambda p: p.get("last_touched") or "", reverse=True):
        her = (mine.get(p["id"]) or {}).get("line")
        f = focus.get(p["id"]) or {}
        today_n = len([k for k in f.get("tasks", []) if k.get("today") is not False])
        row = {"id": p["id"], "name": p.get("name") or p["id"], "co": (p.get("area") or "").split(" ")[0], "stands": unit(p.get("glance"), STANDS_MAX) or stands(p.get("state"), p.get("summary")),  # her tile line: the tracker's short glance line first
               "age": ago(p.get("last_touched")), "open": p.get("session_link") or "", "steps": today_n,
               "rename": (SYSTEM.search(p.get("name") or "") or [""])[0]}  # a name in the agents' words gets a small rename prompt, as the paper does
        if her:
            row.update(kind="mine", act=cap(her, ACT_MAX))
        elif p.get("waiting") == "anne" and p["id"] not in asked:
            nx = clean(p.get("next") or "")
            row.update(kind="sug", act="" if SYSTEM.search(nx) else cap(nx, ACT_MAX))  # the agents' step: a reminder, never hers (27 Nov)
        if p["id"] in asked:
            continue  # it's already up top with its chat's question
        (need if row.get("kind") == "ask" else sug if row.get("kind") == "sug" and row.get("act") else week if p.get("active_week") == monday_iso else rest).append(row)
    for r in need + sug + week + rest:
        r["co"] = "" if r.get("co") in (MAIN, "") else r["co"]  # most are the main area: tag only the others, so the tag means something
    return {"asks": loose, "need": need, "sug": sug, "week": week, "rest": rest}


_g = glance([{"id": "a", "name": "A", "status": "tracked", "waiting": "anne", "next": "x" * 300, "state": "17 Nov: two new beliefs are in; more", "last_touched": iso(today)},
             {"id": "b", "name": "B", "status": "tracked", "session_link": "claude://x/local_1", "state": "Fine"},
             {"id": "c", "name": "C", "status": "tracked", "active_week": "2026-11-23", "state": "Phase 2 card done"}],
            [{"session": "local_1", "ask": "Which one? " * 30, "title": "B chat (personal account)", "at": "2026-11-24T10:00"}, {"session": "local_9", "ask": "Yes?", "title": "Other (personal account)"}],
            {}, {"focus": []}, "2026-11-23")
assert [r["id"] for r in _g["need"]] == ["b"] and _g["asks"][0]["name"] == "Other" and [r["id"] for r in _g["week"]] == ["c"]  # an unlinked ask is a question, not a project
assert [r["id"] for r in _g["rest"]] == ["a"] and not _g["sug"] and _g["rest"][0]["stands"] == "Two new beliefs are in" and _g["week"][0]["stands"] == ""  # no whole short action: not "needs you"; system words never reach her
assert unit("Call analysis: say yes to the key (2 minutes). Then more", 96) == "Say yes to the key" and unit("x" * 120, 96) == ""
assert stands("February is decided: two-pot (decision log)") == "February is decided: two-pot"
def check_caps(g):  # the cap: a row can never be a paragraph again, and nothing is cut off mid-way
    for r in [r for k in g.values() for r in k]:
        assert len(r.get("stands", "")) <= STANDS_MAX and len(r.get("act", "")) <= ACT_MAX and len(r["name"]) <= 60, r
        assert "…" not in r.get("stands", "") + r.get("act", ""), r


check_caps(_g)

GLANCE = glance(load_projects(), waiting, _mine, paper, iso(monday))
check_caps(GLANCE)  # on the real data too: a too-long line fails the build, it never reaches her
for _r in rows:  # the today step's reminder: one whole step in plain words, or none
    _r["reminder"] = unit(_r["next"], ACT_MAX)
log = [json.loads(l) for l in open(os.path.join(DATA, "log.jsonl")) if l.strip()] if os.path.exists(os.path.join(DATA, "log.jsonl")) else []  # first run: no check-ins yet
last_day = max((r["date"] for r in log if r["date"] < iso(today)), default="")
last = {r["slot"]: r for r in log if r["date"] == last_day}

data = {"today": iso(today), "weekday": today.strftime("%A"), "monday": iso(monday), "isMonday": today.weekday() == 0,
        "projects": rows, "areas": AREAS, "name": load_settings(DATA).get("name", ""), "glance": GLANCE, "asks": asks, "front": front, "paper": paper, "free": free, "meetings": meetings, "blocks": blocks, "postbox": postbox, "waiting": waiting, "carried": carried, "small": small,
        "lastDay": last_day, "lastMission": last.get("am", {}).get("mission", ""), "lastDone": last.get("pm", {}).get("mission_done", "")}
html = open(os.path.join(HERE, "briefing-template.html")).read().replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))  # a "</script>" in a headline can't end the script
tmp = os.path.join(DATA, "briefing.html.tmp")
open(tmp, "w").write(html)
os.replace(tmp, os.path.join(DATA, "briefing.html"))
print(f"briefing: {len(rows)} projects, {len(asks)} asks, free {free}")
