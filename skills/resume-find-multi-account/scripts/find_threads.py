"""
Find old AI threads (Claude, Codex, ChatGPT, … everything AgentsView indexes) by search terms
and/or by folder, print a concise overview with AgentsView links, and export picked threads as
Markdown for a Claude Project.

Uses the local AgentsView HTTP API (default http://127.0.0.1:8080, override with AGENTSVIEW_URL;
AGENTSVIEW_TOKEN is sent as a bearer token when set). If AgentsView is not running, `--start`
launches it through the `agentsview` shim / AGENTSVIEW_LAUNCHER and waits for it; without
`--start` the script says so and, for folder searches, falls back to scanning
~/.claude/projects directly (Claude Code CLI threads only).

Usage
-----
  find_threads.py status
  find_threads.py recent --no-archive --limit 5 --json
  find_threads.py find --q invoice --path C:/projects/example
  find_threads.py find --path ~/projects/example --since 2026-01-01 --json
  find_threads.py export --pick 1,4          (numbers from the last find)
  find_threads.py export --id <session-id> --out docs/old-threads

  --q        search term (repeatable); local title/path metadata plus optional archive full-text
  --path     folder (repeatable); finds threads whose working directory is the folder or below it,
             grouped per directory (Claude CLI groups threads by directory the same way)
  --agent    limit to one provider, e.g. claude, codex
  --limit    max search hits per term (default 25)
  --start    start AgentsView if it is not running (ask the user first)
  --json     machine-readable output (ids, titles, links) for a calling skill
  --skip-recent N  leave out threads active in the last N minutes (default 0), which can keep the
             calling session itself out of the results; 0 includes everything

Read-only against AgentsView; `export` writes only into --out and never overwrites a file that
differs unless --force is given.
"""

# @mcp-tool
# @description Find old AI threads across every provider AgentsView indexes, by search terms (--q) and/or folders (--path, includes subfolders, grouped per working directory), and print an overview with AgentsView links. `export --id` writes picked threads as Markdown with a handoff-summary header for a Claude Project. `status` checks whether AgentsView is running; --start launches it.
# @venv general
# @arg action (required): status | find | recent | export | inventory
# @arg --codex-home: Additional accessible local Codex store (repeatable, all owners)
# @arg --q: Search term (repeatable)
# @arg --path: Folder to look under (repeatable)
# @arg --agent: Limit to a provider such as claude or codex
# @arg --since: Only threads active on or after YYYY-MM-DD
# @arg --id: Session id to export (repeatable)
# @arg --pick: Numbers from the last find output to export, e.g. 1,4
# @arg --out: Export folder (default _imported-threads in the current directory)
# @arg --start: Launch AgentsView if it is not running
# @arg --no-archive: Local-only discovery without contacting AgentsView
# @arg --json: Machine-readable output

from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("AGENTSVIEW_URL", "http://127.0.0.1:8080").rstrip("/")
_base_url = urllib.parse.urlsplit(BASE)
if (_base_url.scheme not in {"http", "https"}
        or _base_url.hostname not in {"127.0.0.1", "localhost", "::1"}
        or _base_url.username or _base_url.password or _base_url.query or _base_url.fragment):
    sys.exit("AGENTSVIEW_URL must be an HTTP(S) loopback URL without credentials, query or fragment")


# ──────────────────────────────────────────────────────────────
# AgentsView API
# ──────────────────────────────────────────────────────────────

class Unreachable(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Archive responses must not redirect private queries or bearer headers elsewhere."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api(path: str, raw: bool = False, **params):
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    url = f"{BASE}/api/v1{path}" + (f"?{q}" if q else "")
    req = urllib.request.Request(url, headers={"Accept": "text/markdown" if raw else "application/json"})
    if os.environ.get("AGENTSVIEW_TOKEN"):
        req.add_header("Authorization", "Bearer " + os.environ["AGENTSVIEW_TOKEN"])
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(req, timeout=20) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"AgentsView {path} returned HTTP {e.code}") from None
    except (urllib.error.URLError, OSError):
        raise Unreachable(f"AgentsView is not reachable at {BASE}") from None
    return body.decode("utf-8", "replace") if raw else json.loads(body)


def is_up() -> bool:
    try:
        api("/stats")
        return True
    except (Unreachable, RuntimeError):
        return False


def start_agentsview(wait: int = 60) -> bool:
    launcher = os.environ.get("AGENTSVIEW_LAUNCHER")
    if launcher and Path(launcher).is_file():
        if Path(launcher).suffix.lower() == ".ps1":
            if os.name != "nt":
                print("PowerShell launcher needs Windows; start AgentsView manually.", file=sys.stderr)
                return False
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", launcher, "-NoBrowser"]
        else:
            cmd = [launcher, "-NoBrowser"]
    elif shutil.which("agentsview"):
        cmd = [shutil.which("agentsview"), "-NoBrowser"]
    else:
        print("Cannot start AgentsView: no AGENTSVIEW_LAUNCHER and no `agentsview` on PATH.", file=sys.stderr)
        return False
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
                     start_new_session=os.name != "nt")
    for _ in range(wait):
        if is_up():
            return True
        time.sleep(1)
    return False


def link(session_id: str, ordinal: int | None = None) -> str:
    """Mirror AgentsView's frontend route: /sessions/<id> or /sessions/<provider>/<raw-id>."""
    if ":" in session_id:
        prov, raw = session_id.split(":", 1)
        path = f"/sessions/{urllib.parse.quote(prov, safe='')}/{urllib.parse.quote(raw, safe='')}"
    else:
        path = f"/sessions/{urllib.parse.quote(session_id, safe='')}"
    return BASE + path + (f"?msg={ordinal}" if ordinal is not None else "")


# ──────────────────────────────────────────────────────────────
# Thread records
# ──────────────────────────────────────────────────────────────

def norm_path(p: str) -> str:
    p = os.path.expanduser(p or "").replace("\\", "/").rstrip("/")
    if p.startswith("//?/"):
        p = p[4:]
    p = re.sub(r"^/mnt/([a-z])/", lambda m: m.group(1) + ":/", p)  # WSL view of a Windows drive
    return p.lower() if re.match(r"^[A-Za-z]:/", p) or p.startswith("//") else p


def under(cwd: str, root: str) -> bool:
    c, r = norm_path(cwd), norm_path(root)
    return bool(c) and (c == r or c.startswith(r + "/"))


def plain(text: str) -> str:
    """Collapse to one line of plain text that cannot break a Markdown list."""
    text = re.sub(r"<[^>]*>", " ", text or "")              # tags, wake/system envelopes, <mark>
    text = re.sub(r"\]\([^)\s]*\)", "]", text)                 # drop markdown link targets
    text = " ".join(text.split())
    return text.replace("[", "(").replace("]", ")").replace("`", "'")


def title_of(s: dict) -> str:
    t = ""
    for cand in (s.get("display_name"), s.get("name"), s.get("first_message")):
        if cand and not str(cand).lstrip().startswith("<"):
            t = cand
            break
    t = plain(str(t)) or "(untitled)"
    return t if len(t) <= 90 else t[:89] + "…"


def thread(s: dict, snippet: str = "", ordinal: int | None = None) -> dict:
    sid = s.get("id") or s.get("session_id", "")
    return {
        "id": sid,
        "title": s.get("display_name") or s.get("name") or title_of(s),
        "agent": s.get("agent", ""),
        "project": s.get("project", ""),
        "cwd": s.get("cwd", ""),
        "started": (s.get("started_at") or s.get("created_at") or "")[:10],
        "last_active": (s.get("ended_at") or s.get("session_ended_at") or s.get("started_at") or "")[:10],
        "messages": s.get("message_count"),
        "snippet": plain(snippet)[:160],
        "last_ts": s.get("ended_at") or s.get("session_ended_at") or s.get("started_at") or "",
        "link": link(sid, ordinal),
        "account": s.get("account", "unknown"),
        "evidence": s.get("evidence", "agentsview"),
    }


def _looks_like_tool_call(snippet: str) -> bool:
    s = (snippet or "").lstrip(" .…")
    return s.startswith(("```", "{", "[Bash", "[Edit", "[Read")) or '"search_query"' in s


def is_recent(t: dict, minutes: int) -> bool:
    if minutes <= 0 or not t.get("last_ts"):
        return False
    try:
        ts = dt.datetime.fromisoformat(t["last_ts"].replace("Z", "+00:00"))
    except ValueError:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=dt.timezone.utc)
    return dt.datetime.now(dt.timezone.utc) - ts < dt.timedelta(minutes=minutes)


MORE: dict[str, int] = {}


def codex_inventory(homes: list[str]) -> tuple[list[dict], list[dict]]:
    """Read every owner in explicitly accessible local stores; never change app state."""
    records, coverage = [], []
    for home in dict.fromkeys(str(Path(h).expanduser().resolve()) for h in homes):
        root = Path(home)
        db = root / "state_5.sqlite"
        report = {"home": home, "status": "unavailable"}
        coverage.append(report)
        if not db.is_file():
            continue
        try:
            with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
                con.row_factory = sqlite3.Row
                columns = {r[1] for r in con.execute("pragma table_info(threads)")}
                if not {"id", "cwd", "updated_at", "rollout_path"} <= columns:
                    report["status"] = "unsupported schema; use current native tools"
                    continue
                wanted = [k for k in ("id", "name", "title", "cwd", "updated_at",
                          "created_at", "rollout_path", "creator_account_id", "archived",
                          "agent_role", "thread_source") if k in columns]
                rows = con.execute("select " + ",".join(wanted) + " from threads").fetchall()
            for row in rows:
                r = dict(row)
                owner = r.get("creator_account_id")
                account = ("sha256:" + hashlib.sha256(owner.encode()).hexdigest()[:12]
                           if owner else "unknown")
                stamp = dt.datetime.fromtimestamp(r["updated_at"], dt.timezone.utc).isoformat()
                t = thread({"id": "codex:" + r["id"], "name": r.get("name") or r.get("title"),
                            "cwd": r["cwd"], "agent": "codex", "ended_at": stamp,
                            "account": account, "evidence": "local Codex index"})
                t.update({"rollout_exists": Path(r["rollout_path"]).is_file(),
                          "codex_home": home, "archived": r.get("archived"),
                          "agent_role": r.get("agent_role"),
                          "thread_source": r.get("thread_source")})
                records.append(t)
            report.update(status="read", threads=len(rows),
                          ownership="available" if "creator_account_id" in columns else "unknown")
        except (sqlite3.Error, OSError, ValueError, TypeError, OverflowError) as exc:
            report["status"] = "cannot inspect: " + type(exc).__name__
    return records, coverage


def merge_local(terms: dict, folders: dict, records: list[dict], agent: str,
                since: str, skip_recent: int) -> None:
    """Enrich indexed hits and add local metadata matches, never claim full-text coverage."""
    if agent and agent != "codex":
        return
    by_id = {r["id"]: r for r in records}
    for hits in list(terms.values()) + [hits for dirs in folders.values() for hits in dirs.values()]:
        for i, hit in enumerate(hits):
            if hit["id"] in by_id:
                hits[i] = {**hit, **by_id[hit["id"]], "link": hit["link"]}
    for r in records:
        if (since and r["last_ts"][:10] < since) or is_recent(r, skip_recent):
            continue
        for term, hits in terms.items():
            if term.casefold() in (r["title"] + " " + r["cwd"]).casefold():
                if not any(t["id"] == r["id"] for t in hits):
                    hits.append(dict(r))
        for root, dirs in folders.items():
            if under(r["cwd"], root):
                if not any(t["id"] == r["id"] for hits in dirs.values() for t in hits):
                    _add(dirs, r["cwd"], dict(r))
    for hits in list(terms.values()) + [hits for dirs in folders.values() for hits in dirs.values()]:
        hits.sort(key=lambda t: t["last_ts"], reverse=True)


def recent_sessions(local: list[dict], archived: list[dict], agent: str,
                    since: str, paths: list[str], limit: int) -> list[dict]:
    """Latest candidates per owner, preserving exact IDs for a user selection."""
    candidates = {t["id"]: thread(t) for t in archived}
    for t in local:
        candidates[t["id"]] = {**candidates.get(t["id"], {}), **t}
    groups = {}
    for t in candidates.values():
        if agent and t["agent"] != agent:
            continue
        if since and t["last_ts"][:10] < since:
            continue
        if paths and not any(under(t["cwd"], p) for p in paths):
            continue
        key = (t["agent"], t.get("account", "unknown"))
        groups.setdefault(key, []).append(t)
    out = []
    for (provider, account), hits in sorted(groups.items()):
        hits = recent_display([{"sessions": hits}])
        out.append({"provider": provider, "account": account, "total_candidates": len(hits),
                    "sessions": hits[:limit]})
    for number, t in enumerate(recent_display(out), 1):
        t["n"] = number
    return out


def recent_display(groups: list[dict]) -> list[dict]:
    """One newest-first display across accounts, comparing actual timestamp instants."""
    def instant(t):
        try:
            stamp = dt.datetime.fromisoformat(t.get("last_ts", "").replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=dt.timezone.utc)
            return stamp.timestamp()
        except (ValueError, OverflowError, OSError):
            return float("-inf")
    return sorted((t for g in groups for t in g["sessions"]),
                  key=lambda t: (-instant(t), t["id"]))


def search_terms(terms: list[str], agent: str, since: str, limit: int,
                 skip_recent: int = 0) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for term in terms:
        res = api("/search", q=term, limit=min(limit * 3, 100), sort="relevance", date_from=since)
        hits_by_sid: dict[str, list[dict]] = {}
        for hit in res.get("results", []):
            sid = hit.get("session_id")
            if not sid or (agent and hit.get("agent") and hit["agent"] != agent):
                continue
            hits_by_sid.setdefault(sid, []).append(hit)
        best: dict[str, dict] = {}
        for sid, hits in hits_by_sid.items():
            if len(best) >= limit:
                MORE[term] = MORE.get(term, 0) + 1
                continue
            # prefer the most relevant hit whose snippet is prose, not tool-call JSON
            hit = next((h for h in hits if not _looks_like_tool_call(h.get("snippet", ""))), hits[0])
            try:
                meta = api("/sessions/" + urllib.parse.quote(sid, safe=""))
                meta = meta.get("session", meta)
            except RuntimeError:
                meta = {}
            t = thread({**hit, **meta, "id": sid}, hit.get("snippet", ""), hit.get("ordinal"))
            if is_recent(t, skip_recent):
                MORE.setdefault("_skipped_recent", 0)
                MORE["_skipped_recent"] += 1
                continue
            best[sid] = t
        if res.get("next"):
            MORE[term] = MORE.get(term, 0) + 1  # server has further pages
        out[term] = sorted(best.values(), key=lambda t: t["last_ts"], reverse=True)
    return out


def all_sessions(agent: str, since: str):
    cursor = None
    seen = set()
    while True:
        page = api("/sessions", limit=200, cursor=cursor, agent=agent, date_from=since,
                   include_one_shot="true")
        yield from page.get("sessions", [])
        cursor = page.get("next_cursor")
        if not cursor:
            return
        if cursor in seen:
            raise RuntimeError("AgentsView repeated a pagination cursor; coverage incomplete")
        seen.add(cursor)


def _add(dirs: dict[str, list[dict]], cwd: str, t: dict) -> None:
    """Group by directory, treating C:\\x, C:/x and /mnt/c/x as the same place."""
    key = next((k for k in dirs if norm_path(k) == norm_path(cwd)), cwd)
    dirs.setdefault(key, []).append(t)


def scan_paths(paths: list[str], agent: str, since: str,
               skip_recent: int = 0) -> dict[str, dict[str, list[dict]]]:
    """{root: {cwd: [threads]}} via AgentsView session list (all providers)."""
    found = {p: {} for p in paths}
    for s in all_sessions(agent, since):
        for root in paths:
            if under(s.get("cwd", ""), root):
                t = thread(s)
                if not is_recent(t, skip_recent):
                    _add(found[root], s["cwd"], t)
    for dirs in found.values():
        for lst in dirs.values():
            lst.sort(key=lambda t: t["last_ts"], reverse=True)
    return found


def scan_paths_offline(paths: list[str]) -> dict[str, dict[str, list[dict]]]:
    """Fallback without AgentsView: Claude Code CLI transcripts in ~/.claude/projects."""
    root_dir = Path.home() / ".claude" / "projects"
    found = {p: {} for p in paths}
    if not root_dir.is_dir():
        return found
    for proj in root_dir.iterdir():
        for f in proj.glob("*.jsonl"):
            cwd, title, first, stamps = "", "", "", []
            with f.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        r = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    cwd = cwd or r.get("cwd", "")
                    if r.get("type") == "summary":
                        title = title or r.get("summary", "")
                    if r.get("type") in ("custom-title", "ai-title"):
                        title = r.get("customTitle") or r.get("aiTitle") or title
                    if not first and r.get("type") == "user" and isinstance(r.get("message", {}).get("content"), str):
                        first = r["message"]["content"]
                    if r.get("timestamp"):
                        stamps.append(r["timestamp"])
            for root in paths:
                if under(cwd, root):
                    t = thread({"id": f.stem, "display_name": title, "first_message": first, "agent": "claude",
                                "cwd": cwd, "started_at": min(stamps) if stamps else "",
                                "ended_at": max(stamps) if stamps else ""})
                    t["link"] = str(f)
                    _add(found[root], cwd, t)
    return found


# ──────────────────────────────────────────────────────────────
# Overview
# ──────────────────────────────────────────────────────────────

def fmt_thread(i: int, t: dict, show_cwd: bool) -> str:
    bits = [t["agent"], t["last_ts"], "account=" + t.get("account", "unknown")]
    if t.get("messages"):
        bits.append(f"{t['messages']} msgs")
    if show_cwd and t.get("cwd"):
        bits.append(t["cwd"])
    safe_title = plain(re.sub(r"[\x00-\x1f\x7f]", " ", t['title']))
    line = f"{i}. [{safe_title}]({t['link']}) · " + " · ".join(b for b in bits if b)
    if t.get("snippet"):
        line += f"\n   > {t['snippet']}"
    return line


def number_threads(terms: dict, folders: dict) -> list[dict]:
    """Give every distinct thread one number, in display order, shared across all sections."""
    order: list[dict] = []
    seen: dict[str, int] = {}
    groups = list(terms.values()) + [lst for dirs in folders.values()
                                     for _, lst in sorted(dirs.items(), key=lambda kv: -len(kv[1]))]
    for lst in groups:
        for t in lst:
            if t["id"] not in seen:
                seen[t["id"]] = len(order) + 1
                order.append(t)
            t["n"] = seen[t["id"]]
    return order


LAST_FIND = Path(os.environ.get("RESUME_FIND_STATE_HOME",
                 str(Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".cache")))
                     / "resume-find-multi-account"))) / "last-find.json"


def save_last(order: list[dict]) -> None:
    try:
        LAST_FIND.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=LAST_FIND.parent,
                                         delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(json.dumps([{"n": t["n"], "id": t["id"]} for t in order]))
        os.replace(temporary, LAST_FIND)
    except OSError:
        print("Could not save picks; use exact session IDs.", file=sys.stderr)


def resolve_picks(picks: list[str]) -> list[str]:
    nums = [int(x) for p in picks for x in re.split(r"[,\s]+", p) if x.strip()]
    if not nums:
        return []
    if not LAST_FIND.exists():
        sys.exit("--pick needs a previous `find` run on this machine; use --id instead.")
    by_n = {r["n"]: r["id"] for r in json.loads(LAST_FIND.read_text(encoding="utf-8"))}
    missing = [n for n in nums if n not in by_n]
    if missing:
        sys.exit(f"--pick numbers not in the last find results: {missing}")
    return [by_n[n] for n in nums]


def overview(terms: dict[str, list[dict]], folders: dict[str, dict[str, list[dict]]], offline: bool) -> str:
    out: list[str] = []
    for term, hits in terms.items():
        more = " (more exist; raise --limit or narrow with --since/--agent)" if MORE.get(term) else ""
        out.append(f"## Threads matching “{term}”: {len(hits)}{more}")
        out += [fmt_thread(t["n"], t, True) for t in hits] or ["(none)"]
        out.append("")
    if MORE.get("_skipped_recent"):
        out += [f"(Left out {MORE['_skipped_recent']} thread(s) active in the last --skip-recent minutes, "
                "likely the current session; use --skip-recent 0 to include them.)", ""]
    for root, dirs in folders.items():
        total = sum(len(v) for v in dirs.values())
        src = "Claude CLI transcripts only (AgentsView offline)" if offline else "all providers"
        if not dirs:
            out += [f"## Under {root}: no threads found ({src})", ""]
            continue
        out.append(f"## Under {root}: {len(dirs)} director{'y' if len(dirs) == 1 else 'ies'} with "
                   f"{total} threads ({src})")
        for cwd, lst in sorted(dirs.items(), key=lambda kv: -len(kv[1])):
            out.append(f"\n### {cwd}: {len(lst)} thread{'s' if len(lst) != 1 else ''}")
            out += [fmt_thread(t["n"], t, False) for t in lst]
        out.append("")
    in_terms = {t["id"] for hits in terms.values() for t in hits}
    in_dirs = {t["id"] for dirs in folders.values() for lst in dirs.values() for t in lst}
    both = in_terms & in_dirs
    if terms and folders:
        out.append(f"{len(both)} thread(s) matched both a search term and a folder.")
    out.append("\nThreads are numbered once across all sections. Export picks with "
               "`export --pick 1,4 [--out DIR]`.")
    return "\n".join(out).rstrip() + "\n"


# ──────────────────────────────────────────────────────────────
# Export
# ──────────────────────────────────────────────────────────────

def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "thread"


def export(ids: list[str], out: Path, force: bool) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for sid in ids:
        q = urllib.parse.quote(sid, safe="")
        meta = api("/sessions/" + q)
        meta = meta.get("session", meta)
        t = thread({**meta, "id": sid})
        body = api(f"/sessions/{q}/md", raw=True)
        head = ["---"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in {
            "title": t["title"], "agent": t["agent"], "source_id": sid, "cwd": t["cwd"],
            "started": t["started"], "last_active": t["last_active"], "agentsview": t["link"],
            "imported": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}.items()] + [
            "---", "", f"# {t['title']}", "", "## Handoff summary", "",
            "_Not yet summarised: replace with goal, decisions, current state, open questions, next steps._",
            "", "## Transcript (AgentsView export)", ""]
        md = "\n".join(head) + body
        try:
            date = dt.date.fromisoformat(t['started']).isoformat()
        except ValueError:
            date = "undated"
        target = out / f"{date}-{slug(t['title'])}-{slug(sid)[-8:]}.md"
        if target.exists() and not force:
            strip = lambda s: re.sub(r"(?m)^imported: .*$", "", s)
            if strip(target.read_text(encoding="utf-8")) != strip(md):
                print(f"skip (exists and differs; --force to replace): {target}", file=sys.stderr)
                continue
        target.write_text(md, encoding="utf-8")
        written.append(target)
        print(f"wrote {target.resolve()}")
        _index(out, target.name, t)
    return written


def _index(out: Path, name: str, t: dict) -> None:
    idx = out / "INDEX.md"
    rows: dict[str, str] = {}
    if idx.exists():
        for line in idx.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\| \[.*?\]\((.*?)\) \|", line)
            if m:
                rows[m.group(1)] = line
    rows[name] = f"| [{t['title'].replace('|', '/')}]({name}) | {t['agent']} | {t['last_active']} | [open]({t['link']}) |"
    idx.write_text("\n".join(["# Imported threads", "",
                              "Exported with the resume-find-multi-account skill. Each file has a handoff summary to fill in.",
                              "", "| Thread | Provider | Last active | AgentsView |", "|---|---|---|---|",
                              *sorted(rows.values(), key=lambda r: r.split(" | ")[2], reverse=True)]) + "\n",
                   encoding="utf-8")


# ──────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Find and export old AI threads via AgentsView.")
    ap.add_argument("action", choices=["status", "find", "recent", "export", "inventory"])
    ap.add_argument("--codex-home", action="append", default=[],
                    help="additional local Codex home to inspect (repeatable; all owners included)")
    ap.add_argument("--q", action="append", default=[])
    ap.add_argument("--path", action="append", default=[])
    ap.add_argument("--agent", default="")
    ap.add_argument("--since", default="")
    ap.add_argument("--limit", type=int, default=25,
                    help="search hit limit, or recent sessions per account/provider")
    ap.add_argument("--id", action="append", default=[])
    ap.add_argument("--pick", action="append", default=[],
                    help="numbers from the last `find` output, e.g. 1,4,7 (repeatable)")
    ap.add_argument("--out", type=Path, default=Path("_imported-threads"),
                    help="export folder; default _imported-threads in the current directory")
    ap.add_argument("--start", action="store_true")
    ap.add_argument("--no-archive", action="store_true", help="local-only discovery; do not contact AgentsView")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--skip-recent", type=int, default=0,
                    help="leave out threads active in the last N minutes (default 0 includes all)")
    a = ap.parse_args(argv)
    if a.limit < 1:
        ap.error("--limit must be positive")
    if a.no_archive and a.start:
        ap.error("--no-archive cannot be combined with --start")
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    MORE.clear()

    homes = [os.environ.get("CODEX_HOME", str(Path.home() / ".codex")), *a.codex_home]
    local, coverage = codex_inventory(homes)
    if a.action == "inventory":
        print(json.dumps({"coverage": coverage, "sessions": local,
                          "scope": "Accessible local Codex stores only; no remote account enumeration"},
                         indent=2, ensure_ascii=False))
        return 0 if all(c["status"] == "read" for c in coverage) else 2

    up = False if a.no_archive else is_up()
    if not up and a.start:
        print("AgentsView not running; starting it…", file=sys.stderr)
        up = start_agentsview()
    if a.action == "status":
        print(json.dumps({"url": BASE, "running": up}) if a.json else
              f"AgentsView at {BASE}: {'running' if up else 'NOT running (use --start to launch)'}")
        return 0 if up else 2

    if a.action == "recent":
        page = api("/sessions", limit=200, agent=a.agent, date_from=a.since) if up else {}
        groups = recent_sessions(local, page.get("sessions", []), a.agent, a.since,
                                 a.path, a.limit)
        sessions = recent_display(groups)
        save_last(sessions)
        if a.json:
            print(json.dumps({"coverage": coverage, "groups": groups, "sessions": sessions,
                              "archive_available": up,
                              "archive_more": bool(page.get("next_cursor")),
                              "scope": "All local owners; at most 200 recent archive records; "
                                       "unknown archive owners are not inferred"},
                             indent=2, ensure_ascii=False))
        else:
            print("Recent sessions, newest first across accounts; account labels are fingerprints.")
            for item in coverage:
                print(f"Codex store {item['home']}: {item['status']}")
            print("Archive: " + ("latest 200 records" if up else "unavailable"))
            if page.get("next_cursor"):
                print("More archive records exist; use AgentsView pagination for broader coverage.")
            for t in sessions:
                print(fmt_thread(t["n"], t, True) + " | id=" + t["id"])
            print("\nChoose an exact session before copying; this listing changes no sessions.")
        return 0

    if a.action == "export":
        a.id = list(dict.fromkeys(a.id + resolve_picks(a.pick)))
        if not a.id:
            ap.error("export needs --pick N[,N…] (from the last find) or --id (repeatable)")
        if not up:
            sys.exit(f"AgentsView is not running at {BASE}; rerun with --start.")
        export(a.id, a.out, a.force)
        return 0

    if not a.q and not a.path:
        ap.error("find needs --q and/or --path")
    terms = (search_terms(a.q, a.agent, a.since, a.limit, a.skip_recent) if up
             else {q: [] for q in a.q})
    folders = (scan_paths(a.path, a.agent, a.since, a.skip_recent) if up else scan_paths_offline(a.path)) if a.path else {}
    if not up:
        for dirs in folders.values():
            for cwd in list(dirs):
                dirs[cwd] = [t for t in dirs[cwd]
                             if (not a.agent or t["agent"] == a.agent)
                             and (not a.since or t["last_ts"][:10] >= a.since)
                             and not is_recent(t, a.skip_recent)]
                if not dirs[cwd]:
                    del dirs[cwd]
    merge_local(terms, folders, local, a.agent, a.since, a.skip_recent)
    save_last(number_threads(terms, folders))
    if a.json:
        print(json.dumps({"agentsview": BASE if up else None, "terms": terms, "folders": folders,
                          "coverage": coverage, "local_search": "title and cwd only",
                          "archive_full_text": up},
                         indent=2, ensure_ascii=False))
    else:
        print("Coverage: AgentsView archive + accessible local Codex owners. "
              "Local search matches titles/paths only; remote accounts are not enumerated.")
        for item in coverage:
            print(f"Codex store {item['home']}: {item['status']}")
        print(overview(terms, folders, offline=not up).replace(
            "Claude CLI transcripts only (AgentsView offline)",
            "local Codex metadata + Claude CLI transcripts; AgentsView offline"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
