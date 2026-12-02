#!/usr/bin/env python3
"""gh-project-tracker helper: one place for every change the tracker skills make to a GitHub Project.

Needs: python3 (stdlib only) and the GitHub CLI `gh`, signed in with the `project` scope
(`gh auth refresh -s project`).

Every command prints JSON. Commands:

  find                      Which tracker belongs to this folder (git remote -> linked project with a config block).
  items [--mine] [--open]   Items, with fields, assignees, body and the last logged status.
  create --title ...        New draft item: fields set, assigned to you, status log started.
  set ITEM FIELD VALUE      Set a text / date / single-select / number field by name ("" clears it).
  status ITEM NEW --reason  Change Status: also Status changed, Finished, Last activity, and a status-log line.
  catchup [--mine]          Log status changes made outside the skills (e.g. dragged on the board).
  post-update --body-file F [--status ON_TRACK]   Post a project status update (the project's "Status updates" panel).
  setup ...                 Create or upgrade a tracker project (fields, views, README config). Re-runnable.

ITEM is an item id (PVTI_...), a draft id (DI_...), or an exact item title.
Tracker selection: --owner OWNER --number N, else the folder's git remote, else ~/.claude/gh-project-tracker.json.
"""
import argparse, datetime, fnmatch, json, os, re, subprocess, sys

MARK_START = "<!-- gh-project-tracker:config"
MARK_END = "-->"
LOG_HEADING = "## Status log"
STATUSES = ["Open", "In Progress", "Blocked", "Done", "Abandoned"]
CLOSED = {"Done", "Abandoned"}
TEXT_FIELDS = ["Summary", "Open items", "Branch / PR", "Session ID", "Parent task"]
DATE_FIELDS = ["Started", "Last activity", "Status changed", "Finished"]
LEVELS = ["Parent", "Sub-session", "Sub-sub-session", "Standalone"]
USER_MAP = os.path.expanduser("~/.claude/gh-project-tracker.json")
TEXT_LIMIT = 900  # bytes; GitHub rejects text field values much past ~1k


def die(msg, **extra):
    print(json.dumps({"ok": False, "error": msg, **extra}, indent=2))
    sys.exit(1)


def gh(*args, input=None, check=True):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, input=input)
    if check and r.returncode:
        die(f"gh {' '.join(args[:3])} failed", stderr=r.stderr.strip()[:2000])
    return r.stdout


def gql(query, **variables):
    body = json.dumps({"query": query, "variables": variables})
    data = json.loads(gh("api", "graphql", "--input", "-", input=body))
    if data.get("errors"):
        die("GraphQL error", errors=data["errors"])
    return data["data"]


# ---------------------------------------------------------------- tracker lookup

def git_repo(cwd):
    r = subprocess.run(["git", "-C", cwd, "remote", "get-url", "origin"], capture_output=True, text=True)
    if r.returncode:
        return None
    m = re.search(r"github\.com[:/]([^/]+)/([^/\s]+?)(?:\.git)?$", r.stdout.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def parse_config(readme):
    readme = readme or ""
    i = readme.find(MARK_START)
    if i < 0:
        return None
    j = readme.find(MARK_END, i)
    try:
        return json.loads(readme[i + len(MARK_START):j].strip())
    except Exception:
        return {}


def house_rules(readme):
    m = re.search(r"^## House rules\s*\n(.*?)(?=^## |\Z|<!-- gh-project-tracker)", readme or "", re.S | re.M)
    return m.group(1).strip() if m else ""


def resolve_tracker(args):
    owner, number = getattr(args, "owner", None), getattr(args, "number", None)
    cwd = os.path.abspath(getattr(args, "cwd", None) or os.getcwd())
    how = None
    if owner and number:
        how = "named"
    else:
        repo = git_repo(cwd)
        if repo:
            o, n = repo.split("/")
            d = gql("""query($o:String!,$n:String!){repository(owner:$o,name:$n){projectsV2(first:20){nodes{number title readme closed owner{... on Organization{login} ... on User{login}}}}}}""", o=o, n=n)
            nodes = [p for p in ((d.get("repository") or {}).get("projectsV2") or {}).get("nodes", []) if not p["closed"]]
            tracked = [p for p in nodes if parse_config(p["readme"]) is not None]
            if len(tracked) == 1:
                owner, number, how = tracked[0]["owner"]["login"], tracked[0]["number"], f"linked to {repo}"
            elif len(tracked) > 1:
                die("More than one tracker project is linked to this repo; pass --owner/--number", candidates=[f"{p['owner']['login']}#{p['number']} {p['title']}" for p in tracked])
        if not owner and os.path.exists(USER_MAP):
            for link in json.load(open(USER_MAP)).get("links", []):
                pat = link.get("match", "")
                if (repo and pat == repo) or fnmatch.fnmatch(cwd, pat) or fnmatch.fnmatch(os.path.basename(cwd), pat):
                    owner, number, how = link["owner"], link["number"], f"{USER_MAP} match {pat}"
                    break
        if not owner:
            die("No tracker found for this folder. Link the project to this repo (create-project skill), pass --owner/--number, or map this folder in ~/.claude/gh-project-tracker.json (see README, Install step 4).", cwd=cwd, repo=repo)
    return load_project(owner, int(number), how)


def load_project(owner, number, how=None):
    q = """query($o:String!,$n:Int!){%s(login:$o){projectV2(number:$n){id title url readme public
      fields(first:50){nodes{... on ProjectV2FieldCommon{id name dataType} ... on ProjectV2SingleSelectField{options{id name}}}}
      views(first:30){nodes{id name number layout filter}}}}}"""
    data = None
    for kind in ("organization", "user"):
        r = subprocess.run(["gh", "api", "graphql", "--input", "-"], capture_output=True, text=True,
                           input=json.dumps({"query": q % kind, "variables": {"o": owner, "n": number}}))
        if r.stdout:
            d = json.loads(r.stdout).get("data") or {}
            if (d.get(kind) or {}).get("projectV2"):
                data = d[kind]["projectV2"]
                break
    if not data:
        die(f"Project {owner}#{number} not found or not accessible (does gh have the 'project' scope?)")
    data["owner"], data["number"], data["found_by"] = owner, number, how
    data["fields"] = {f["name"]: f for f in data["fields"]["nodes"] if f}
    data["views"] = data["views"]["nodes"]
    data["config"] = parse_config(data["readme"]) or {}
    data["house_rules"] = house_rules(data["readme"])
    return data


# ---------------------------------------------------------------- time / identity

def now_local(cfg):
    tz = cfg.get("timezone")
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo(tz)) if tz else datetime.datetime.now().astimezone()
    except Exception:
        return datetime.datetime.now().astimezone()


def stamp(cfg):
    n = now_local(cfg)
    return n.strftime("%Y-%m-%d %H:%M ") + (cfg.get("timezone") or n.strftime("%Z"))


def today(cfg):
    return now_local(cfg).strftime("%Y-%m-%d")


_ME = None
def me():
    global _ME
    if _ME is None:
        _ME = json.loads(gh("api", "user"))
    return _ME


# ---------------------------------------------------------------- items

ITEMS_Q = """query($id:ID!,$after:String){node(id:$id){... on ProjectV2{items(first:100,after:$after){pageInfo{hasNextPage endCursor}
 nodes{id isArchived
  content{__typename ... on DraftIssue{id title body assignees(first:10){nodes{login}}}
          ... on Issue{id title body url number assignees(first:10){nodes{login}}}
          ... on PullRequest{id title body url number assignees(first:10){nodes{login}}}}
  fieldValues(first:30){nodes{__typename
   ... on ProjectV2ItemFieldTextValue{text field{... on ProjectV2FieldCommon{name}}}
   ... on ProjectV2ItemFieldDateValue{date field{... on ProjectV2FieldCommon{name}}}
   ... on ProjectV2ItemFieldNumberValue{number field{... on ProjectV2FieldCommon{name}}}
   ... on ProjectV2ItemFieldSingleSelectValue{name field{... on ProjectV2FieldCommon{name}}}}}}}}}}"""


def fetch_items(p):
    out, after = [], None
    while True:
        node = gql(ITEMS_Q, id=p["id"], after=after)["node"]
        page = node["items"]
        for n in page["nodes"]:
            if n["isArchived"] or not n["content"]:
                continue
            c = n["content"]
            item = {"item_id": n["id"], "content_id": c["id"], "type": c["__typename"], "title": c["title"],
                    "url": c.get("url"), "assignees": [a["login"] for a in c["assignees"]["nodes"]], "body": c.get("body") or ""}
            for fv in n["fieldValues"]["nodes"]:
                f = (fv.get("field") or {}).get("name")
                if not f or f == "Title":
                    continue
                item[f] = fv.get("text") or fv.get("date") or fv.get("name") or fv.get("number")
            item["last_logged_status"] = last_logged(item["body"])
            out.append(item)
        if not page["pageInfo"]["hasNextPage"]:
            return out
        after = page["pageInfo"]["endCursor"]


def find_item(p, ref):
    items = fetch_items(p)
    hits = [i for i in items if ref in (i["item_id"], i["content_id"]) or i["title"] == ref]
    if not hits:
        hits = [i for i in items if i["title"].lower().startswith(ref.lower())]
    if len(hits) != 1:
        die(f"{'No' if not hits else 'More than one'} item matches {ref!r}", matches=[h["title"] for h in hits])
    return hits[0]


def last_logged(body):
    sec = log_section(body)
    found = None
    for line in sec.splitlines():
        m = re.search(r"→\s*([A-Za-z ]+?)\s*·", line)
        if m:
            found = m.group(1).strip()
    return found


def log_section(body):
    i = (body or "").find(LOG_HEADING)
    if i < 0:
        return ""
    rest = body[i + len(LOG_HEADING):]
    m = re.search(r"^## ", rest, re.M)
    return rest[:m.start()] if m else rest


def append_log_line(body, line):
    body = (body or "").rstrip()
    i = body.find(LOG_HEADING)
    if i < 0:
        return f"{body}\n\n{LOG_HEADING}\n{line}\n" if body else f"{LOG_HEADING}\n{line}\n"
    head, rest = body[:i + len(LOG_HEADING)], body[i + len(LOG_HEADING):]
    m = re.search(r"^## ", rest, re.M)
    sec, tail = (rest[:m.start()], rest[m.start():]) if m else (rest, "")
    return f"{head}{sec.rstrip()}\n{line}\n" + (f"\n{tail}" if tail else "")


def write_log(p, item, line):
    """Re-read the body right before writing: sub-sessions edit the checklist concurrently."""
    if item["type"] == "DraftIssue":
        fresh = gql("query($id:ID!){node(id:$id){... on DraftIssue{body}}}", id=item["content_id"])["node"]["body"] or ""
        new = append_log_line(fresh, line)
        gql("mutation($id:ID!,$b:String!){updateProjectV2DraftIssue(input:{draftIssueId:$id,body:$b}){draftIssue{id}}}", id=item["content_id"], b=new)
    elif item.get("url"):
        gh("issue" if item["type"] == "Issue" else "pr", "comment", item["url"], "--body", f"Status log: {line[2:]}")


# ---------------------------------------------------------------- field writes

def set_field(p, item_id, name, value):
    f = p["fields"].get(name)
    if not f:
        die(f"Field {name!r} does not exist in this project", fields=sorted(p["fields"]))
    if value in (None, ""):
        gql("mutation($p:ID!,$i:ID!,$f:ID!){clearProjectV2ItemFieldValue(input:{projectId:$p,itemId:$i,fieldId:$f}){projectV2Item{id}}}", p=p["id"], i=item_id, f=f["id"])
        return
    t = f.get("dataType")
    if t == "SINGLE_SELECT":
        opt = next((o["id"] for o in f["options"] if o["name"].lower() == str(value).lower()), None)
        if not opt:
            die(f"{name} has no option {value!r}", options=[o["name"] for o in f["options"]])
        v = {"singleSelectOptionId": opt}
    elif t == "DATE":
        v = {"date": value}
    elif t == "NUMBER":
        v = {"number": float(value)}
    elif t == "TEXT":
        b = str(value).encode()
        if len(b) > TEXT_LIMIT:
            value = b[:TEXT_LIMIT - 40].decode("utf-8", "ignore") + "… (full text in the body)"
        v = {"text": value}
    else:
        die(f"Field {name!r} ({t}) can't be set by this helper")
    gql("mutation($in:UpdateProjectV2ItemFieldValueInput!){updateProjectV2ItemFieldValue(input:$in){projectV2Item{id}}}",
        **{"in": {"projectId": p["id"], "itemId": item_id, "fieldId": f["id"], "value": v}})


def change_status(p, item, new, reason, actor):
    cfg = p["config"]
    if new not in [o["name"] for o in p["fields"]["Status"]["options"]]:
        die(f"Unknown status {new!r}", options=[o["name"] for o in p["fields"]["Status"]["options"]])
    old = item.get("Status") or "(none)"
    if old == new:
        return {"title": item["title"], "changed": False, "status": new}
    set_field(p, item["item_id"], "Status", new)
    d = today(cfg)
    for f, val in (("Status changed", d), ("Last activity", d)):
        if f in p["fields"]:
            set_field(p, item["item_id"], f, val)
    if "Finished" in p["fields"]:
        if new in CLOSED:
            set_field(p, item["item_id"], "Finished", d)
        elif old in CLOSED:
            set_field(p, item["item_id"], "Finished", "")
    line = f"- {stamp(cfg)} · {old} → {new} · @{me()['login']} · {actor}" + (f": {reason}" if reason else "")
    write_log(p, item, line)
    return {"title": item["title"], "changed": True, "from": old, "to": new, "log": line}


# ---------------------------------------------------------------- commands

def cmd_find(a):
    p = resolve_tracker(a)
    print(json.dumps({"ok": True, "owner": p["owner"], "number": p["number"], "title": p["title"], "url": p["url"],
                      "found_by": p["found_by"], "config": p["config"], "house_rules": p["house_rules"],
                      "fields": {k: [o["name"] for o in v.get("options", [])] or v.get("dataType") for k, v in p["fields"].items()},
                      "views": [v["name"] for v in p["views"]], "me": me()["login"]}, indent=2))


def cmd_items(a):
    p = resolve_tracker(a)
    items = fetch_items(p)
    if a.mine:
        items = [i for i in items if me()["login"] in i["assignees"]]
    if a.open:
        items = [i for i in items if i.get("Status") not in CLOSED]
    if not a.body:
        for i in items:
            i.pop("body", None)
    print(json.dumps({"ok": True, "tracker": f"{p['owner']}#{p['number']}", "count": len(items), "items": items}, indent=2))


def cmd_create(a):
    p = resolve_tracker(a)
    cfg = p["config"]
    status = a.status or "Open"
    body = (a.body or "").rstrip()
    line = f"- {stamp(cfg)} · (new) → {status} · @{me()['login']} · {a.actor}"
    body = append_log_line(body, line)
    res = gql("mutation($p:ID!,$t:String!,$b:String!,$as:[ID!]){addProjectV2DraftIssue(input:{projectId:$p,title:$t,body:$b,assigneeIds:$as}){projectItem{id content{... on DraftIssue{id}}}}}",
              p=p["id"], t=a.title, b=body, **{"as": [] if a.no_assign else [me()["node_id"]]})
    item_id = res["addProjectV2DraftIssue"]["projectItem"]["id"]
    d = today(cfg)
    values = {"Status": status, "Level": a.level, "Workstream": a.workstream, "Summary": a.summary, "Open items": a.open_items,
              "Branch / PR": a.branch or "Not started", "Session ID": a.session, "Parent task": a.parent,
              "Started": d, "Last activity": d, "Status changed": d}
    if status in CLOSED:
        values["Finished"] = d
    for k, v in values.items():
        if v and k in p["fields"]:
            set_field(p, item_id, k, v)
    print(json.dumps({"ok": True, "item_id": item_id, "draft_id": res["addProjectV2DraftIssue"]["projectItem"]["content"]["id"],
                      "title": a.title, "status": status, "project": p["url"], "log": line}, indent=2))


def cmd_set(a):
    p = resolve_tracker(a)
    item = find_item(p, a.item)
    if a.field == "Status":
        die("Use the `status` command to change Status (it logs the change).")
    set_field(p, item["item_id"], a.field, a.value)
    if a.field != "Last activity" and "Last activity" in p["fields"] and not a.no_touch:
        set_field(p, item["item_id"], "Last activity", today(p["config"]))
    print(json.dumps({"ok": True, "title": item["title"], "field": a.field, "value": a.value}))


def cmd_status(a):
    p = resolve_tracker(a)
    item = find_item(p, a.item)
    print(json.dumps({"ok": True, **change_status(p, item, a.new, a.reason, a.actor)}, indent=2))


def cmd_catchup(a):
    p = resolve_tracker(a)
    cfg, out = p["config"], []
    for item in fetch_items(p):
        if a.mine and me()["login"] not in item["assignees"]:
            continue
        cur, logged = item.get("Status"), item["last_logged_status"]
        if cur and cur != logged:
            line = f"- {stamp(cfg)} · {logged or '(not logged)'} → {cur} · changed outside the tracker skills (e.g. moved on the board) · noticed by project-update"
            write_log(p, item, line)
            if "Status changed" in p["fields"]:
                set_field(p, item["item_id"], "Status changed", today(cfg))
            if cur in CLOSED and "Finished" in p["fields"] and not item.get("Finished"):
                set_field(p, item["item_id"], "Finished", today(cfg))
            out.append({"title": item["title"], "from": logged, "to": cur})
    print(json.dumps({"ok": True, "caught_up": out}, indent=2))


def cmd_post_update(a):
    p = resolve_tracker(a)
    body = open(a.body_file).read() if a.body_file != "-" else sys.stdin.read()
    r = gql("mutation($p:ID!,$b:String!,$s:ProjectV2StatusUpdateStatus!,$d:Date!){createProjectV2StatusUpdate(input:{projectId:$p,body:$b,status:$s,startDate:$d}){statusUpdate{id}}}",
            p=p["id"], b=body, s=a.status, d=today(p["config"]))
    print(json.dumps({"ok": True, "status_update": r["createProjectV2StatusUpdate"]["statusUpdate"]["id"], "project": p["url"]}))


# ---------------------------------------------------------------- setup (create or upgrade)

COLORS = ["GRAY", "BLUE", "RED", "GREEN", "PURPLE", "ORANGE", "YELLOW", "PINK"]
STATUS_COLORS = {"Open": ("GRAY", "To do"), "In Progress": ("BLUE", "A session is actively working on it"),
                 "Blocked": ("RED", "Waiting on approval or an outside party"), "Done": ("GREEN", "Finished"), "Abandoned": ("PURPLE", "Dropped")}

VIEWS = [  # name, layout, filter, visible fields, manual steps the API can't do
    ("All tasks", "TABLE_LAYOUT", None, ["Title", "Status", "Assignees", "Level", "Workstream", "Parent task", "Started", "Finished", "Last activity", "Branch / PR", "Session ID", "Summary", "Open items"], []),
    ("By workstream", "TABLE_LAYOUT", "-status:Done,Abandoned", ["Title", "Status", "Assignees", "Level", "Parent task", "Started", "Open items", "Branch / PR", "Last activity"], ["Group by: Workstream", "Sort: Started, descending"]),
    ("Status board", "BOARD_LAYOUT", None, ["Title", "Workstream", "Assignees", "Last activity"], ["Column field: Status (default)", "Sort: Last activity, descending"]),
    ("Still open", "TABLE_LAYOUT", 'status:Open,"In Progress",Blocked', ["Title", "Status", "Assignees", "Open items", "Branch / PR", "Last activity"], ["Group by: Status", "Sort: Last activity, descending"]),
    ("My tasks", "TABLE_LAYOUT", "assignee:@me -status:Done,Abandoned", ["Title", "Status", "Workstream", "Open items", "Branch / PR", "Last activity"], ["Sort: Last activity, descending"]),
    ("Finished", "TABLE_LAYOUT", "status:Done", ["Title", "Workstream", "Assignees", "Finished", "Summary", "Open items"], ["Sort: Finished, descending"]),
    ("Timeline", "ROADMAP_LAYOUT", None, [], ["Dates: Start = Started, Target = Last activity"]),
]

README_TMPL = """# {title}

One item per task. Every task is added here **before** work starts, and each Claude session keeps its own item current.

- **Status:** Open (to do) · In Progress (a session is working on it now) · Blocked (waiting on approval or someone outside) · Done · Abandoned
- **Assignee:** whose Claude session owns the item. Only the assignee's tools change it.
- **Status log:** every status change is logged at the bottom of the item (who, when, why). Changes made by dragging cards are logged by the next `project-update` run.
- **Skills:** `/gh-project-tracker:add-gh-task` (record + start a task), `/gh-project-tracker:project-update` (sync statuses with live sessions + summary), `/gh-project-tracker:create-project` (set up or repair this project). Install: https://github.com/Kenthjosh/gh-project-tracker-skill

## House rules

{rules}

{marker}
{config}
{end}
"""


def ensure_option_field(p, name, options, created, warnings):
    f = p["fields"].get(name)
    if not f:
        opts = [{"name": o, "color": COLORS[i % len(COLORS)], "description": ""} for i, o in enumerate(options)]
        gql("mutation($in:CreateProjectV2FieldInput!){createProjectV2Field(input:$in){projectV2Field{... on ProjectV2FieldCommon{id}}}}",
            **{"in": {"projectId": p["id"], "dataType": "SINGLE_SELECT", "name": name, "singleSelectOptions": opts}})
        created.append(f"field {name}")
        return
    have = {o["name"] for o in f.get("options", [])}
    missing = [o for o in options if o not in have]
    if missing:
        warnings.append(f"{name} is missing option(s) {missing}: add them in the project UI (Settings → {name}). "
                        "The API would replace the whole option list and can drop existing values.")


def cmd_setup(a):
    created, warnings, manual = [], [], []
    owner = a.owner
    if a.number:
        p = load_project(owner, int(a.number), "setup")
    else:
        if not a.title:
            die("setup needs --title for a new project (or --number for an existing one)")
        r = json.loads(gh("project", "create", "--owner", owner, "--title", a.title, "--format", "json"))
        created.append(f"project {owner}#{r['number']}")
        p = load_project(owner, int(r["number"]), "setup")
    # Status: replace options only when the project has no items yet
    st = p["fields"].get("Status")
    have = [o["name"] for o in st["options"]] if st else []
    if have != STATUSES:
        if not fetch_items(p):
            gql("mutation($in:UpdateProjectV2FieldInput!){updateProjectV2Field(input:$in){projectV2Field{... on ProjectV2FieldCommon{id}}}}",
                **{"in": {"fieldId": st["id"], "singleSelectOptions": [{"name": s, "color": STATUS_COLORS[s][0], "description": STATUS_COLORS[s][1]} for s in STATUSES]}})
            created.append("Status options")
        elif any(s not in have for s in STATUSES):
            warnings.append(f"Status options are {have}; the skills need {STATUSES}. Add the missing ones in the project UI.")
    for name in TEXT_FIELDS:
        if name not in p["fields"]:
            gh("project", "field-create", str(p["number"]), "--owner", owner, "--name", name, "--data-type", "TEXT")
            created.append(f"field {name}")
    for name in DATE_FIELDS:
        if name not in p["fields"]:
            gh("project", "field-create", str(p["number"]), "--owner", owner, "--name", name, "--data-type", "DATE")
            created.append(f"field {name}")
    workstreams = [w.strip() for w in (a.workstreams or "").split(",") if w.strip()]
    if "Standalone" not in workstreams:
        workstreams.append("Standalone")
    ensure_option_field(p, "Level", LEVELS, created, warnings)
    ensure_option_field(p, "Workstream", workstreams, created, warnings)
    p = load_project(owner, p["number"], "setup")  # refresh field ids
    # views
    existing = {v["name"]: v for v in p["views"]}
    for name, layout, flt, fields, steps in VIEWS:
        if name in existing:
            continue
        reuse = None
        if name == "All tasks":
            reuse = next((v for v in p["views"] if v["layout"] == "TABLE_LAYOUT" and re.fullmatch(r"View \d+", v["name"]) and not v["filter"]), None)
        if name == "Status board":
            reuse = next((v for v in p["views"] if v["layout"] == "BOARD_LAYOUT" and re.fullmatch(r"View \d+", v["name"]) and not v["filter"]), None)
        vis = [p["fields"][f]["id"] for f in fields if f in p["fields"]]
        if reuse:
            gql("mutation($in:UpdateProjectV2ViewInput!){updateProjectV2View(input:$in){projectV2View{id}}}",
                **{"in": {"viewId": reuse["id"], "name": name, "configuration": {"visibleFieldIds": vis}}})
            created.append(f"view {name} (renamed from {reuse['name']})")
        else:
            spec = {"projectId": p["id"], "name": name, "layout": layout}
            if layout != "ROADMAP_LAYOUT":  # roadmap views reject visible fields
                spec["configuration"] = {"visibleFieldIds": vis}
            v = gql("mutation($in:CreateProjectV2ViewInput!){createProjectV2View(input:$in){projectV2View{id}}}", **{"in": spec})
            vid = v["createProjectV2View"]["projectV2View"]["id"]
            if flt:
                gql("mutation($in:UpdateProjectV2ViewInput!){updateProjectV2View(input:$in){projectV2View{id}}}", **{"in": {"viewId": vid, "filter": flt}})
            created.append(f"view {name}")
        manual += [f"View '{name}': {s}" for s in steps]
    # repos
    for repo in a.repo or []:
        gh("project", "link", str(p["number"]), "--owner", owner, "--repo", repo)
    # README config
    cfg = dict(p["config"])
    if a.timezone:
        cfg["timezone"] = a.timezone
    cfg.setdefault("timezone", now_local({}).tzname())
    cfg.setdefault("post_status_updates", "on_change")
    cfg["repos"] = sorted(set(cfg.get("repos", [])) | set(a.repo or []))
    if a.orchestrator_item:
        cfg["orchestrator_item"] = a.orchestrator_item
    cfg["version"] = 1
    cfg_json = json.dumps(cfg, indent=2)
    readme = p["readme"] or ""
    if MARK_START in readme:
        i = readme.find(MARK_START); j = readme.find(MARK_END, i) + len(MARK_END)
        readme = readme[:i] + f"{MARK_START}\n{cfg_json}\n{MARK_END}" + readme[j:]
    else:
        rules = open(a.house_rules_file).read().strip() if a.house_rules_file else "- (Add this project's rules here: how to run tests, where to deploy, what never to touch. Sessions read this section.)"
        full = README_TMPL.format(title=p["title"], rules=rules, marker=MARK_START, config=cfg_json, end=MARK_END)
        if not readme.strip():
            readme = full
        elif "## House rules" not in readme:
            readme = readme.rstrip() + "\n\n" + full[full.index("## House rules"):]
        else:
            readme = readme.rstrip() + f"\n\n{MARK_START}\n{cfg_json}\n{MARK_END}\n"
        created.append("README (config block)")
    gql("mutation($p:ID!,$r:String!){updateProjectV2(input:{projectId:$p,readme:$r}){projectV2{id}}}", p=p["id"], r=readme)
    if a.description:
        gql("mutation($p:ID!,$d:String!){updateProjectV2(input:{projectId:$p,shortDescription:$d}){projectV2{id}}}", p=p["id"], d=a.description)
    for c in a.collaborator or []:
        login, _, role = c.partition(":")
        uid = json.loads(gh("api", f"users/{login}"))["node_id"]
        gql("mutation($in:UpdateProjectV2CollaboratorsInput!){updateProjectV2Collaborators(input:$in){collaborators{totalCount}}}",
            **{"in": {"projectId": p["id"], "collaborators": [{"userId": uid, "role": (role or "WRITER").upper()}]}})
        created.append(f"collaborator {login} ({(role or 'WRITER').upper()})")
    manual += ["Workflows (Project → ⋯ → Workflows): GitHub's built-in automations can't be turned on through the API. "
               "They only act on real issues and pull requests, not on draft items: 'Item closed' and 'Pull request merged' → Status Done, "
               "'Auto-archive items' (e.g. is:closed updated:<@today-14d). Optional."]
    # seed status logs for items that have none
    seeded = []
    if a.seed_logs:
        for item in fetch_items(p):
            if item.get("Status") and not item["last_logged_status"]:
                write_log(p, item, f"- {stamp(cfg)} · (not logged) → {item['Status']} · @{me()['login']} · {a.seed_logs}")
                seeded.append(item["title"])
    print(json.dumps({"ok": True, "project": p["url"], "number": p["number"], "created": created, "warnings": warnings,
                      "manual_steps": manual, "seeded_logs": len(seeded), "config": cfg}, indent=2))


# ---------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--owner"); ap.add_argument("--number", type=int); ap.add_argument("--cwd")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("find")
    s = sub.add_parser("items"); s.add_argument("--mine", action="store_true"); s.add_argument("--open", action="store_true"); s.add_argument("--body", action="store_true")
    s = sub.add_parser("create")
    s.add_argument("--title", required=True); s.add_argument("--status", choices=STATUSES); s.add_argument("--level"); s.add_argument("--workstream")
    s.add_argument("--summary"); s.add_argument("--open-items"); s.add_argument("--branch"); s.add_argument("--session"); s.add_argument("--parent")
    s.add_argument("--body", help="markdown body, e.g. the step checklist"); s.add_argument("--no-assign", action="store_true"); s.add_argument("--actor", default="add-gh-task")
    s = sub.add_parser("set"); s.add_argument("item"); s.add_argument("field"); s.add_argument("value"); s.add_argument("--no-touch", action="store_true")
    s = sub.add_parser("status"); s.add_argument("item"); s.add_argument("new", choices=STATUSES); s.add_argument("--reason", default=""); s.add_argument("--actor", default="session")
    s = sub.add_parser("catchup"); s.add_argument("--mine", action="store_true")
    s = sub.add_parser("post-update"); s.add_argument("--body-file", required=True); s.add_argument("--status", default="ON_TRACK", choices=["ON_TRACK", "AT_RISK", "OFF_TRACK", "COMPLETE", "INACTIVE"])
    s = sub.add_parser("setup")
    s.add_argument("--title"); s.add_argument("--repo", action="append"); s.add_argument("--workstreams"); s.add_argument("--timezone")
    s.add_argument("--orchestrator-item"); s.add_argument("--house-rules-file"); s.add_argument("--description")
    s.add_argument("--collaborator", action="append", help="login[:READER|WRITER|ADMIN]"); s.add_argument("--seed-logs", metavar="NOTE")
    a = ap.parse_args()
    if a.cmd == "setup" and not a.owner:
        die("setup needs --owner (an org or user login)")
    {"find": cmd_find, "items": cmd_items, "create": cmd_create, "set": cmd_set, "status": cmd_status, "catchup": cmd_catchup,
     "post-update": cmd_post_update, "setup": cmd_setup}[a.cmd](a)


if __name__ == "__main__":
    main()
