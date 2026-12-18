"""Fast, self-contained tests for the Kaminari knowledge layer.

Run directly:
  py -m unittest discover -s tools/knowledge -p "test_*.py"
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kaminari_knowledge as knowledge  # noqa: E402
import kaminari_probes as probes  # noqa: E402


NOTE_BODY = """VERSION 0.213.0 is the current release.

The fixture record has 1,234 test records.

Migration 0008_anime_entry_map.sql is checked in.
"""


class KnowledgeLayerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.vault_root = self.root / "vault"
        self.project = self.vault_root / "Fixture Project"
        (self.repo / "docs").mkdir(parents=True)
        (self.repo / "src-tauri" / "migrations").mkdir(parents=True)
        (self.repo / "src-tauri" / "src").mkdir(parents=True)
        self.project.mkdir(parents=True)
        (self.repo / "VERSION").write_text("0.213.0\n", encoding="utf-8")
        (self.repo / "CHANGELOG.md").write_text(
            "# Changelog\n\n## 0.213.0 - 2026-12-10\n\n- Fixture release.\n",
            encoding="utf-8",
        )
        (self.repo / "docs" / "TEST.md").write_text(
            "# Test doc\n\nA repo claim: 1,234 test records.\n\n"
            "VERSION 0.213.0 and migration 0008_anime_entry_map.sql.\n",
            encoding="utf-8",
        )
        (self.repo / "src-tauri" / "migrations" / "0008_anime_entry_map.sql").write_text(
            "-- fixture migration\n", encoding="utf-8"
        )
        (self.repo / "src-tauri" / "src" / "lib.rs").write_text(
            "#[tauri::command]\npub async fn media_server_open() {}\n",
            encoding="utf-8",
        )
        self.write_note(NOTE_BODY)
        self.write_index()
        self.db_path = self.root / "knowledge.db"
        self.conn = knowledge.connect(self.db_path)
        self.summary = knowledge.ingest(
            self.conn,
            self.repo,
            self.vault_root,
            "Fixture Project",
            include_vault=True,
            include_repo=True,
            include_slices=False,
        )

    def tearDown(self) -> None:
        self.conn.close()
        self.temp.cleanup()

    def write_note(self, body: str) -> None:
        text = (
            "---\n"
            "id: fixture-note\n"
            "title: Fixture note\n"
            "tags: [verification, release]\n"
            "summary: \"Fixture note with typed claims.\"\n"
            "source: \"fixture\"\n"
            "evidence: \"fixture\"\n"
            "updated: 2026-12-13\n"
            "---\n\n"
            + body
            + "\nBack to [[00 Index]].\n\nCluster: [[Cluster Verification and gates]].\n"
        )
        (self.project / "Fixture note.md").write_text(text, encoding="utf-8")

    def write_index(self) -> None:
        entries = [
            {
                "id": "index",
                "title": "00 Index",
                "path": "Fixture Project/00 Index.md",
                "tags": ["index"],
                "summary": "hub",
                "source": "fixture",
                "updated": "2026-12-13",
            },
            {
                "id": "fixture-note",
                "title": "Fixture note",
                "path": "Fixture Project/Fixture note.md",
                "tags": ["verification"],
                "summary": "fixture",
                "source": "fixture",
                "updated": "2026-12-13",
            },
        ]
        (self.project / "index.json").write_text(
            json.dumps(entries, indent=2) + "\n", encoding="utf-8"
        )
        (self.project / "00 Index.md").write_text(
            "---\nid: index\ntitle: 00 Index\ntags: [index]\n"
            "source: \"fixture\"\nupdated: 2026-12-13\n---\n\n"
            "| Note | Path | Summary |\n| --- | --- | --- |\n"
            "| [[Fixture note]] | `Fixture Project/Fixture note.md` | fixture |\n",
            encoding="utf-8",
        )

    def claim_keys(self) -> set[str]:
        return {
            row[0]
            for row in self.conn.execute(
                "SELECT claim_key FROM claims WHERE status = 'active'"
            ).fetchall()
        }

    def test_ingest_is_hashed_and_idempotent(self) -> None:
        self.assertEqual(self.summary["added"], 6)
        self.assertEqual(self.summary["unchanged"], 0)
        first_count = self.conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
        again = knowledge.ingest(
            self.conn,
            self.repo,
            self.vault_root,
            "Fixture Project",
            include_vault=True,
            include_repo=True,
            include_slices=False,
        )
        self.assertEqual(again["unchanged"], 6)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], first_count)
        self.assertIn("version", self.claim_keys())
        self.assertIn("migration.file", self.claim_keys())
        self.assertIn("numeric.test", self.claim_keys())

    def test_evidence_content_is_immutable(self) -> None:
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("UPDATE evidence SET content = 'tampered' WHERE id = 1")
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("DELETE FROM evidence WHERE id = 1")

    def test_changed_note_supersedes_without_overwrite(self) -> None:
        before = self.conn.execute(
            "SELECT id, status FROM evidence WHERE source_rel LIKE 'Fixture Project/Fixture note.md'"
        ).fetchone()
        self.write_note(NOTE_BODY.replace("0.213.0", "0.213.1"))
        summary = knowledge.ingest(
            self.conn,
            self.repo,
            self.vault_root,
            "Fixture Project",
            include_vault=True,
            include_repo=False,
            include_slices=False,
        )
        self.assertEqual(summary["superseded"], 1)
        old = self.conn.execute(
            "SELECT status, superseded_by FROM evidence WHERE id = ?", (before["id"],)
        ).fetchone()
        self.assertEqual(old["status"], "superseded")
        self.assertIsNotNone(old["superseded_by"])
        new = self.conn.execute(
            "SELECT content FROM evidence WHERE id = ?", (old["superseded_by"],)
        ).fetchone()
        self.assertIn("0.213.1", new["content"])
        old_claim = self.conn.execute(
            "SELECT status, superseded_by FROM claims WHERE evidence_id = ? "
            "AND claim_key = 'version'",
            (before["id"],),
        ).fetchone()
        self.assertEqual(old_claim["status"], "superseded")
        self.assertIsNotNone(old_claim["superseded_by"])

    def test_graph_and_query(self):
        mechanic = self.conn.execute(
            "SELECT * FROM entities WHERE type = 'mechanic' AND key = 'mechanic:release'"
        ).fetchone()
        self.assertIsNotNone(mechanic)
        relation = self.conn.execute(
            "SELECT COUNT(*) FROM relations WHERE src_id = ? AND rel = 'named_by'",
            (mechanic["id"],),
        ).fetchone()[0]
        self.assertGreater(relation, 0)
        report = knowledge.run_query(self.conn, "VERSION current release", limit=5)
        keys = {claim["claim_key"] for claim in report["claims"]}
        self.assertIn("version", keys)

    def test_validation_record_and_contradiction_edge(self) -> None:
        claim = self.conn.execute(
            "SELECT * FROM claims WHERE claim_key = 'version' LIMIT 1"
        ).fetchone()
        added = knowledge.record_validation(
            self.conn,
            claim=claim,
            probe="version",
            status="mismatch",
            expected="0.213.0",
            observed="0.166.0",
            delta="",
            source_kind="test",
            detail="fixture mismatch",
            run_id="fixture-run",
        )
        self.assertTrue(added)
        knowledge.rebuild_graph(self.conn, self.repo)
        session = self.conn.execute(
            "SELECT * FROM entities WHERE key = 'session:validation:fixture-run'"
        ).fetchone()
        self.assertIsNotNone(session)
        edge = self.conn.execute(
            "SELECT COUNT(*) FROM relations WHERE src_id = ? AND rel = 'contradicts'",
            (session["id"],),
        ).fetchone()[0]
        self.assertEqual(edge, 1)

    def test_measured_values_are_composed_without_files(self) -> None:
        results = {
            "version": probes.ProbeResult("v", "ok", {"version": "0.213.0"}),
            "changelog": probes.ProbeResult("c", "ok", {"version": "0.213.0"}),
            "migrations": probes.ProbeResult(
                "m", "ok", {"files": ["0008_anime_entry_map.sql"], "count": 1}
            ),
            "docs": probes.ProbeResult("d", "ok", {"files": ["TEST.md"], "count": 1}),
            "commands": probes.ProbeResult(
                "cmd", "ok", {"commands": ["media_server_open"], "count": 1}
            ),
            "vault": probes.ProbeResult(
                "vault", "ok", {"index_entries": 2, "note_files": 2, "hub_rows": 1}
            ),
            "knowledge_tests": probes.ProbeResult("t", "ok", {"tests": ["a", "b"], "count": 8}),
        }
        values = probes.measured_values(results)
        self.assertEqual(values["version"], "0.213.0")
        self.assertEqual(values["changelog.version"], "0.213.0")
        self.assertEqual(values["migrations.count"], 1)
        self.assertEqual(values["migration.file"], ["0008_anime_entry_map.sql"])
        self.assertEqual(values["commands.count"], 1)
        self.assertEqual(values["vault.index_entries"], 2)
        self.assertEqual(values["knowledge.tests"], 8)

    def test_slice_helper_is_idempotent_and_guarded(self) -> None:
        slices = self.root / "slices"
        with mock.patch.object(knowledge, "SLICE_DIR", slices):
            args = argparse.Namespace(
                slice_id="fixture-slice",
                title="Fixture slice",
                summary="One slice.",
                source="fixture",
                evidence="fixture validator output",
                tags="verification",
                cluster="Cluster Verification and gates",
                body_file=None,
                vault_root=self.vault_root,
                project_folder="Fixture Project",
                claim=["version|Kaminari version|equals|0.213.0|version|proven"],
                force=False,
                dry_run=False,
            )
            first = knowledge.write_slice(args)
            self.assertEqual(first["action"], "wrote")
            args.slice_id = "dry-run-slice"
            args.dry_run = True
            dry = knowledge.write_slice(args)
            self.assertEqual(dry["action"], "dry-run")
            self.assertFalse((slices / "dry-run-slice.json").exists())
            args.slice_id = "fixture-slice"
            args.dry_run = False
            second = knowledge.write_slice(args)
            self.assertEqual(second["action"], "unchanged")
            args.summary = "Changed summary."
            with self.assertRaises(SystemExit):
                knowledge.write_slice(args)
            args.force = True
            third = knowledge.write_slice(args)
            self.assertEqual(third["action"], "overwrote")
            args.claim = []
            with self.assertRaises(SystemExit):
                knowledge.write_slice(args)

    def test_embedding_gap_is_explicit(self) -> None:
        report = knowledge.embedding_status()
        self.assertIn("available", report)
        self.assertIn("checks", report)
        self.assertTrue(report["gap"])
        for item in report["checks"]:
            self.assertIn("check", item)
            self.assertIn("present", item)


if __name__ == "__main__":
    unittest.main()
