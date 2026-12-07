"""Builds the projects page (the ridge) from ~/.checkin/projects.json and ~/.checkin/mine.json into ~/.checkin/projects.html.
The widget runs it each time the page opens. Status and this week's few live in projects.json (her taps and /track write them);
her own line, note and place on the hill live in mine.json, which only her taps write (PLAN-projects-redesign.md).
Self-check: python make_projects.py --test
"""
import datetime, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
# Your project areas and their colours, from "areas" in ~/.checkin/settings.json (see settings.example.json). One word each; the first is your main area.
def load_settings(d):
    try: return json.load(open(os.path.join(d, "settings.json")))
    except (OSError, ValueError): return {}


def load_areas(d):
    return load_settings(d).get("areas") or {"Work": "#549e45", "Clients": "#6b94d1", "Side": "#d97857", "Personal": "#c4b5ff"}
DATA = os.environ.get("CHECKIN_DIR", os.path.expanduser("~/.checkin"))
SYSTEM = re.compile(r"(?i)\b(loop|phase \d|step \d|card|agent \d|v\d)\b|\.(?:md|js)\b|https?://|localhost")  # words she never uses (must-never 2)
BAND = {"uphill": (0.08, 0.42), "downhill": (0.58, 0.92)}  # until she places a project, its kind picks a side of the hill and they spread along it


def load(path, empty):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return empty


def clean(t):
    """A line as she'd read it: links as their words, no raw links or file paths, the first sentence or two (her 23 Nov to-dos note)."""
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t or "")  # [words](link) -> words
    t = re.sub(r"(?:claude|https?)://\S+|localhost:\S+", "", t)
    t = re.sub(r"(?:~?/)?(?:[\w.-]+/)+[\w.-]+\.(?:md|html|json|py|csv|png|jpg)\b|\b[\w.-]+\.(?:md|json|py)\b", "", t)
    t = re.sub(r"\s*[·:;,]?\s*(?:chat|file|gathered file|link)\s*(?=[·;,.]|$)", "", t)
    t = re.sub(r"\s*·\s*(?=$|[.;,])", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ·;,-")
    t = re.sub(r"^(?:[\w&'-]+ ){0,3}[\w&'-]+(?: step \d+)?: ", "", t)  # "Benefits survey: say yes…" -> "say yes…": the project name is already above it
    t = t[:1].upper() + t[1:]
    if len(t) > 160:  # never cut a sentence: the first one if it fits, else nothing and she's asked to put it in her words
        cut = re.match(r"(.{20,200}?[.!?])(\s|$)", t)
        t = cut.group(1) if cut else ""
    return t


def company(area, areas=None):
    a = (area or "").split(" ")[0]
    return a if a in (areas or load_areas(DATA)) else "Other"


def page_data(projects, mine, today):
    monday = (today - datetime.timedelta(days=today.weekday())).isoformat()
    rows = []
    for p in projects:
        st = p.get("status")
        if st not in ("tracked", "proposed", "paused", "stopped"):
            continue
        m = mine.get(p.get("id"), {})
        line = m.get("line") or clean(p.get("next"))
        lt = p.get("last_touched")
        quiet = None
        try:
            quiet = (today - datetime.date.fromisoformat(lt)).days if lt else None
        except ValueError:
            pass
        link = p.get("session_link") or p.get("folder") or ""
        rows.append({
            "id": p["id"], "n": p.get("name") or p["id"], "co": company(p.get("area")), "st": st,
            "place": m["place"] if isinstance(m.get("place"), (int, float)) else None, "placed": isinstance(m.get("place"), (int, float)), "kind": p.get("kind"),
            "line": line, "herLine": bool(m.get("line")), "note": m.get("note", ""),
            "link": link, "few": p.get("active_week") == monday, "quiet": quiet is not None and quiet >= 14, "days": quiet,
            "why": (SYSTEM.search((p.get("name") or "") + " " + line) or [None])[0] or ("" if line else "no line"),
        })
    for k, (lo, hi) in list(BAND.items()) + [(None, (0.44, 0.56))]:
        for on_hill in (True, False):  # spread the flags on the hill evenly; the rest get a place for when she brings them back
            group = [r for r in rows if r["place"] is None and (r["st"] == "tracked") == on_hill and (r["kind"] if r["kind"] in BAND else None) == k]
            for i, r in enumerate(group):
                r["place"] = round(lo + (hi - lo) * (i + 0.5) / len(group), 3)
    for r in rows:
        del r["kind"]
    return {"today": today.isoformat(), "monday": monday, "projects": rows}


def build(today=None):
    today = today or datetime.date.today()
    data = page_data(load(os.path.join(DATA, "projects.json"), []), load(os.path.join(DATA, "mine.json"), {}), today)
    data["areas"] = load_areas(DATA)
    tpl = open(os.path.join(HERE, "projects-template.html")).read()
    out = tpl.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    tmp = os.path.join(DATA, "projects.html.tmp")
    open(tmp, "w").write(out)
    os.replace(tmp, os.path.join(DATA, "projects.html"))


if __name__ == "__main__" and "--test" in sys.argv:
    d = datetime.date(2026, 11, 25)  # a Wednesday; its Monday is 23 Nov
    ps = [{"id": "a", "name": "Social lab weekly loop", "area": "Work", "status": "tracked", "kind": "downhill", "next": "Pick the reel", "active_week": "2026-11-23", "last_touched": "2026-11-24"},
          {"id": "b", "name": "Site speed", "area": "Work — web", "status": "paused", "next": "Rewritten by the scan", "last_touched": "2026-10-29"},
          {"id": "c", "name": "Old", "status": "done"}, {"id": "e", "name": "Idea", "area": "Clients", "status": "proposed", "kind": "uphill"}]
    r = {x["id"]: x for x in page_data(ps, {"b": {"line": "Fix the two slow scripts", "note": "Leave fonts", "place": 0.2}}, d)["projects"]}
    assert set(r) == {"a", "b", "e"}  # done projects are off the page
    assert r["a"]["few"] and r["a"]["place"] == 0.75 and r["a"]["why"] == "loop" and not r["a"]["placed"]  # "loop" asks her to rename
    assert r["b"]["line"] == "Fix the two slow scripts" and r["b"]["herLine"] and r["b"]["place"] == 0.2 and r["b"]["quiet"] and r["b"]["co"] == "Work"
    assert r["e"]["place"] == 0.25 and not r["e"]["few"] and r["e"]["co"] == "Clients"
    raw = "Social lab step 1: upload last week's reel screenshots (16 to 20 Nov) so the analysis can start; gathered file weekly/2026-11-23-gathered.md · chat claude://claude.ai/epitaxy/local_00000000-0000-0000-0000-000000000000"
    c = clean(raw)
    assert "claude://" not in c and ".md" not in c and c.startswith("Upload") and c.endswith("so the analysis can start"), c
    assert clean("Approve the grid. [Open the grid ↗](http://localhost:3020/x) (with the app running)") == "Approve the grid. Open the grid ↗ (with the app running)"
    assert clean("Benefits survey: " + "say yes or no to swapping the line " * 8) == ""  # too long with no sentence end: no cut-off text
    assert clean("Q3 Exco report: read the Work chapter") == "Read the Work chapter"
    print("projects ok")
elif __name__ == "__main__":
    build()
