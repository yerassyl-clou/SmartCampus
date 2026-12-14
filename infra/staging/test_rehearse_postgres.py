"""Check migration discovery without a hosted project or a PostgreSQL daemon."""

from hashlib import sha256
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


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


if __name__ == "__main__":
    unittest.main()
