"""Writes a routine's item list for the morning briefing: ~/.checkin/routines/<task-id>.json.

Usage: echo '{"next_run": "2026-10-28T03:00", "items": [...]}' | python3 routine_manifest.py <task-id>
Each item: {id, project, kind: dec|use|fyi, title, sub, open}. "handled" is set later by the widget.
  dec = needs you, use = use today, fyi = for info (shown only as a count).
Merge rule: an unhandled dec or use item from an earlier run stays (and wins over a new item with the
same id) until it's handled; handled items and old fyi items drop off. A skip week doesn't call this.
CHECKIN_DIR overrides ~/.checkin, as in the widget. Run with no arguments for the self-check.
"""
import datetime, json, os, sys, tempfile

KINDS = {"dec", "use", "fyi"}


def merge(old_items, new_items):
    kept = [i for i in old_items if i.get("kind") != "fyi" and not i.get("handled")]
    ids = {i["id"] for i in kept}
    for i in new_items:
        if i["kind"] not in KINDS or not i.get("id") or not i.get("title"):
            sys.exit(f"bad item: {i}")
        if i["id"] not in ids:
            kept.append({"id": i["id"], "project": i.get("project", ""), "kind": i["kind"], "title": i["title"],
                         "sub": i.get("sub", ""), "open": i.get("open", ""), "handled": False})
    return kept


def write(task, payload):
    d = os.path.join(os.environ.get("CHECKIN_DIR") or os.path.expanduser("~/.checkin"), "routines")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, task + ".json")
    try:
        old = json.load(open(path)).get("items", [])
    except (OSError, ValueError):
        old = []
    out = {"ran_at": payload.get("ran_at") or datetime.datetime.now().isoformat(timespec="minutes"), "next_run": payload.get("next_run", ""),
           "items": merge(old, payload.get("items", []))}
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")  # temp file then move, so the widget never reads half a file
    with os.fdopen(fd, "w") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    print(f"{path}: {len(out['items'])} items")


def selfcheck():
    old = [{"id": "a", "kind": "dec", "title": "old a", "handled": False},
           {"id": "b", "kind": "use", "title": "old b", "handled": True},
           {"id": "c", "kind": "fyi", "title": "old c", "handled": False}]
    new = [{"id": "a", "kind": "dec", "title": "new a"}, {"id": "d", "kind": "use", "title": "new d"}]
    got = merge(old, new)
    assert [(i["id"], i["title"]) for i in got] == [("a", "old a"), ("d", "new d")], got
    assert merge([], []) == []
    print("ok")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        selfcheck()
    else:
        write(sys.argv[1], json.load(sys.stdin))
