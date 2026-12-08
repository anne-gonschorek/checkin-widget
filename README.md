# Check-in widget

A small card on your Mac desktop that runs your working day: a morning check-in, a plan for the day, and an evening debrief. If you have Claude Code agents working on your projects, this is where you see what they did and decide what happens next.

I built it for my own day with Claude Code, one feature at a time, over about two months. This copy is set up so you can run it with your own name, project areas and projects.

<img src="screenshots/morning.png" width="340" alt="The card in the morning, with a mission, two meetings and a quote">

*Demo data.*

## What you get

- **Morning check-in.** Rate energy, mood, motivation and focus from 1 to 5, and set one mission for your longest meeting-free stretch.
- **Terrain.** Today's meetings, drawn as hills between 08:00 and 17:00, from a Google Calendar address.
- **Morning briefing.** A page built each morning from your project list: where each project stands, what's waiting on you, and what you pick for today.
- **Projects.** Each project is a flag on a hill: still working it out, doing it, or done, coloured by your own areas.
- **Evening debrief.** What drained you, the best moment, and a quick close on today's tasks. On Fridays it also shows how busy next week looks.
- **Expedition weather.** Two weeks of check-ins as tiny skies, and, after 14 check-ins, a weekly insight line from an agent you set up (see below).
- **Small delights.** A daily quote checked against Wikiquote, a free-to-use landscape photo, and stickers for [Clawd](https://github.com/anne-gonschorek/clawd), a desktop pet that reacts to your check-ins.

<img src="screenshots/projects.png" width="600" alt="The projects page: two flags on a hill, coloured by area">

## Set it up

You need macOS 13 or later on Apple silicon, the Xcode command line tools (`xcode-select --install`) and Python 3.

**The quick way:** open Claude Code in this folder and say "Follow SETUP.md". Claude asks your name, how you split your work and what you're working on, then writes your settings and project list and builds the app, so the card opens with your own projects on it. The steps below are the same set-up by hand.

1. Make the data folder and the Python environment the card runs its scripts in:

   ```bash
   mkdir -p ~/.checkin && python3 -m venv ~/.checkin/venv
   ```

2. Copy `settings.example.json` to `~/.checkin/settings.json` and change it: your first name, and your project areas with a colour each. Each area is one word, and the first is your main area (the briefing tags only the others).

3. Build and open the app:

   ```bash
   sh build.sh
   ```

   It builds `Checkin.app`, installs it in `~/Applications` and opens it. Check-ins, the debrief and the weather work from here with nothing else.

4. Optional, for meetings: put your calendar's private iCal address (in Google Calendar: Settings, your calendar, "Secret address in iCal format") in `~/.checkin/calendar-url`, and install the two packages it needs:

   ```bash
   ~/.checkin/venv/bin/pip install recurring-ical-events certifi
   ```

5. Optional, for projects: add `~/.checkin/projects.json` (below). Without it, the briefing shows just your day and the projects page is empty.

To start it at login, add `Checkin.app` under System Settings, General, Login Items.

Good to know: on weekdays the briefing opens by itself between 06:00 and 11:00. Only meetings with someone else invited become hills; blocks you booked alone become suggestions for focus time. Some Google Workspace admins switch off the secret iCal address.

## Your projects file

`~/.checkin/projects.json` is a list of projects. The card reads it and writes back only what you change on it: ticks, your wording, status. The smallest useful entry:

```json
[
  {
    "id": "portfolio-site",
    "name": "Portfolio site",
    "area": "Work",
    "status": "tracked",
    "kind": "uphill",
    "state": "Two pages drafted",
    "next": "Write the about page",
    "todos": [{ "t": "Write the about page", "done": false }],
    "last_touched": "2026-12-08"
  }
]
```

- `area`: one of the areas in your `settings.json`.
- `status`: `tracked` (on the hill), `paused`, `stopped`, `proposed` (suggested by an agent), `done` or `skipped`.
- `kind`: `uphill` (still working it out) or `downhill` (doing it).
- `last_touched`: the date you last moved it. Without it, a project shows as untouched.
- Keep names under 60 characters.
- Optional: `waiting_on`, a list of who you're waiting for and on what (`[{"who": "Printer", "what": "proofs", "since": "2026-12-01"}]`), `handover` and `agent_job` (a note and a brief for the next agent), `folder` (the project's folder), `session_link` (a Claude chat link the card can open), `budget_until` (a date to finish by).

You can keep it by hand, but it's built to be kept by agents. In my setup, a Claude Code skill called track adds a project when a chat turns into one, and saves where it stands when the chat ends. It's in my [marketing system](https://github.com/anne-gonschorek/marketing-system) repo, under `skills/track`.

## Hooking up agents

Everything the card shows comes from JSON files in `~/.checkin/`, so any agent or script can feed it:

| File | Written by | What the card does with it |
|---|---|---|
| `projects.json` | You or your agents | Projects, to-dos and the briefing |
| `routines/<name>.json` | Scheduled agent runs (`routine_manifest.py` writes one) | Items for the morning briefing |
| `front-page/feedback.jsonl` | The card | Notes you type in "Tell your agents"; point an agent at this file |
| `log.jsonl` | The card | Your check-ins |
| `front-page/feedback-ack.jsonl` | Your agent, when it has read a note | The note shows "Received ✓" |
| `waiting.jsonl` | Your agents | Chats waiting on you, under "needs you" |
| `insight.txt` | A weekly agent, if you want one | One line under the weather |

`front_page.py` is the bridge for overnight agents: it turns their results into the briefing's front page and records which items you picked.

## How it's built

| Part | What it is |
|---|---|
| `widget.swift` | The window, the data files and the calendar fetch. AppKit and WebKit, one file. |
| `widget.html` | Everything on the card. Plain HTML, CSS and JavaScript. |
| `make_briefing.py`, `briefing-template.html` | Builds the morning briefing from your files, never by hand. |
| `save_briefing.py` | Saves what you pick in the briefing back to the project list. |
| `make_projects.py`, `projects-template.html` | Builds the projects page. |
| `front_page.py`, `routine_manifest.py` | Turn agent runs into items for the briefing. |
| `cal.py`, `meetings.py` | Read today's events from the calendar address. |
| `Clawd.js` | A phone version for the Scriptable app on iPhone. |
| `SETUP.md` | The set-up interview Claude runs with you. |
| `quotes.json`, `photos/` | Quotes and free-to-use photos (credits in `photos/CREDITS.md`). |

There's no server: everything stays on your Mac in `~/.checkin/`. To try things on a copy, start it from Terminal with `CHECKIN_DIR=~/checkin-test ~/Applications/Checkin.app/Contents/MacOS/Checkin`. The calendar address and the Python environment always stay in `~/.checkin`.

## How I built it with Claude Code

- **Small rounds, my words in the code.** Each change starts from something I said, and the comment beside the code keeps the date and the reason. You'll see my name, and my chief of staff agent's name (Bosun), in the comments.
- **Self-checks built into each script.** `python3 save_briefing.py --test`, `python3 front_page.py --test` and `python3 make_projects.py --test`. The app has its own: `~/Applications/Checkin.app/Contents/MacOS/Checkin --test-todos` (and `--test-mine`). If Node is installed, `build.sh` refuses to install when a page's script doesn't parse.
- **Agents feed it; I decide.** Agents write to the project list and the briefing, but only my taps change a project's status or my own wording.
