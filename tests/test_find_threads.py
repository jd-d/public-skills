"""Synthetic coverage tests; no real auth, stores or session writes."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import unittest
from unittest.mock import patch

bundled = Path(__file__).resolve().parents[1] / "skills/resume-find-multi-account/scripts"
if bundled.is_dir():
    sys.path.insert(0, str(bundled))
import find_threads as ft


class DiscoveryTests(unittest.TestCase):
    def test_path_aliases_and_directory_boundary(self):
        self.assertTrue(ft.under(r"\\?\C:\work\demo\sub", "/mnt/c/work/demo"))
        self.assertFalse(ft.under("C:/work/demolition", "C:/work/demo"))
        self.assertFalse(ft.under("/home/demo/Project", "/home/demo/project"))

    def test_pick_cache_omits_titles(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "last.json"
            with patch.object(ft, "LAST_FIND", target):
                ft.save_last([{"n": 1, "id": "synthetic-thread", "title": "PRIVATE-TITLE"}])
                self.assertEqual(json.loads(target.read_text()), [{"n": 1, "id": "synthetic-thread"}])

    def test_redirects_are_not_followed(self):
        paths = []
        class Redirect(BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/sink")
                self.end_headers()
            def log_message(self, *args):
                pass
        with HTTPServer(("127.0.0.1", 0), Redirect) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with patch.object(ft, "BASE", f"http://127.0.0.1:{server.server_port}"):
                    with self.assertRaisesRegex(RuntimeError, "HTTP 302"):
                        ft.api("/stats")
                self.assertEqual(paths, ["/api/v1/stats"])
            finally:
                server.shutdown()
                worker.join()

    def test_untrusted_export_date_cannot_escape_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "exports"
            meta = {"name": "Synthetic", "started_at": "../../evil", "agent": "codex"}
            with patch.object(ft, "api", side_effect=[meta, "Synthetic transcript"]):
                written = ft.export(["codex:synthetic"], out, False)
            self.assertEqual(written[0].parent, out)
            self.assertTrue(written[0].name.startswith("undated-"))

    def test_inventory_all_owners_and_missing_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            with closing(sqlite3.connect(Path(tmp) / "state_5.sqlite")) as con:
                con.execute("create table threads (id, name, cwd, updated_at, rollout_path, creator_account_id)")
                con.executemany("insert into threads values (?,?,?,?,?,?)", [
                    ("one", "Display title", "C:/work/demo", 200, "missing.jsonl", "owner-one"),
                    ("two", "Other title", "C:/work/demo", 300, "missing.jsonl", "owner-two")])
                con.commit()
            rows, coverage = ft.codex_inventory([tmp])
            self.assertEqual(len(rows), 2)
            self.assertNotEqual(rows[0]["account"], rows[1]["account"])
            self.assertNotIn("owner-one", json.dumps(rows))
            self.assertFalse(rows[0]["rollout_exists"])
            self.assertEqual(coverage[0]["status"], "read")

    def test_unknown_schema_is_reported_without_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "state_5.sqlite"
            with closing(sqlite3.connect(db)) as con:
                con.execute("create table threads (id)")
            before = db.read_bytes()
            rows, coverage = ft.codex_inventory([tmp])
            self.assertFalse(rows)
            self.assertIn("unsupported", coverage[0]["status"])
            self.assertEqual(before, db.read_bytes())

    def test_missing_store_not_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows, coverage = ft.codex_inventory([tmp])
            self.assertEqual(coverage[0]["status"], "unavailable")
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_merge_enriches_owner_and_sorts_within_day(self):
        old = ft.thread({"id": "codex:one", "ended_at": "2026-11-16T09:00:00Z"})
        new = ft.thread({"id": "codex:two", "ended_at": "2026-11-16T10:00:00Z",
                         "cwd": "C:/work/demo", "name": "Demo"})
        local = {**old, "account": "opaque-owner", "cwd": "C:/work/demo"}
        folders = {"C:/work/demo": {"C:/work/demo": [old]}}
        ft.merge_local({}, folders, [local, new], "", "", 0)
        hits = folders["C:/work/demo"]["C:/work/demo"]
        self.assertEqual([t["id"] for t in hits], ["codex:two", "codex:one"])
        self.assertEqual(hits[1]["account"], "opaque-owner")

    def test_pagination_continues_empty_page_and_detects_cycle(self):
        with patch.object(ft, "api", side_effect=[
            {"sessions": [], "next_cursor": "a"}, {"sessions": [{"id": "x"}]}]):
            self.assertEqual(list(ft.all_sessions("", "")), [{"id": "x"}])
        with patch.object(ft, "api", return_value={"sessions": [], "next_cursor": "a"}):
            with self.assertRaises(RuntimeError):
                list(ft.all_sessions("", ""))

    def test_long_exact_title_preserved(self):
        title = "A" * 150
        self.assertEqual(ft.thread({"id": "x", "name": title})["title"], title)

    def test_recent_keeps_each_account_and_enriches_archive_duplicate(self):
        records = [ft.thread({"id": "codex:" + sid, "name": sid,
                              "account": owner, "agent": "codex", "cwd": "C:/demo",
                              "ended_at": stamp}) for sid, owner, stamp in [
            ("a", "owner-a", "2026-11-16T10:00:00Z"),
            ("b", "owner-a", "2026-11-16T11:00:00Z"),
            ("c", "owner-b", "2026-11-15T10:00:00Z")]]
        groups = ft.recent_sessions(records, [{"id": "codex:b", "agent": "codex"}],
                                    "codex", "", [], 1)
        self.assertEqual(len(groups), 2)
        self.assertEqual([g["sessions"][0]["id"] for g in groups], ["codex:b", "codex:c"])
        self.assertEqual(groups[0]["total_candidates"], 2)
        self.assertEqual([g["sessions"][0]["n"] for g in groups], [1, 2])

    def test_recent_respects_provider_date_and_directory(self):
        archived = [{"id": "claude:a", "agent": "claude", "cwd": "C:/demo",
                     "ended_at": "2026-11-16T10:00:00Z"}]
        self.assertFalse(ft.recent_sessions([], archived, "codex", "", [], 5))
        self.assertFalse(ft.recent_sessions([], archived, "", "2026-11-17", [], 5))
        self.assertFalse(ft.recent_sessions([], archived, "", "", ["C:/other"], 5))

    def test_recent_display_interleaves_accounts_and_handles_timezone_offsets(self):
        rows = [ft.thread({"id": sid, "agent": "codex", "account": account,
                           "ended_at": stamp}) for sid, account, stamp in [
            ("old", "a", "2026-11-16T09:00:00Z"),
            ("middle", "a", "2026-11-16T11:00:00+01:00"),
            ("new", "b", "2026-11-16T10:30:00Z"),
            ("unknown-time", "b", "")]]
        groups = ft.recent_sessions(rows, [], "", "", [], 10)
        shown = ft.recent_display(groups)
        self.assertEqual([t["id"] for t in shown], ["new", "middle", "old", "unknown-time"])
        self.assertEqual([t["n"] for t in shown], [1, 2, 3, 4])


if __name__ == "__main__":
    unittest.main()
