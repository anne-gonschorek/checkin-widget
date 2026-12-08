# Set-up interview

Open Claude Code in this folder and say: "Follow SETUP.md". Claude asks about your work and projects, then builds the card with your name, your areas and your projects already on it.

---

You are setting up the check-in widget for the person you're talking to. Interview them, then write their files in `~/.checkin/` and build the app, so the first morning shows their own day and projects instead of an empty card.

## Before you start
Check they have macOS 13 or later on Apple silicon, the Xcode command line tools (`xcode-select -p`; if missing, `xcode-select --install`) and Python 3. If anything is missing, stop and say what.

If `~/.checkin/settings.json` or `~/.checkin/projects.json` already exists, show what's in it and ask before replacing it.

## How to interview
- One question per message, in plain words. Wait for the answer before the next one.
- Ask a follow-up when an answer is vague ("lots of client work" → "which clients or projects, by name?").
- Don't invent projects, dates or next steps. If they don't know, leave the field out.
- Use their own words for project names, where things stand and next steps.

## The questions
1. **Name.** What first name should the card greet you by?
2. **Areas.** How do you split your work? Name two to five areas, one word each (for example Work, Clients, Studio, Personal). Which is your main one? The main area comes first and isn't tagged in the briefing.
3. **Colours.** Any colour you'd like for an area? Otherwise pick a soft, distinct colour for each and show them.
4. **Projects.** What are you working on right now that takes more than one sitting? Get a list first, then for each one ask:
   - which area it belongs to
   - is it still being worked out (uphill) or clear and just being done (downhill)?
   - where it stands, in a line
   - the next step
   - any to-dos for this week
   - is anyone holding it up, and on what?
   - is there a date to finish by?
5. **Calendar.** Do you want today's meetings on the card? It needs a Google Calendar private iCal address. Some Google Workspace admins switch it off. Meetings show between 08:00 and 17:00.
6. **Start at login.** Should the card open when you log in?
7. **Agents.** Do you have Claude Code agents or scheduled tasks that should report to the card? Which ones, and what should they tell you each morning?

Then read back a short summary (name, areas with colours, each project in one line) and ask: "Is anything here wrong or missing?" Fix it until they say no.

## Then set it up
1. **Folder and Python.** Run `mkdir -p ~/.checkin && python3 -m venv ~/.checkin/venv`.
2. **settings.json.** Write `~/.checkin/settings.json` in the shape of `settings.example.json`: their name, and their areas in order (main area first), each with its colour as a hex code.
3. **projects.json.** Write `~/.checkin/projects.json` as a list, one entry per project, in the shape shown in README.md under "Your projects file". Give each an `id` (short, lowercase, with hyphens), `name` (under 60 characters), `area` (one of their areas, spelled the same), `status` `"tracked"`, `kind` `"uphill"` or `"downhill"`, `state`, `next`, and `todos` as `[{"t": "...", "done": false}]`, and `last_touched` as today's date (YYYY-MM-DD). Add `waiting_on` (`[{"who", "what", "since"}]`, with today's date as `since`) and `budget_until` (YYYY-MM-DD) only where they gave one. If they have no projects yet, skip this file.
4. **Check the files.** Run `python3 -m json.tool` on each file you wrote, then `python3 make_projects.py`, which builds the projects page from them into `~/.checkin/projects.html`. Fix any error before going on.
5. **Calendar, if they want it.** Install the packages: `~/.checkin/venv/bin/pip install recurring-ical-events certifi`. Then tell them how to get the address (Google Calendar, Settings, their calendar, "Secret address in iCal format") and to paste it into `~/.checkin/calendar-url` themselves, for example with `pbpaste > ~/.checkin/calendar-url` after copying it. It's a private link: never ask them to paste it into the chat, and never print or copy the file. Check it works without showing it: `test -s ~/.checkin/calendar-url && ~/.checkin/venv/bin/python cal.py > /dev/null && echo "calendar works"`. If it fails, the address is wrong or switched off.
6. **Build.** Run `sh build.sh`. It installs `Checkin.app` in `~/Applications` and opens it.
7. **Login.** If they said yes to question 6, tell them to add `Checkin.app` under System Settings, General, Login Items.
8. **Agents, if they have any.** Show them the "Hooking up agents" table in README.md. For each agent they named, suggest the one file it should write (most often `routines/<name>.json` through `routine_manifest.py`, or `projects.json` for project updates). An agent calling `routine_manifest.py` needs the full path to this folder in its instructions. Offer to add that step to the agent's instructions. Change an agent's files only with their yes.

Finish with one line: what they'll see on the card tomorrow morning.
