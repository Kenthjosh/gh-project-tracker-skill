# gh-project-tracker

A Claude Code plugin that keeps a team's Claude work in a **GitHub Project**: every task is recorded before work starts, statuses follow what Claude sessions are actually doing, and every status change is logged.

| Skill | Type | What it does |
|---|---|---|
| `create-project` | `/gh-project-tracker:create-project` | Creates (or repairs) the tracker: Status/Level/Workstream fields, text + date columns, 7 views (All tasks, By workstream, Status board, Still open, My tasks, Finished, Timeline), a README with house rules, and links your code repo so teammates' Claude finds it automatically. Can copy tasks from a Notion tracker. |
| `add-gh-task` | `/gh-project-tracker:add-gh-task` | The rule: a new task goes into the tracker **first** (or reuses a related item), then a sub-session does the work and keeps the item current. |
| `project-update` | `/gh-project-tracker:project-update` | Syncs **your** items with your live Claude sessions (idle → Blocked, running → In Progress), logs status changes made by hand, and gives a summary; posts it to the project's Status updates when something changed. |

In the slash menu you can type `/add-gh-task` and pick it; the full name has the `gh-project-tracker:` prefix. Claude also uses `add-gh-task` on its own when you hand it a task.

## Install

Needs: Claude Code, Python 3, and the GitHub CLI.

```bash
gh auth login            # if you haven't
gh auth refresh -s project
gh auth setup-git        # lets Claude Code clone this private repo over HTTPS
claude plugin marketplace add Kenthjosh/gh-project-tracker-skill
claude plugin install gh-project-tracker@gh-project-tracker-skill
```

(Inside Claude Code: `/plugin marketplace add Kenthjosh/gh-project-tracker-skill`, then `/plugin install gh-project-tracker@gh-project-tracker-skill`.) If cloning fails with an SSH error, set `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1`.

## Update after a push

```bash
claude plugin marketplace update gh-project-tracker-skill
```

Then start a new Claude session.

## Does GitHub update statuses by itself?

No, not for these items. GitHub's built-in workflows (item closed → Done, PR merged → Done, auto-archive) only act on real issues and pull requests, and the skills create draft items. A status changes when:

1. a Claude session updates its own item (the `add-gh-task` brief makes every session do this),
2. someone moves the card by hand (logged on the next `project-update`), or
3. `project-update` runs and finds an idle or running session.

So schedule `project-update` on each machine that runs Claude sessions (every 10–30 minutes): in the Claude desktop app's scheduled tasks, or with `/loop 15m /gh-project-tracker:project-update`.

## The status log

Every status change adds a line at the bottom of the item:

```
## Status log
- 2026-12-02 16:40 Asia/Manila · Open → In Progress · @someone · local_abc…: session started
- 2026-12-02 18:05 Asia/Manila · In Progress → Blocked · @someone · project-update: session idle since 17:10
- 2026-12-03 09:12 Asia/Manila · Blocked → Done · changed outside the tracker skills (e.g. moved on the board) · noticed by project-update
```

The **Status changed** and **Finished** date columns are kept up to date too, so you can sort by them.

## The helper

All changes go through `plugins/gh-project-tracker/scripts/ghpt.py` (`python3 ghpt.py --help`): `find`, `items`, `create`, `set`, `status`, `catchup`, `post-update`, `setup`. The tracker is found from the folder's git remote (the project linked to that repo whose README has the config block), or from `~/.claude/gh-project-tracker.json`:

```json
{ "links": [ { "match": "/path/to/folder*", "owner": "my-org", "number": 3 } ] }
```

## Editing

Change the skills under `plugins/gh-project-tracker/`, bump `version` in `plugins/gh-project-tracker/.claude-plugin/plugin.json`, commit, push, and tell teammates to run the update command.
