"""Real CLI cost with history, reverse consumers and dirty metadata."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tests import slice_fixtures, support
from tests.slice_fixtures import TARGET


class RepositoryPerformance(unittest.TestCase):
    # @trace docs/ru/slice.md#repos,docs/ru/map.md#repos
    def test_thousand_places_three_repositories_with_history_and_untracked_files(self):
        size = slice_fixtures.profile_size()
        folders, untracked = (100, 3000) if support.timing_enabled() else (2, 4)
        workspace = tempfile.TemporaryDirectory(prefix="lipi-repos-profile-")
        self.addCleanup(workspace.cleanup)
        base = Path(workspace.name)
        roots = [base / name for name in ("project", "core", "client")]
        slice_fixtures.build_profile(roots[0], size)
        for neighbor in roots[1:]:
            shutil.copytree(roots[0], neighbor)
        for part, root in enumerate(roots):
            for path in (root / "src").glob("module_*.py"):
                number = int(path.stem.split("_")[1])
                if number % 3 != part:
                    path.unlink()
                elif part:
                    text = path.read_text().replace(
                        support.TAG + " " + TARGET,
                        support.TAG + " engine::" + TARGET)
                    support.w(path, text)
            repos = ({"core": {"path": "../core", "read": ["code", "tests"]},
                      "client": {"path": "../client", "read": ["code", "tests"]}}
                     if part == 0 else
                     {"engine": {"path": "../project", "read": ["docs"]},
                      "unused": {"path": "../not-connected", "read": ["code"]}})
            support.set_config(root, repos=repos, skip_dirs=["scratch"],
                               layers={"src/*": ("api", "domain", "ui")[part]})
            if part:
                # Tracked directories force status to inspect their untracked entries;
                # code traversal excludes them, so this exercises metadata cost itself.
                for folder in range(folders):
                    support.w(root / ("scratch/%03d/keep.txt" % folder), "tracked\n")
            code, out = support.commit(root, "partition synthetic repository",
                                       date="2026-11-13T12:00:00+00:00")
            self.assertEqual(code, 0, out)
            code, out = support.git(root, "rev-list", "--count", "HEAD")
            self.assertEqual((code, int(out)), (0, size.commits + 1))
            if part:
                for number in range(untracked):
                    support.w(root / ("scratch/%03d/untracked_%04d.txt" % (number % folders, number)),
                              "untracked\n")
        with support.time_budget(self, "slice: three repositories with untracked files"):
            slice_code, slice_output = support.cli(roots[0], "slice", TARGET, "--format", "json")
        with support.time_budget(self, "map: three repositories with untracked files"):
            map_code, map_output = support.cli(roots[0], "map", "--format", "json")

        local, core, client = (len(range(i, size.places, 3)) for i in range(3))
        with self.subTest(command="slice"):
            self.assertEqual(slice_code, 0, slice_output)
            result = json.loads(slice_output)
            self.assertEqual(result["summary"]["code"], size.places)
            self.assertEqual(result["summary"]["repos"], 3)
            metadata = result["checks"]["repos"]
            self.assertEqual([item["repo"] for item in metadata], [None, "core", "client"])
            self.assertEqual([item["read"] for item in metadata[1:]], [["code", "tests"], ["code", "tests"]])
            self.assertEqual([item["dirty"] for item in metadata], [False, True, True])
            self.assertTrue(all(item["state"] == "ok" and item["head"] for item in metadata))
            self.assertFalse(result["reproducible"])
            self.assertEqual(result["checks"]["staleness"]["total"], local)
        with self.subTest(command="map"):
            self.assertEqual(map_code, 0, map_output)
            mapped = json.loads(map_output)
            row = next(item for item in mapped["rows"] if item["target"] == TARGET)
            self.assertEqual(row["code"], {"api": local, "core::domain": core, "client::ui": client})
            self.assertEqual([item["dirty"] for item in mapped["checks"]["repos"]],
                             [False, True, True])
