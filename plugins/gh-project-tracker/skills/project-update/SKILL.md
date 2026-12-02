---
name: project-update
description: Bring the GitHub Projects work tracker up to date with what Claude sessions on THIS machine are actually doing, log every status change, and give a summary. For items assigned to you: In Progress items whose session is idle become Blocked; Open/Blocked items whose session is running become In Progress; status changes made by hand (e.g. dragging a card) get logged. Posts a project status update when something changed. Run it by hand or on a schedule (statuses don't update by themselves). The GitHub version of notion-session-status-sync. Triggers: "/project-update", "update the project", "what's actually running", "sync tracker statuses".
---

# Update the tracker from live sessions, log changes, summarize

**Why this exists:** GitHub doesn't know about Claude sessions, and its built-in automations don't act on draft items. An item's Status only changes when a session updates it, a person moves it, or this skill runs. Run it on a schedule (every 10–30 min) on each teammate's machine; each machine can only see its own sessions.

**Scope:** only items **assigned to you** (the `gh` user running this). Teammates' items are never changed here, even if their session isn't visible.

Never start, stop or message a session. Only change Status, Open items and Last activity (plus the dates and log the helper keeps for you).

```bash
GHPT="${CLAUDE_SKILL_DIR}/../../scripts/ghpt.py"
```

Needs python3 and `gh` with the `project` scope, plus the desktop app's session tools (`mcp__ccd_session_mgmt__get_session`, `mcp__ccd_session_mgmt__list_sessions`; load deferred ones with one ToolSearch call). Without the session tools, do steps 0, 1 and 6 only and say live sessions couldn't be checked.

## Steps

### 0. Find the tracker
`python3 "$GHPT" find` from the session's folder (or `--owner <o> --number <n>` if the request or schedule names one). If none is found: on a scheduled run report `No tracker for <cwd>; nothing checked` and stop; otherwise ask the user.

### 1. Log hand-made changes first
`python3 "$GHPT" catchup --mine`. For every item whose current Status differs from the last status in its log (someone dragged the card, or a session changed Status without the helper), it appends a catch-up line and sets Status changed/Finished. Note these for the summary.

### 2. Read your open items
`python3 "$GHPT" items --mine --open`. Skip:
- items with Level `Parent` (umbrella items stay as the owner sets them);
- items with an empty Session ID. **Exception:** list In Progress ones under "In Progress with no session"; don't change them.

### 3. Look up each item's session
Take the first `local_…` id in Session ID (a bare UUID gets the `local_` prefix) and call `mcp__ccd_session_mgmt__get_session`.
- Not found / error: leave the item; list it under "Unknown session" (it may be on another of your machines).
- Running = `isRunning: true`.

### 4. Apply exactly these rules
**a) In Progress, session NOT running → Blocked**
- Prepend to Open items: `AUTO-CHECK <now>: no session is working on it (last active <lastActivityAt, tracker timezone>). Ask the orchestrator what it is waiting on. • ` — replacing an existing leading `AUTO-CHECK … • ` segment rather than adding a second; keep the rest as is (shorten the note, not the rest, if it gets long). Use `set "<id>" "Open items" "<new text>" --no-touch`.
- `python3 "$GHPT" status "<id>" Blocked --reason "session idle since <time>" --actor project-update`

**b) Open or Blocked, session running → In Progress**
- Remove a leading `AUTO-CHECK … • ` segment from Open items if present (`set … --no-touch`).
- `python3 "$GHPT" status "<id>" "In Progress" --reason "session is running" --actor project-update` (also sets Last activity).

**c) Anything else:** no change.

### 5. Running work the tracker doesn't know about
`mcp__ccd_session_mgmt__list_sessions` (limit 40): running sessions whose folder belongs to this tracker's repos (`config.repos`), excluding this session and scheduled runs of this skill. Any whose id is in no item's Session ID is "running but not tracked". Report it; don't create items.

### 6. Summary (every run)
Build the summary, show it, and post it to the project when anything changed:

```
**Tracker update <YYYY-MM-DD HH:MM tz>** — <project title>
Changed: <n> (<k> → Blocked, <m> → In Progress, <c> logged from hand edits)
- <item>: <from> → <to> (<reason>)
In Progress now: <n> · Blocked: <n> · Open: <n>   (yours)
Running but not tracked: <session titles or "none">
Needs attention: <In Progress with no session / unknown sessions / items Blocked by AUTO-CHECK>
```

- **Post to the project** (its "Status updates" panel) with `python3 "$GHPT" post-update --body-file <file> --status <ON_TRACK|AT_RISK>` when at least one item changed (steps 1 or 4). Use AT_RISK if anything went to Blocked this run, else ON_TRACK. Follow `config.post_status_updates`: `on_change` (default), `always`, or `never`. Don't post on scheduled runs with no changes.
- **Scheduled run** (nobody reading): end with one line, e.g. `Acme Work Tracker: 2 → Blocked, 1 → In Progress, 1 hand edit logged; 1 running session not tracked` or `…: no changes`.
- **Invoked by the user:** the summary above, then a table:

| Item | Status now | Session | Running? | Change |
|---|---|---|---|---|
