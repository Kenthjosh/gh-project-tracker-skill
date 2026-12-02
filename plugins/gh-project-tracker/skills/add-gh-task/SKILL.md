---
name: add-gh-task
description: RULE: before starting ANY new piece of work in a repo that has a GitHub Projects work tracker, record it there first. Use whenever the user hands you a task (a bug, a fix, a feature, a failing test, an error alert, a screenshot, "fix this", "look into this", "create a session for X"). Finds the tracker linked to the repo, reuses a related item/session if one exists, otherwise creates the item FIRST (assigned to you, status logged), then starts a sub-session whose brief keeps that item current. The GitHub version of notion-task-handoff.
---

# Tracker first, then the work

**The rule:** a task goes into the team's GitHub Project tracker **before** any work on it starts, and its item stays current until it's Done. Several people share the tracker; each item's assignee is the person whose Claude session owns it. Every status change is logged (who, when, why) by the helper below — never change Status any other way.

Helper (python3 + `gh` with the `project` scope; `gh auth refresh -s project` if it's missing):

```bash
GHPT="${CLAUDE_SKILL_DIR}/../../scripts/ghpt.py"
python3 "$GHPT" find                       # which tracker this folder uses + house rules + fields
python3 "$GHPT" items --open               # open items (add --mine, --body)
python3 "$GHPT" create --title "…" --status "In Progress" --level Sub-session --workstream "…" \
   --summary "…" --open-items "step • step" --parent "<parent title>" --body $'- [ ] step\n- [ ] step'
python3 "$GHPT" set "<item title or id>" "Session ID" "local_…"      # any text/date/select field
python3 "$GHPT" status "<item title or id>" Done --reason "merged and verified" --actor "<who/what>"
```

Item references can be the exact title, a unique title prefix, the item id (PVTI_…) or the draft id (DI_…).

## Steps (in this order, every time)

### 0a. Find the tracker
Run `find` from the session's folder (a `.claude/worktrees/*` folder works too). It uses the GitHub Project linked to the folder's repo. If it says no tracker is found: ask the user whether to set one up (`create-project` skill) or which project to use (`--owner <org> --number <n>`). Don't create items in a tracker that belongs to another product just because of the folder you're in; ask when the task and folder don't match.

Read the `house_rules` and `config` it returns; they go into every brief.

### 0b. Look for related work first: reuse it, don't duplicate it
- **Tracker:** `items --open` (and recent Done items for follow-ups). Search Title, Summary and Open items for the key words, not only exact titles.
- **Sessions:** `mcp__ccd_session_mgmt__list_sessions` (`linked: true`, and without it) for a session whose title, branch or item covers the same work. Sessions on a teammate's machine won't appear here; the item's assignee tells you whose it is.

If a related item exists:
- **Assigned to someone else:** don't take it over. Tell the user who owns it; offer to create a linked item (`--parent "<their item>"`) for this person instead.
- **Yours (or unassigned):** reuse it. Add the new ask to its Summary/Open items (`set`), set Status with `status … "In Progress" --reason "<new ask>"`, and send the task to its session with `SendMessage` (`to` = the session id), opening with the FIRST-update instruction from step 2 and quoting the user's words. Start a new session only if the old one can't take it (branch merged and worktree gone, context too far off, busy on something that mustn't be interrupted), and say why.

Only when nothing related exists, continue.

### 1. Record the task, before anything else
`create` with:

| Field | Value |
|---|---|
| title | Short, specific |
| status | `In Progress` if a sub-session starts now · `Open` if only queued · `Blocked` if waiting on the user |
| level | `Sub-session` under a parent, else `Standalone` |
| workstream | closest option from `find` |
| parent | the relevant parent item's title, or `config.orchestrator_item`; omit if none |
| summary | 1–2 sentences: what was seen and what "done" means |
| open-items | the steps, joined with ` • ` |
| body | a `- [ ]` checklist of the steps (diagnose, fix, tests, push/verify, docs — adjusted to the house rules) |

It is assigned to you and its status log starts automatically. Keep personal data (emails, phones from screenshots) out of items.

If the helper fails (no `project` scope, no access, no python), tell the user how to fix it. Don't skip this step and start working anyway.

### 2. Start a sub-session for the work
`mcp__ccd_session__start_session` with `initiation: "user_asked"` when the user asked for the work, `context: "fresh"`, usually `use_worktree: true`. Bold title line and one sentence just before the call. (No session tools, e.g. plain CLI? Do the work in this session, but the item still comes first and stays current.)

The brief (`prompt`) must open with:

> **FIRST, before any other work:** update this task's item in the GitHub Project tracker (<project url>, item "<title>", id `<PVTI id>`). Use the tracker helper: `python3 <absolute path of ghpt.py> set "<PVTI id>" "Session ID" "<your session id>"`, then `python3 <path> status "<PVTI id>" "In Progress" --reason "session started" --actor "<your session id>"`. Standing rule: update the item BEFORE each step and keep it current (Summary, Open items, Branch / PR via `set`; tick the body checklist). Change Status ONLY with the helper's `status` command, with a short `--reason`, so every change is logged. Whenever you stop and hand back, set Status to `Done`, `Blocked` (waiting on approval or someone outside) or `Open` (paused, not finished).

Resolve `<absolute path of ghpt.py>` now (`realpath "$GHPT"`), since the sub-session doesn't have this skill's directory.

Then:
- **What the user saw**, with concrete evidence (ids, accounts, times; no personal data).
- **What to find and fix**, with the likely files.
- **Overlaps:** other live sessions or unmerged branches on the same code, and when to rebase.
- **Done when:** the house rules for "done" are met and the item is Done.

Put the tracker's house rules in the session's `background`.

### 3. Report and keep the item in sync
- Tell the user in a few lines: the tracker, the item (link the project), the session (`[title](#<session id>)`).
- When the sub-session reports back, check the result before passing it on, then make sure Status matches (`status … --reason …`). Update the item yourself if the sub-session couldn't.

## Don'ts
- Don't diagnose or code before steps 1 and 2 (a quick look to write a good brief is fine).
- Don't create a second item for a task that has one, or a second session for work a session already owns.
- Don't change Status without the helper (no card dragging, no raw `gh project item-edit` on Status): the log is how the team tracks what happened.
- Don't change items assigned to someone else beyond what they asked for.
