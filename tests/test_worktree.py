"""Shared numbering through the CLI in real, local Git worktrees."""

import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from tests import support
from lipi import worktree


class WorktreeCliTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="lipi-worktree-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.env = support.language_env(self.base / "profile", "en")
        self.root = self.base / "project"
        support.w(self.root / "lipi.json", '{"workflow": "workflow"}\n')
        support.w(self.root / "workflow/README.md", "# Workflow\n")
        self.git(self.root, "init", "-q")
        self.commit(self.root)
        self.worktrees = []
        self.addCleanup(self.remove_worktrees)
        self.peer = self.add_worktree("second copy", "-b", "worker")

    def git(self, root, *args):
        code, output = support.git(root, *args, env=self.env)
        self.assertEqual(code, 0, output)

    def commit(self, root):
        self.git(root, "add", "-A")
        self.git(root, "-c", "user.name=Lipi", "-c", "user.email=lipi@example.com",
                 "commit", "-qm", "Fixture")

    def add_worktree(self, name, *options, ref="HEAD"):
        path = self.base / name
        self.git(self.root, "worktree", "add", "-q", *options, str(path), ref)
        self.worktrees.append(path)
        return path

    def remove_worktrees(self):
        for path in self.worktrees:
            if path.is_dir():
                self.git(self.root, "worktree", "remove", "--force", str(path))

    def cli(self, root, *args, status=0, script=support.CLI):
        result = subprocess.run(support.PY + [str(script), *args], cwd=root,
                                env=self.env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, encoding="utf-8",
                                errors="replace", timeout=30)
        self.assertEqual(result.returncode, status, result.stdout)
        return result.stdout

    def connect(self):
        self.cli(self.root, "worktree", "connect", "../" + self.peer.name)

    def new_issue(self, root, title, number):
        output = self.cli(root, "new", "iss", title, "bug", "--format", "json")
        issue = self.created_issue(root, title, output)
        self.assertEqual(issue["id"], "ISS-%03d" % number)
        return issue

    def created_issue(self, root, title, output):
        issue = json.loads(output)
        self.assertEqual(set(issue), {"id", "path", "index_updated", "similar"})
        self.assertIs(issue["index_updated"], True)
        self.assertIsInstance(issue["similar"], list)
        self.assertRegex(issue["id"], r"^ISS-[0-9]{3}$")
        self.assertRegex(issue["path"], r"^workflow/issue/[0-9]{4}/iss-[0-9]{3}-.+\.md$")
        path = root / issue["path"]
        self.assertTrue(path.name.startswith(issue["id"].lower() + "-"), issue)
        self.assertTrue(path.read_text(encoding="utf-8").startswith(f"# {title}\n"), path)
        return issue

    def assert_issues(self, root, issues):
        paths = {path.relative_to(root).as_posix()
                 for path in (root / "workflow/issue").rglob("*.md")}
        self.assertEqual(paths, {issue["path"] for issue in issues})
        index = (root / "workflow/index/issues.md").read_text(encoding="utf-8")
        links = re.findall(r"^- \[(ISS-[0-9]+)\]\(\.\./([^)]+)\)", index, re.MULTILINE)
        self.assertCountEqual(links, [(issue["id"], issue["path"].removeprefix("workflow/"))
                                      for issue in issues])

    def work_findings(self, root):
        code, output = support.run(support.PY + [str(support.CLI), "check", "--format", "json"],
                                   cwd=root, env=self.env)
        self.assertIn(code, (0, 1), output)
        report = json.loads(output)
        return {item["code"] for item in report["errors"] + report["warnings"]}

    def concurrent(self, *calls, script=support.CLI):
        start = threading.Barrier(len(calls))

        def invoke(call):
            start.wait(timeout=5)
            return self.cli(*call, script=script)

        with ThreadPoolExecutor(max_workers=len(calls)) as pool:
            return list(pool.map(invoke, calls))

    # @trace docs/ru/commands.md#worktree
    def test_connect_list_and_unconnected_copy(self):
        outsider = self.add_worktree("third copy", "--detach")
        self.connect()
        self.cli(self.peer, "worktree", "connect", "../project")
        for root in (self.root, self.peer, outsider):
            with self.subTest(root=root.name):
                listing = self.cli(root, "worktree", "list")
                participation = "not connected" if root == outsider else "connected"
                self.assertIn(f"Current worktree: {participation}", listing)
                self.assertEqual(listing.count(f"{self.root} — available"), 1, listing)
                self.assertEqual(listing.count(f"{self.peer} — available"), 1, listing)
        first = self.new_issue(self.root, "First report", 1)
        output = self.cli(outsider, "new", "iss", "Third checkout", "bug", status=2)
        self.assertIn("lipi worktree connect", output)
        self.assertFalse((outsider / "workflow/issue").exists())
        second = self.new_issue(self.peer, "Second report", 2)
        self.assert_issues(self.root, [first])
        self.assert_issues(self.peer, [second])
        # Shared numbers do not make the peer's work items local trace targets.
        for root in (self.root, self.peer):
            support.w(root / "src/example.py", f"# {support.TAG} {second['id']}\nvalue = 1\n")
        self.assertIn("T1", self.work_findings(self.root))
        self.assertNotIn("T1", self.work_findings(self.peer))

        self.cli(self.root, "worktree", "disconnect", str(self.peer))
        listing = self.cli(self.root, "worktree", "list")
        self.assertIn("Current worktree: connected", listing)
        self.assertNotIn(str(self.peer), listing)
        self.cli(self.peer, "new", "iss", "Disconnected worker", "bug", status=2)
        self.assert_issues(self.peer, [second])
        self.new_issue(self.root, "Single participant", 3)

    def test_russian_messages_and_stable_json(self):
        self.env = support.language_env(self.base / "profile-ru", "ru")
        self.assertIn("Подключены", self.cli(self.root, "worktree", "connect", str(self.peer)))
        listing = self.cli(self.peer, "worktree", "list")
        self.assertIn("Текущая копия подключена", listing)
        self.assertIn(f"{self.root} — доступна", listing)
        self.new_issue(self.peer, "Новая задача", 1)

    # @trace docs/ru/worktree.md#recover
    def test_moved_and_removed_copy(self):
        self.connect()
        self.new_issue(self.peer, "Before move", 1)
        moved = self.base / "moved copy"
        self.git(self.root, "worktree", "move", str(self.peer), str(moved))
        self.worktrees.append(moved)
        self.assert_unavailable(self.peer)
        self.cli(self.root, "worktree", "disconnect", str(self.peer))
        self.new_issue(self.root, "After dropping the old path", 2)
        self.cli(self.root, "worktree", "connect", "../" + moved.name)
        self.new_issue(moved, "After reconnecting", 3)

        self.git(self.root, "worktree", "remove", "--force", str(moved))
        self.assert_unavailable(moved)
        self.add_worktree(moved.name, ref="worker")
        listing = self.cli(moved, "worktree", "list")
        self.assertIn("Current worktree: connected", listing)
        self.new_issue(moved, "Recreated at the saved path", 4)

    def assert_unavailable(self, root):
        before = set((self.root / "workflow/issue").rglob("*.md"))
        listing = self.cli(self.root, "worktree", "list")
        self.assertRegex(listing, re.escape(f"{root} — unavailable: ") + r"\S")
        output = self.cli(self.root, "new", "iss", "Missing participant", "bug", status=2)
        self.assertIn(str(root), output)
        self.assertIn("lipi worktree disconnect", output)
        self.assertEqual(set((self.root / "workflow/issue").rglob("*.md")), before)

    def test_switching_branches_and_last_disconnect_preserve_the_maximum(self):
        self.connect()
        first = self.new_issue(self.peer, "In the worker branch", 1)
        self.commit(self.peer)
        self.git(self.peer, "checkout", "--detach", "HEAD^")
        self.assertFalse((self.peer / first["path"]).exists())
        self.new_issue(self.peer, "After switching", 2)

        self.cli(self.root, "worktree", "disconnect", str(self.peer))
        self.cli(self.root, "worktree", "disconnect", str(self.root))
        listing = self.cli(self.root, "worktree", "list")
        self.assertIn("Current worktree: not connected", listing)
        self.new_issue(self.peer, "Independent worker", 3)
        self.new_issue(self.root, "Independent main", 3)

    # @trace docs/ru/worktree.md#allocation,ADR-025
    def test_concurrent_new_in_one_or_two_copies(self):
        self.connect()
        issues = {self.root: [], self.peer: []}
        next_number = 1
        for other in (self.peer, self.root):
            for same_title in (False, True):
                with self.subTest(same_copy=other == self.root, same_title=same_title):
                    first_title = f"Common report {next_number}"
                    second_title = first_title if same_title else f"Separate report {next_number}"
                    jobs = (self.root, first_title), (other, second_title)
                    commands = [(root, "new", "iss", title, "bug", "--format", "json")
                                for root, title in jobs]
                    outputs = self.concurrent(*commands)
                    created = [self.created_issue(root, title, output)
                               for (root, title), output in zip(jobs, outputs)]
                    self.assertCountEqual([issue["id"] for issue in created],
                                          ["ISS-%03d" % n for n in (next_number, next_number + 1)])
                    next_number += 2
                    for (root, _), issue in zip(jobs, created):
                        issues[root].append(issue)
                    for root, local_issues in issues.items():
                        self.assert_issues(root, local_issues)

        for issue in issues[self.peer]:
            shutil.copyfile(self.peer / issue["path"], self.root / issue["path"])
        for issue in issues[self.root] + issues[self.peer]:
            support.sub(self.root / issue["path"], "## Observation\n", "## Observation\n\nExample.\n")
        self.cli(self.root, "index")
        self.assert_issues(self.root, issues[self.root] + issues[self.peer])
        self.assertEqual({"W2", "W7"} & self.work_findings(self.root), set())
        original = self.root / issues[self.peer][0]["path"]
        shutil.copyfile(original, original.with_name(original.stem + "-duplicate.md"))
        self.assertIn("W2", self.work_findings(self.root))
        self.assertNotIn("W2", self.work_findings(self.peer))

    def test_index_failure_reports_the_created_document(self):
        self.connect()
        blocked = self.root / "workflow/index/issues.md"
        blocked.mkdir(parents=True)
        output = self.cli(self.root, "new", "iss", "Recoverable report", "bug", status=2)
        path = support.doc(self.root, "iss")
        self.assertIn("ISS-001", output)
        self.assertIn(path.relative_to(self.root).as_posix(), output)
        self.assertIn("lipi index", output)
        self.assertTrue(path.read_text(encoding="utf-8").startswith("# Recoverable report\n"))
        blocked.rmdir()
        support.sub(path, "## Observation\n", "## Observation\n\nExample.\n")
        self.cli(self.root, "index")
        self.assert_issues(self.root, [{"id": "ISS-001", "path": path.relative_to(self.root).as_posix()}])
        self.new_issue(self.peer, "Next report", 2)

    # @trace ADR-025
    def test_collect_and_new_share_numbering_and_update_the_index(self):
        self.connect()
        source = self.base / "feedback source"
        support.w(source / "lipi.json", '{"workflow": "workflow"}\n')
        support.w(source / "workflow/README.md", "# Workflow\n")
        self.cli(source, "new", "iss", "Imported report", "friction", "lipi")
        source_path = support.doc(source, "iss")
        original = source_path.read_bytes()
        copy = self.peer / "src/lipi"
        shutil.copytree(support.SRC, copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        support.w(self.peer / ".gitignore", "/src/\n")

        # A directory excluded from the number scan must not receive new issues.
        target = self.peer / "workflow/issue"
        target.mkdir()
        self.git(target, "init", "-q")
        for args in (("collect", str(source)), ("new", "iss", "Unsafe", "bug")):
            self.cli(self.peer, *args, script=copy / "cli.py", status=2)
        self.assertEqual(list(target.iterdir()), [target / ".git"])
        shutil.rmtree(target)

        # Both commands use the copied CLI so collect targets this checkout.
        collected, output = self.concurrent(
            (self.peer, "collect", str(source)),
            (self.peer, "new", "iss", "Local report", "bug", "--format", "json"),
            script=copy / "cli.py",
        )
        self.assertIn("New issues: 1", collected)
        self.assertEqual(source_path.read_bytes(), original)
        local = self.created_issue(self.peer, "Local report", output)
        imported, = (self.peer / "workflow/issue").rglob("iss-*-imported-report.md")
        self.assertIn("- Source: external ", imported.read_text(encoding="utf-8"))
        imported_id = "ISS-" + imported.name.split("-")[1]
        self.assertCountEqual([local["id"], imported_id], ["ISS-001", "ISS-002"])
        self.assert_issues(self.peer, [local, {"id": imported_id,
                                              "path": imported.relative_to(self.peer).as_posix()}])
        self.assertEqual({"W2", "W7"} & self.work_findings(self.peer), set())
        self.new_issue(self.root, "After collecting", 3)

    def test_collect_does_not_follow_symlink_under_workflow(self):
        self.connect()
        source = self.base / "source"
        support.w(source / "lipi.json", '{"workflow": null}\n')
        self.cli(source, "new", "iss", "Feedback", "friction", "lipi")
        outside = self.base / "outside"
        outside.mkdir()
        try:
            (self.peer / "workflow/issue").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("Symbolic links are unavailable")
        copy = self.peer / "src/lipi"
        shutil.copytree(support.SRC, copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        self.cli(self.peer, "collect", str(source), status=2, script=copy / "cli.py")
        self.assertEqual(list(outside.iterdir()), [])
        self.new_issue(self.root, "Still first", 1)

    def test_independent_clone_and_help_do_not_opt_in(self):
        clone = self.base / 'another'
        self.git(self.root, 'clone', '-q', '--shared', str(self.root), str(clone))
        self.cli(self.root, 'worktree', 'connect', str(clone), status=2)
        for command in [('worktree', 'connect', '--help'), ('help', 'worktree')]:
            self.assertIn('lipi worktree connect', self.cli(self.root, *command))
        self.new_issue(self.root, 'Standalone', 1)
        self.assertFalse((self.root / '.git/lipi').exists())
        self.connect()
        before = self.registry().path.read_bytes()
        code, message = support.check_direct(self.root, '--config', 'lipi.json', 'new', 'iss', 'Other')
        self.assertEqual(code, 2, message)
        self.assertIn('--config', message)
        self.assertEqual(before, self.registry().path.read_bytes())

    def registry(self):
        return worktree.Registry(worktree.identity(self.root))

    def test_first_connect_can_be_retried_after_interruption(self):
        registry = self.registry()
        with patch.object(registry, 'save', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                registry.connect(self.root, self.peer)
        self.assertFalse(registry.path.exists())
        self.new_issue(self.root, 'Standalone after interruption', 1)
        self.connect()
        self.new_issue(self.peer, 'Back online', 2)

    def test_invalid_or_missing_registry_never_falls_back_to_local_numbers(self):
        self.connect()
        path = self.registry().path
        data = json.loads(path.read_bytes())
        for invalid in (b'{', b'[]', json.dumps(dict(data, schema=2)).encode(),
                        json.dumps(dict(data, maxima=dict(data['maxima'], iss=True))).encode(),
                        None):
            with self.subTest(invalid=invalid):
                if invalid is None:
                    path.unlink()
                else:
                    path.write_bytes(invalid)
                code, message = support.check_direct(self.peer, 'new', 'iss', 'Blocked')
                self.assertEqual(code, 2, message)
                self.assertIn(path.name, message)
                self.assertEqual(path.read_bytes() if path.exists() else None, invalid)
                self.assertFalse((self.peer / 'workflow/issue').exists())

    # @trace ADR-025
    def test_process_exit_releases_lock_and_preserves_reservation(self):
        self.connect()
        # A second process attempts the real OS lock while this process owns it,
        # then exits without Python cleanup immediately after persisting a number.
        script = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from lipi.worktree import numbering, _lock, WorktreeError
if len(sys.argv) == 3:
    try:
        with _lock(Path(sys.argv[2]), timeout=0):
            sys.exit('acquired a lock held by another process')
    except WorktreeError as error:
        print(error)
        sys.exit(0)
with numbering(Path.cwd(), 'iss') as reserve:
    os._exit(77 if reserve(None, Path.cwd() / 'workflow/issue') == 1 else 78)
"""
        command = support.PY + ['-c', script, str(support.SRC.parent)]
        lock = self.registry().lock
        with worktree._lock(lock):
            code, output = support.run(command + [str(lock)], cwd=self.root, env=self.env)
            self.assertEqual(code, 0, output)
            self.assertIn('Timed out', output)
        code, output = support.run(command, cwd=self.peer, env=self.env)
        self.assertEqual(code, 77, output)
        self.assertFalse((self.peer / 'workflow/issue').exists())
        self.new_issue(self.root, 'After interruption', 2)

    def test_shared_maxima_are_per_type_and_scanned_again_after_connect(self):
        support.wb(self.peer / 'workflow/history/iss-020-archive.md', b'\xff')
        support.w(self.root / 'workflow/adr/0001-original.md', '# Decision\n')
        self.connect()
        self.new_issue(self.root, 'Archive', 21)
        support.w(self.peer / '.gitignore', 'workflow/issue/\n')
        support.wb(self.peer / 'workflow/issue/2025/iss-058-ignored.md', b'\xff')
        self.new_issue(self.root, 'Manual addition', 59)
        support.wb(self.peer / 'workflow/adr/adr-015-other.md', b'\xff')
        result = json.loads(self.cli(self.root, 'new', 'adr', 'Choice', '--format', 'json'))
        self.assertEqual(result['id'], 'ADR-016')
        self.assertEqual(result['path'], 'workflow/adr/0016-choice.md')
