"""Check migration discovery and recovery binding without a PostgreSQL daemon."""

from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


spec = importlib.util.spec_from_file_location(
    "rehearse_postgres", Path(__file__).with_name("rehearse-postgres.py")
)
rehearsal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rehearsal)

REVISION = "1" * 40


def tree_entry(name, mode="100644"):
    return f"{mode} blob {'2' * 40}\t{rehearsal.MIGRATION_ROOT}/{name}\0".encode()


class MigrationPlanTest(unittest.TestCase):
    def test_plan_uses_git_bytes_and_includes_later_migrations(self):
        expected = {
            "001_workspace.sql": b"SELECT 1;\n",
            "004_usage.sql": b"SELECT 4;\n",
            "005_storage_policy.sql": b"SELECT 5;\n",
        }
        tree = b"".join([
            tree_entry("005_storage_policy.sql"),
            tree_entry("004_usage.sql"),
            tree_entry("README.md"),
            tree_entry("001_workspace.sql"),
        ])
        with patch.object(rehearsal, "run", side_effect=[REVISION.encode(), tree, *expected.values()]) as git:
            migrations, plan = rehearsal.migration_plan(REVISION)

        self.assertEqual(migrations, expected)
        self.assertEqual(plan, {
            "revision": REVISION,
            "migration_order": list(expected),
            "migrations": {name: sha256(sql).hexdigest() for name, sql in expected.items()},
        })
        self.assertEqual(
            [call.args[-1] for call in git.call_args_list[2:]],
            [f"{REVISION}:{rehearsal.MIGRATION_ROOT}/{name}" for name in expected],
        )

    def test_plan_rejects_ambiguous_or_incomplete_input(self):
        cases = {
            "empty": (b"", "No SQL migrations"),
            "duplicate version": (
                tree_entry("001_workspace.sql") + tree_entry("001_grants.sql"), "unique and increase"
            ),
            "inconsistent padding": (
                tree_entry("099_workspace.sql") + tree_entry("1000_grants.sql") + tree_entry("999_usage.sql"),
                "unique and increase",
            ),
            "nested migration": (tree_entry("nested/005_storage.sql"), "regular, versioned SQL migration"),
            "symbolic link": (tree_entry("005_storage.sql", "120000"), "regular, versioned SQL migration"),
        }
        for label, (tree, error) in cases.items():
            with self.subTest(label=label):
                with patch.object(rehearsal, "run", side_effect=[REVISION.encode(), tree]):
                    with self.assertRaisesRegex(RuntimeError, error):
                        rehearsal.migration_plan(REVISION)


class RecoveryPlanTest(unittest.TestCase):
    baseline = {
        "001_workspace.sql": b"SELECT 1;\n",
        "002_grants.sql": b"SELECT 2;\n",
        "003_uploads.sql": b"SELECT 3;\n",
        "004_usage_search_cleanup.sql": b"SELECT 4;\n",
    }
    candidate = {**baseline, "005_recovery_fixture.sql": b"SELECT 5;\n"}

    def assert_rehearses(self, revision, migrations, reviewed):
        tree = b"".join(tree_entry(name) for name in reversed(migrations))
        expected = {"fixture_counts": [2, 2, 1], "fixture_fingerprint": "synthetic"}
        schema_only = {"fixture_counts": [0, 0, 0], "fixture_fingerprint": None}
        source, target = Mock(), Mock()
        source.sql.return_value = json.dumps(expected).encode()
        target.sql.side_effect = [json.dumps(state).encode() for state in (schema_only, expected)]
        source.schema_hash.return_value = target.schema_hash.return_value = "schema fingerprint"

        def dump(database, format_flag, file_flag, name, *options):
            Path(name).write_bytes(b"schema" if options else b"schema and synthetic rows")

        source.dump.side_effect = dump
        target.restore.side_effect = lambda archive, database, plan: (0.01, rehearsal.verify_backup(archive, plan))
        run_results = [revision.encode(), tree, *migrations.values(), b"PostgreSQL (test double)"]
        with patch.object(rehearsal, "run", side_effect=run_results):
            with patch.object(rehearsal, "LocalCluster", side_effect=[source, target]):
                report = rehearsal.rehearse({"postgres": "postgres"}, reviewed)

        self.assertEqual([call.args[1] for call in source.sql.call_args_list], [
            rehearsal.BOOTSTRAP_AUTH, *migrations.values(), rehearsal.FIXTURES, rehearsal.INSPECT,
        ])
        self.assertEqual(report["revision"], revision)
        self.assertEqual(report["migration_order"], list(migrations))
        self.assertEqual(report["migrations"], {name: sha256(sql).hexdigest() for name, sql in migrations.items()})
        self.assertEqual(target.restore.call_count, 2)
        for mode, state in (("schema", schema_only), ("synthetic", expected)):
            with self.subTest(mode=mode):
                self.assertEqual(report["restores"][mode]["fixture_counts"], state["fixture_counts"])
                self.assertEqual(report["restores"][mode]["fixture_fingerprint"], state["fixture_fingerprint"])

    def test_default_rehearsal_discovers_the_original_four_migrations(self):
        self.assert_rehearses(rehearsal.REVISION, self.baseline, reviewed=None)

    def test_candidate_rehearsal_applies_the_fifth_migration_in_order(self):
        self.assert_rehearses(REVISION, self.candidate, self.candidate_plan())

    def candidate_plan(self):
        return {
            "revision": REVISION,
            "migration_order": list(self.candidate),
            "migrations": {name: sha256(sql).hexdigest() for name, sql in self.candidate.items()},
        }

    def assert_rejects(self, reviewed, message):
        with patch.object(rehearsal, "migration_plan", return_value=(self.candidate, self.candidate_plan())):
            with patch.object(rehearsal, "LocalCluster") as cluster:
                with self.assertRaisesRegex(RuntimeError, message):
                    rehearsal.rehearse({}, reviewed)
                cluster.assert_not_called()

    def test_rejects_changed_migration_digest(self):
        reviewed = self.candidate_plan()
        reviewed["migrations"]["005_recovery_fixture.sql"] = sha256(b"changed SQL").hexdigest()
        self.assert_rejects(reviewed, "SHA-256 mismatch: 005_recovery_fixture.sql")

    def test_rejects_incorrect_migration_order(self):
        reviewed = self.candidate_plan()
        reviewed["migration_order"].reverse()
        self.assert_rejects(reviewed, "manifest order differs")

    def test_rejects_missing_or_unexpected_migrations(self):
        approved = self.candidate_plan()
        missing, unexpected = deepcopy(approved), deepcopy(approved)
        del missing["migrations"]["005_recovery_fixture.sql"]
        missing["migration_order"].remove("005_recovery_fixture.sql")
        unexpected["migrations"]["006_unexpected.sql"] = sha256(b"SELECT 6;\n").hexdigest()
        unexpected["migration_order"].append("006_unexpected.sql")
        for manifest in (missing, unexpected):
            with self.subTest(order=manifest["migration_order"]):
                self.assert_rejects(manifest, "missing or unexpected migrations")

    def test_restore_rejects_a_different_manifest_before_touching_the_target(self):
        with TemporaryDirectory() as directory:
            archive = Path(directory) / "synthetic.dump"
            archive.write_bytes(b"synthetic archive")
            plan = self.candidate_plan()
            rehearsal.record_backup(archive, plan)
            self.assertEqual(rehearsal.verify_backup(archive, plan), sha256(archive.read_bytes()).hexdigest())
            different_order = dict(plan, migration_order=list(reversed(plan["migration_order"])))
            different_digest = deepcopy(plan)
            different_digest["migrations"]["005_recovery_fixture.sql"] = sha256(b"changed SQL").hexdigest()
            cluster = rehearsal.LocalCluster({}, Path(directory) / "target")
            with patch.object(cluster, "create_db") as create_db:
                for other_plan in (dict(plan, revision="2" * 40), different_order, different_digest):
                    with self.subTest(manifest=other_plan):
                        with self.assertRaisesRegex(RuntimeError, "Recovery migration manifest differs"):
                            cluster.restore(archive, "sc_synthetic_restored", other_plan)
                create_db.assert_not_called()

    def test_restore_rejects_changed_archive_bytes(self):
        with TemporaryDirectory() as directory:
            archive = Path(directory) / "synthetic.dump"
            archive.write_bytes(b"synthetic archive")
            plan = self.candidate_plan()
            rehearsal.record_backup(archive, plan)
            archive.write_bytes(b"different archive")
            with self.assertRaisesRegex(RuntimeError, "Recovery archive SHA-256 mismatch"):
                rehearsal.verify_backup(archive, plan)

    def test_rejects_duplicate_json_keys(self):
        with TemporaryDirectory() as directory:
            manifest = Path(directory) / "reviewed.json"
            manifest.write_text('{"migrations":{"005_fixture.sql":"a","005_fixture.sql":"b"}}', encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "duplicate key '005_fixture.sql'"):
                rehearsal.read_manifest(manifest)


if __name__ == "__main__":
    unittest.main()
