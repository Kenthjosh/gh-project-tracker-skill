# gh-project-tracker

A Claude Code plugin that keeps a team's Claude work in a **GitHub Project**: every task is recorded before work starts, statuses follow what Claude sessions are actually doing, and every status change is logged.

| Skill | Type | What it does |
|---|---|---|
| `create-project` | `/gh-project-tracker:create-project` | Creates (or repairs) the tracker: Status/Level/Workstream fields, text + date columns, 7 views (All tasks, By workstream, Status board, Still open, My tasks, Finished, Timeline), a README with house rules, and links your code repo so teammates' Claude finds it automatically. Can copy tasks from a Notion tracker. |
| `add-gh-task` | `/gh-project-tracker:add-gh-task` | The rule: a new task goes into the tracker **first** (or reuses a related item), then a sub-session does the work and keeps the item current. |
| `project-update` | `/gh-project-tracker:project-update` | Syncs **your** items with your live Claude sessions (idle → Blocked, running → In Progress), logs status changes made by hand, and gives a summary; posts it to the project's Status updates when something changed. |

In the slash menu you can type `/add-gh-task` and pick it; the full name has the `gh-project-tracker:` prefix. Claude also uses `add-gh-task` on its own when you hand it a task.

## Install

### 1. What you need

- **Claude Code** (desktop app or CLI)
- **Python 3**: check with `python3 --version`
- **GitHub CLI (`gh`)**: install from https://cli.github.com (macOS: `brew install gh`; Arch/Omarchy: `sudo pacman -S github-cli`; Ubuntu/Debian: see the site)
- **Access to the tracker project.** Ask the project owner to add your GitHub account to the project (and to the organization if it's an org project).

### 2. Sign in to GitHub with project access

The skills read and write the project through `gh`, so `gh` must be signed in as you **and** have the `project` permission. Run:

```bash
gh auth login
```

Choose **GitHub.com → HTTPS → Login with a web browser**. `gh` shows a one-time code; open https://github.com/login/device, enter it and approve. On a machine without a browser, open that page on your phone or another computer.

Then add the `project` permission (GitHub's default login doesn't include it):

```bash
gh auth refresh -s project
```

Check it worked: the scopes line must include `project`:

```bash
gh auth status
```

### 3. Install the plugin

```bash
claude plugin marketplace add Kenthjosh/gh-project-tracker-skill
claude plugin install gh-project-tracker@gh-project-tracker-skill
```

(Inside Claude Code: `/plugin marketplace add Kenthjosh/gh-project-tracker-skill`, then `/plugin install gh-project-tracker@gh-project-tracker-skill`.) Start a new Claude session afterwards so the skills load.

### 4. Check it can see your tracker

From inside your project's repo folder:

```bash
python3 ~/.claude/plugins/marketplaces/gh-project-tracker-skill/plugins/gh-project-tracker/scripts/ghpt.py find
```

It should print your tracker's name and views. If it says no tracker is found:

- **The project isn't linked to this repo yet:** run `/gh-project-tracker:create-project`, or ask the owner.
- **Your copy of the code isn't a GitHub clone** (its `origin` points somewhere else, e.g. a local mirror or a copied folder): tell the helper which project this folder uses. Create `~/.claude/gh-project-tracker.json`:

  ```json
  { "links": [ { "match": "/path/to/your/folder*", "owner": "<org or user>", "number": <project number> } ] }
  ```

  The project number is in the project's URL (`github.com/orgs/<org>/projects/<number>`).

## How to use

### 1. Set up the tracker (once per team)

Open Claude Code in your code repo and run:

```
/gh-project-tracker:create-project
```

Claude asks a few questions (GitHub org or account, project name, workstreams, teammates, house rules), then builds the project and links it to the repo. Teammates who open the same repo get the same tracker automatically, with nothing to configure.

Already have a project? Run the same command and give it the project number. It only adds what's missing. To move from Notion, say so and it copies your open Notion rows over.

When it finishes it lists a few clicks GitHub doesn't allow through its API (grouping and sorting some views, the Timeline dates). Do those once in the project.

### 2. Hand Claude a task

Just describe the work, for example *"fix the broken checkout button"*, or paste a screenshot or error. Claude picks up `add-gh-task` by itself; you can also call it directly:

```
/gh-project-tracker:add-gh-task fix the broken checkout button
```

Claude then:

1. checks the tracker for a related task, and reuses it (and its session) if there is one;
2. otherwise adds a new item **before doing anything**: assigned to you, Status In Progress, with a summary and a checklist;
3. starts a sub-session to do the work, which keeps the item current and sets it to Done, Blocked or Open when it stops.

To make every teammate's Claude follow this rule, add the short "Work tracker" section that `create-project` offers to your repo's `CLAUDE.md`.

### 3. Keep statuses honest

```
/gh-project-tracker:project-update
```

It checks your Claude sessions on this machine and updates **your** items: a task whose session went idle becomes Blocked, a task whose session is running becomes In Progress, and cards someone moved by hand get logged. It ends with a summary and posts it to the project's Status updates when anything changed.

Run it on a schedule so the board stays current without you thinking about it, every 10–30 minutes on each machine that runs Claude sessions:

- **Claude desktop app:** create a scheduled task whose prompt is `/gh-project-tracker:project-update`.
- **Inside a session:** `/loop 15m /gh-project-tracker:project-update`.

### 4. Read the board

| View | Use it for |
|---|---|
| Status board | Cards by Status, at a glance |
| Still open | Everything not Done, grouped by Status |
| My tasks | Your open items |
| By workstream | Open work per area |
| Finished | What got done, latest first |
| Timeline | Started → last activity per task |
| All tasks | Every column |

Each item's body ends with its **Status log**: every change, who made it, when, and why.

### Everyday tips

- Ask Claude *"what's on the tracker?"* or *"what's blocked?"*: it reads the project for you.
- If you move a card yourself, that's fine: the next `project-update` logs it.
- A task assigned to a teammate is theirs; Claude won't change it, and offers to create a linked task for you instead.
- The tracker's **House rules** (in the project README) go into every brief Claude writes, so keep them current: how to run tests, where code deploys, what must never be touched.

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
