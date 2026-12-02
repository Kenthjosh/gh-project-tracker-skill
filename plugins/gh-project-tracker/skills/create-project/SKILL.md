---
name: create-project
description: Create (or repair/upgrade) a GitHub Projects work tracker for Claude sessions — the GitHub version of a Notion "Sessions & Tasks" tracker. Sets up the Status/Level/Workstream fields, text and date columns, seven views (All tasks, By workstream, Status board, Still open, My tasks, Finished, Timeline), a README with the tracker config and house rules, links the code repo so every teammate's Claude finds it automatically, and can copy tasks over from a Notion tracker. Safe to run again on an existing project. Triggers: "/create-project", "set up a tracker", "create a GitHub project for our tasks", "move our Notion tracker to GitHub", "fix the tracker views".
---

# Create a GitHub Projects work tracker

The tracker this sets up is what `add-gh-task` and `project-update` read and write. It is found automatically from the **code repo** it's linked to: any teammate who opens that repo in Claude finds the same project, with no local setup.

All writes go through the bundled helper (python3 + `gh`):

```bash
GHPT="${CLAUDE_SKILL_DIR}/../../scripts/ghpt.py"
python3 "$GHPT" --help
```

`gh` needs the `project` scope. Check with `gh auth status`; if `project` isn't listed, ask the user to run `gh auth refresh -s project` (it opens a browser; you can't do it for them).

## 1. Ask what's needed (one AskUserQuestion round, skip what you already know)

- **Owner:** the GitHub org (shared with a team) or the user's own account (`gh api user --jq .login`; orgs: `gh api user/orgs --jq '.[].login'`). Org projects need the user to be an owner or the org to allow members to create projects.
- **Title:** e.g. "<Product> Work Tracker".
- **Repo(s) to link:** default the current folder's `git remote get-url origin`. Add any sibling repos that belong to the same product.
- **Workstreams:** 3–8 short names for the areas of work (a "Standalone" option is always added).
- **Teammates:** GitHub logins to add, with WRITER (default), READER or ADMIN.
- **Existing tracker:** a project number to upgrade, or a Notion tracker to copy from.
- **House rules:** how to run tests, where code deploys, what must never be touched, secrets policy. Offer to draft them from the repo's `CLAUDE.md`/`README` and let the user edit.

## 2. Create or upgrade

Write the house rules to a temp file, then:

```bash
python3 "$GHPT" --owner <owner> setup --title "<title>" \
  --repo <owner/repo> [--repo <owner/other>] \
  --workstreams "Area one,Area two" --timezone <IANA tz, e.g. Asia/Manila> \
  --house-rules-file <file> --description "<one line>" \
  [--collaborator <login>[:WRITER]] [--orchestrator-item "<title of the parent item>"]
```

Upgrade an existing project with `--owner <owner> --number <n> setup ...` instead of `--title`. Setup is re-runnable: it only adds what's missing (fields, views, config, links). It never deletes anything, never changes existing views, and never rewrites an existing select field's options when the project already has items (it warns instead, because the API would replace the whole list and could drop values). It renames an untouched default "View N" table/board to "All tasks"/"Status board" instead of adding a duplicate.

What it builds:

| Kind | Name | Notes |
|---|---|---|
| Status | Open, In Progress, Blocked, Done, Abandoned | Open = to do · In Progress = a session is working on it now · Blocked = waiting on approval or someone outside |
| Single select | Level (Parent, Sub-session, Sub-sub-session, Standalone), Workstream | |
| Text | Summary, Open items, Branch / PR, Session ID, Parent task | ~900 bytes max each; long detail goes in the item body |
| Date | Started, Last activity, Status changed, Finished | Status changed/Finished are kept by the helper on every status change |
| Views | All tasks, By workstream, Status board, Still open, My tasks, Finished, Timeline | filters + visible columns set through the API |
| README | intro, **House rules**, hidden config block | sessions read the house rules from here |

## 3. Manual clicks the API can't do

The helper prints `manual_steps` (grouping, sorting, timeline dates, workflows). Relay them to the user as a short checklist with the project link. Explain **workflows** plainly: GitHub's built-in automations (item closed → Done, PR merged → Done, auto-archive) only act on real issues and pull requests, not the draft items these skills create, and they can only be switched on in the UI. Statuses of draft items change only when a Claude session updates them or `project-update` runs.

## 4. Copy tasks from Notion (only if asked)

Query the Notion data source for rows whose Status is Open, In Progress or Blocked (Notion connector, SQL mode). For each row, create an item with `create` (Status, Level, Workstream, Summary, Open items, Branch / PR, Session ID, Parent task = the parent row's title; body = summary, the open items as a `- [ ]` checklist, and "Migrated from Notion <date>: <url>"; `--actor "migrated from Notion"`). Map missing workstreams to the closest option. Report how many rows moved and leave the Notion rows untouched (they become an archive).

## 5. Make every teammate's Claude follow the rule

A skill only runs when Claude picks it, so the "task goes in the tracker first" rule also needs to live where Claude always reads it. Offer (ask first, and show the exact text):

- **Project `CLAUDE.md`** (checked in; reaches every teammate) or the user's own `~/.claude/CLAUDE.md`:

  ```markdown
  ## Work tracker
  Every new task goes into the GitHub Project tracker linked to this repo BEFORE any work on it starts:
  use the `gh-project-tracker:add-gh-task` skill. Keep your item's Status current and log every change
  with the skill's helper; never leave an item "In Progress" when you stop.
  ```

Don't edit a checked-in `CLAUDE.md` without the user's yes; committing it is their call.

## 6. Report

Project link, what was created vs already there, warnings, the manual checklist, teammates added, and how a teammate installs the skills:

```bash
claude plugin marketplace add Kenthjosh/gh-project-tracker-skill
claude plugin install gh-project-tracker@gh-project-tracker-skill
```

Suggest scheduling `project-update` (e.g. every 10–30 minutes, via the desktop app's scheduled tasks or `/loop`) on each teammate's machine, since each machine can only see its own sessions.
