#!/usr/bin/env python3
"""Collect one week of public GitHub activity for the Project-HAMi organization.

Window: Friday 12:00 (inclusive) to the next Friday 12:00 (exclusive), Asia/Shanghai.
Writes <out>/activity.json (raw, same shape as earlier issues) and <out>/digest.md.
"""
import argparse
import json
import subprocess
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from window import resolve_window

ORG = "Project-HAMi"
CST = timezone(timedelta(hours=8))
ISSUE_EVENTS = {
    "closed", "reopened", "labeled", "unlabeled", "assigned", "unassigned", "renamed",
    "review_requested", "review_request_removed", "ready_for_review", "convert_to_draft",
}


def gh(args, retries=3):
    for attempt in range(retries):
        p = subprocess.run(["gh", "api", "--hostname", "github.com", *args], capture_output=True, encoding="utf-8")
        if p.returncode == 0:
            return p.stdout
        err = p.stderr.strip()
        if "HTTP 409" in err or "HTTP 404" in err or "HTTP 410" in err:
            raise LookupError(err)
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(err)


def paged(path, params=None):
    """All pages, as one list."""
    args = [path, "--method", "GET", "--paginate", "--slurp", "-f", "per_page=100"]
    for k, v in (params or {}).items():
        args += ["-f", f"{k}={v}"]
    out = []
    for page in json.loads(gh(args)):
        out.extend(page)
    return out


def paged_until(path, stop, params=None, max_pages=60):
    """Newest-first listing: read pages until `stop(item)` is true for an item."""
    out = []
    for page in range(1, max_pages + 1):
        args = [path, "--method", "GET", "-f", "per_page=100", "-f", f"page={page}"]
        for k, v in (params or {}).items():
            args += ["-f", f"{k}={v}"]
        items = json.loads(gh(args))
        out.extend(items)
        if len(items) < 100 or any(stop(i) for i in items):
            return out
    raise RuntimeError(f"{path}: more than {max_pages} pages")


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def actor(u):
    if not u:
        return None
    login = u.get("login") or ""
    return {"login": login, "is_bot": u.get("type") == "Bot" or login.endswith("[bot]")}




DISCUSSIONS_QUERY = """
query($owner:String!,$name:String!){repository(owner:$owner,name:$name){
 discussions(first:50,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{
  number title url createdAt author{login __typename}
  comments(last:100){nodes{createdAt url author{login __typename}
   replies(last:50){nodes{createdAt url author{login __typename}}}}}}}}}
"""


def collect_repo(repo, start, end):
    name = repo["full_name"]
    inwin = lambda s: s is not None and start <= ts(s) < end
    since = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    until = end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    events, objects, failures = [], {}, []

    def add(kind, action, eid, at, who, url, title=None, number=None, **extra):
        events.append({"id": f"{kind}:{action}:{eid}", "kind": kind, "action": action, "at": at,
                       "actor": actor(who), "url": url, "title": title, "number": number, **extra})

    def step(label, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            failures.append({"repository": name, "step": label, "error": str(e)[:300]})

    def issues():
        for it in paged(f"repos/{name}/issues", {"state": "all", "since": since}):
            pr = it.get("pull_request")
            kind = "pr" if pr else "issue"
            objects[it["number"]] = {
                "number": it["number"], "kind": kind, "title": it["title"], "url": it["html_url"],
                "created_at": it["created_at"], "updated_at": it["updated_at"],
                "state_at_collection": it["state"], "author": actor(it.get("user")),
                "labels_at_collection": [l["name"] for l in it.get("labels", [])],
                "merged_at": (pr or {}).get("merged_at"),
            }
            if inwin(it["created_at"]):
                add(kind, "opened", it["id"], it["created_at"], it.get("user"), it["html_url"], it["title"], it["number"])
            if pr and inwin(pr.get("merged_at")):
                add("pr", "merged", it["id"], pr["merged_at"], it.get("user"), it["html_url"], it["title"], it["number"])

    def issue_events():
        items = paged_until(f"repos/{name}/issues/events", lambda e: ts(e["created_at"]) < start)
        for e in items:
            it = e.get("issue") or {}
            if not inwin(e["created_at"]) or not it:
                continue
            pr = it.get("pull_request")
            kind = "pr" if pr else "issue"
            if e["event"] == "merged":
                add("pr", "merge_performed", e["id"], e["created_at"], e.get("actor"), it["html_url"], it["title"], it["number"])
                continue
            if e["event"] not in ISSUE_EVENTS:
                continue
            if e["event"] == "closed" and pr and pr.get("merged_at") and abs((ts(pr["merged_at"]) - ts(e["created_at"])).total_seconds()) < 30:
                continue  # the close that a merge produces
            add(kind, e["event"], e["id"], e["created_at"], e.get("actor"), it["html_url"], it["title"], it["number"])

    def comments():
        for c in paged(f"repos/{name}/issues/comments", {"since": since}):
            if inwin(c["created_at"]):
                num = int(c["issue_url"].rsplit("/", 1)[1])
                add("issue_comment", "created", c["id"], c["created_at"], c.get("user"), c["html_url"], None, num)
        for c in paged(f"repos/{name}/pulls/comments", {"since": since}):
            if inwin(c["created_at"]):
                num = int(c["pull_request_url"].rsplit("/", 1)[1])
                add("review_comment", "created", c["id"], c["created_at"], c.get("user"), c["html_url"], None, num)

    def reviews():
        for num in [n for n, o in objects.items() if o["kind"] == "pr"]:
            for r in paged(f"repos/{name}/pulls/{num}/reviews"):
                if r.get("state") != "PENDING" and inwin(r.get("submitted_at")):
                    add("review", "submitted", r["id"], r["submitted_at"], r.get("user"), r["html_url"],
                        objects[num]["title"], num, state=r["state"])

    def commits():
        for c in paged(f"repos/{name}/commits", {"sha": repo["default_branch"], "since": since, "until": until}):
            at = c["commit"]["committer"]["date"]
            if inwin(at):
                add("commit", "committed", c["sha"], at, c.get("author"), c["html_url"],
                    c["commit"]["message"].split("\n", 1)[0][:200])

    def releases():
        for r in paged(f"repos/{name}/releases"):
            if not r.get("draft") and inwin(r.get("published_at")):
                add("release", "published", r["id"], r["published_at"], r.get("author"), r["html_url"], r.get("tag_name"))

    def discussions():
        if not repo.get("has_discussions"):
            return
        owner, short = name.split("/")
        data = json.loads(gh(["graphql", "-f", f"query={DISCUSSIONS_QUERY}", "-f", f"owner={owner}", "-f", f"name={short}"]))
        gact = lambda a: {"login": a["login"], "type": "Bot" if a["__typename"] == "Bot" else "User"} if a else None
        for d in data["data"]["repository"]["discussions"]["nodes"]:
            if inwin(d["createdAt"]):
                add("discussion", "opened", d["url"], d["createdAt"], gact(d["author"]), d["url"], d["title"], d["number"])
            for c in d["comments"]["nodes"]:
                if inwin(c["createdAt"]):
                    add("discussion_comment", "created", c["url"], c["createdAt"], gact(c["author"]), c["url"], d["title"], d["number"])
                for rp in c["replies"]["nodes"]:
                    if inwin(rp["createdAt"]):
                        add("discussion_reply", "created", rp["url"], rp["createdAt"], gact(rp["author"]), rp["url"], d["title"], d["number"])

    def public_metadata():
        current = json.loads(gh([f"repos/{name}"]))
        if current.get("private", True) or current.get("visibility") != "public":
            raise ValueError("Repository is no longer public")
        return current

    try:
        public_metadata()
    except Exception:
        return {"name": name, "events": [], "objects": [], "archived": repo["archived"]}, [
            {"repository": name, "step": "visibility", "error": "Public visibility could not be verified"}]

    step("issues", issues)
    with ThreadPoolExecutor(6) as pool:
        for label, fn in [("issue_events", issue_events), ("comments", comments), ("reviews", reviews),
                          ("commits", commits), ("releases", releases), ("discussions", discussions)]:
            pool.submit(step, label, fn)

    try:
        public_metadata()
    except Exception:
        return {"name": name, "events": [], "objects": [], "archived": repo["archived"]}, [
            {"repository": name, "step": "visibility", "error": "Public visibility could not be verified; collected content discarded"}]

    seen, unique = set(), []
    for e in sorted(events, key=lambda e: e["at"]):
        if e["id"] not in seen:
            seen.add(e["id"])
            unique.append(e)
    return {
        "name": name, "url": repo["html_url"], "archived": repo["archived"],
        "default_branch": repo["default_branch"], "stars_at_collection": repo["stargazers_count"],
        "forks_at_collection": repo["forks_count"], "objects": sorted(objects.values(), key=lambda o: o["number"]),
        "events": unique,
    }, failures


def summarize(repos):
    counts_e, counts_u = Counter(), defaultdict(set)
    people, bots = defaultdict(Counter), defaultdict(Counter)
    code_authors, unknown = set(), 0
    for r in repos:
        for e in r["events"]:
            key = f"{e['kind']}_{e['action']}"
            counts_e[key] += 1
            counts_u[key].add((r["name"], e["number"] if e["number"] is not None else e["id"]))
            a = e["actor"]
            if not a or not a["login"]:
                unknown += 1
                continue
            (bots if a["is_bot"] else people)[a["login"]][key] += 1
            if key in ("pr_merged", "commit_committed") and not a["is_bot"]:
                code_authors.add(a["login"])
    counts = {}
    for k in sorted(counts_e):
        counts[f"{k}_events"] = counts_e[k]
        counts[f"{k}_unique"] = len(counts_u[k])
    return {
        "counts": counts,
        "people": {k: dict(v) for k, v in sorted(people.items(), key=lambda kv: kv[0].lower())},
        "bots": {k: dict(v) for k, v in sorted(bots.items())},
        "active_people": len(people), "active_bots": len(bots),
        "code_authors": sorted(code_authors, key=str.lower),
        "unknown_actor_events": unknown,
        "active_repositories": sum(1 for r in repos if r["events"]),
    }


def digest(data):
    if data["failures"]:
        return "# 数据不完整：指标未知，禁止填零或制作数字海报\n\n" + "\n".join(
            f"- {f['repository']}: {f['step']} 采集失败" for f in data["failures"]) + "\n\nactivity.json 仅含已观察事件，不能作为完整总数。\n"
    s, c = data["summary"], data["summary"]["counts"]
    g = lambda k: c.get(k, 0)
    L = [f"# HAMi weekly digest: {data['period']['start']} to {data['period']['end_exclusive']} (exclusive)", ""]
    L += [f"- repositories covered: {len(data['repositories'])} (archived: "
          f"{sum(r['archived'] for r in data['repositories'])}); with activity: {s['active_repositories']}",
          f"- collection: {data['collection_started_at']} to {data['collection_finished_at']} UTC; failures: {len(data['failures'])}",
          f"- active accounts: {s['active_people'] + s['active_bots']} = {s['active_people']} non-bot + {s['active_bots']} bot",
          f"- merge contributors (non-bot merged-PR authors ∪ default-branch commit authors): {len(s['code_authors'])}",
          f"- events with no actor: {s['unknown_actor_events']}", ""]

    def split(key):
        b = sum(v.get(key, 0) for v in s["bots"].values())
        people = sum(v.get(key, 0) for v in s["people"].values())
        unknown = g(key + "_events") - people - b
        return f"{g(key + '_events')} (non-bot {people}, bot {b}, unknown {unknown}; unique items {g(key + '_unique')})"

    L += ["## Counts (events; unique = distinct issues/PRs touched)", ""]
    for label, key in [("issues opened", "issue_opened"), ("issues closed", "issue_closed"), ("issues reopened", "issue_reopened"),
                       ("PRs opened", "pr_opened"), ("PRs merged, by author", "pr_merged"), ("PRs closed unmerged", "pr_closed"),
                       ("PRs reopened", "pr_reopened"), ("reviews submitted", "review_submitted"),
                       ("issue/PR conversation comments", "issue_comment_created"), ("PR inline comments", "review_comment_created"),
                       ("default-branch commits", "commit_committed"), ("releases published", "release_published"),
                       ("discussions opened", "discussion_opened"), ("discussion comments", "discussion_comment_created"),
                       ("discussion replies", "discussion_reply_created"), ("review requests", "pr_review_requested"),
                       ("PR labeled", "pr_labeled"), ("PR unlabeled", "pr_unlabeled"), ("issue labeled", "issue_labeled")]:
        L.append(f"- {label}: {split(key)}")
    L += ["", "## Per repository", "", "| repo | issues opened/closed | PRs opened/merged | reviews | commits | releases |", "|-|-|-|-|-|-|"]
    for r in data["repositories"]:
        k = Counter(f"{e['kind']}_{e['action']}" for e in r["events"])
        L.append(f"| {r['name'].split('/')[1]}{'（归档）' if r['archived'] else ''} | {k['issue_opened']} / {k['issue_closed']} | "
                 f"{k['pr_opened']} / {k['pr_merged']} | {k['review_submitted']} | {k['commit_committed']} | {k['release_published']} |")

    L += ["", "## Accounts (non-bot), by merged PRs then reviews", "",
          "| login | PRs opened | PRs merged (author) | reviews | comments: conversation / inline | commits |", "|-|-|-|-|-|-|"]
    row = lambda n, v: (f"| {n} | {v.get('pr_opened', 0)} | {v.get('pr_merged', 0)} | {v.get('review_submitted', 0)} | "
                        f"{v.get('issue_comment_created', 0)} / {v.get('review_comment_created', 0)} | {v.get('commit_committed', 0)} |")
    for n, v in sorted(s["people"].items(), key=lambda kv: (-kv[1].get("pr_merged", 0), -kv[1].get("review_submitted", 0), -sum(kv[1].values()))):
        L.append(row(n, v))
    L += ["", "## Bots", ""] + [f"- {n}: {json.dumps(v, ensure_ascii=False)}" for n, v in s["bots"].items()]
    L += ["", "## Merge contributors", "", "、".join(s["code_authors"])]

    def listing(title, kind, action, fmt):
        L.extend(["", f"## {title}", ""])
        for r in data["repositories"]:
            for e in r["events"]:
                if e["kind"] == kind and e["action"] == action:
                    L.append(fmt(r, e))

    who = lambda e: (e["actor"] or {}).get("login", "?")
    objs = {(r["name"], o["number"]): o for r in data["repositories"] for o in r["objects"]}
    state = lambda r, e: objs.get((r["name"], e["number"]), {}).get("state_at_collection", "?")
    labels = lambda r, e: ",".join(objs.get((r["name"], e["number"]), {}).get("labels_at_collection", []))
    listing("Merged PRs (author)", "pr", "merged", lambda r, e: f"- [{r['name']}#{e['number']}]({e['url']}) {e['title']} — {who(e)}")
    listing("Issues opened", "issue", "opened", lambda r, e: f"- [{r['name']}#{e['number']}]({e['url']}) {e['title']} — {who(e)}; now {state(r, e)}; labels: {labels(r, e)}")
    listing("Issues closed", "issue", "closed", lambda r, e: f"- [{r['name']}#{e['number']}]({e['url']}) {e['title']} — closed by {who(e)}")
    listing("Releases", "release", "published", lambda r, e: f"- {r['name']} · {e['title']} · {ts(e['at']).astimezone(CST):%m-%d %H:%M} 北京时间 · {e['url']}")
    listing("Discussions opened", "discussion", "opened", lambda r, e: f"- [{r['name']}#{e['number']}]({e['url']}) {e['title']} — {who(e)}")
    if data["failures"]:
        L += ["", "## FAILURES (say so in the report)", ""] + [f"- {json.dumps(f, ensure_ascii=False)}" for f in data["failures"]]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", required=True, help="Friday end date YYYY-MM-DD, at 12:00 Asia/Shanghai")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    now = datetime.now(timezone.utc)
    start, end = resolve_window(a.end, now=now)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)  # use a fresh run directory, preserve earlier artifacts

    repos = sorted(paged(f"orgs/{ORG}/repos", {"type": "public"}), key=lambda r: r["full_name"].lower())
    if any(r.get("private", True) or not r["full_name"].startswith(ORG + "/") for r in repos):
        sys.exit("Repository listing contains non-public or out-of-organization data")
    data = {"schema_version": 3, "organization": ORG, "scope": "public",
            "period": {"start": start.isoformat(), "end_exclusive": end.isoformat(), "timezone": "Asia/Shanghai"},
            "collection_started_at": now.isoformat(), "repositories": [], "failures": [],
            "expected_repositories": [r["full_name"] for r in repos]}
    with ThreadPoolExecutor(4) as pool:
        for rec, fails in pool.map(lambda r: collect_repo(r, start, end), repos):
            data["repositories"].append(rec)
            data["failures"].extend(fails)
    data["status"] = "complete" if not data["failures"] else "partial"
    data["collection_finished_at"] = datetime.now(timezone.utc).isoformat()
    data["summary"] = summarize(data["repositories"])
    data["summary_scope"] = "observed_only" if data["failures"] else "collected_scope"

    (out / "activity.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "digest.md").write_text(digest(data), encoding="utf-8")
    print(f"wrote {out}/activity.json and {out}/digest.md; status={data['status']}; failures={len(data['failures'])}")
    if data["failures"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
