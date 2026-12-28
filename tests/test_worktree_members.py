import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests import support
from lipi.checker import worktree_members


# @trace ADR-025
class WorktreeMemberTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='lipi-worktree-members-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.main = self.base / 'main'
        self.main.mkdir()
        support.git_init(self.main)
        support.w(self.main / 'app' / 'lipi.json', '{}')
        support.w(self.main / 'lib' / 'lipi.json', '{}')
        code, output = support.commit(self.main)
        self.assertEqual(code, 0, output)
        self.linked = self.base / 'linked'
        code, output = support.git(self.main, 'worktree', 'add', '--detach', str(self.linked))
        self.assertEqual(code, 0, output)
        self.addCleanup(support.git, self.main, 'worktree', 'remove', '--force', str(self.linked))
        self.project = self.linked / 'app'
        self.key = worktree_members.identity(self.main / 'app')

    def maxima(self, *prefixes):
        return worktree_members.member_numbers(self.project, self.key, prefixes)

    def write(self, relative, data=b'\xff'):
        support.wb(self.project / relative, data)

    def symlink(self, relative, target, directory=False):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.symlink_to(target, target_is_directory=directory)
        except OSError:
            self.skipTest('Symbolic links are unavailable')

    def test_identity_uses_git_prefix_and_ignores_git_environment(self):
        with patch.dict(os.environ, {'GIT_DIR': str(self.main / '.git'),
                                     'GIT_WORK_TREE': str(self.main),
                                     'GIT_COMMON_DIR': str(self.base / 'fake')}):
            self.assertEqual(self.key, (self.main / '.git', 'app/'))
            self.assertEqual(worktree_members.identity(self.project), self.key)
            self.assertEqual(worktree_members.identity(self.linked), (self.main / '.git', ''))
            self.assertIsNone(worktree_members.identity(self.base))
        with self.assertRaises(worktree_members.WorktreeError):
            worktree_members.member_numbers(self.linked / 'lib', self.key, ['iss'])

    def test_same_git_directory_alone_does_not_register_a_checkout(self):
        forged = self.base / 'forged'
        support.wb(forged / '.git', (self.linked / '.git').read_bytes())
        support.w(forged / 'app' / 'lipi.json', '{}')
        self.assertEqual(worktree_members.identity(forged / 'app'), self.key)
        with patch.object(worktree_members, '_member_config') as config:
            with self.assertRaises(worktree_members.WorktreeError):
                worktree_members.member_numbers(forged / 'app', self.key, ['iss'])
            config.assert_not_called()

    def test_names_only_from_both_archives_custom_workflow_and_feedback(self):
        self.write('lipi.json', b'{"workflow":"work", "decisions":"choices"}')
        self.write('.gitignore', b'work/issue/\n')
        self.write('work/history/issue/2024/iss-091-workflow-archive.md')
        self.write('choices/0086-decision.md')
        self.assertEqual(self.maxima('iss', 'adr'), {'iss': 91, 'adr': 86})
        self.write('history/issue/2023/iss-092-project-archive.md')
        self.write('choices/history/0087-archived-decision.md')
        self.assertEqual(self.maxima('iss', 'adr'), {'iss': 92, 'adr': 87})
        self.write('work/issue/2027/iss-099-ignored.md')
        self.assertEqual(self.maxima('iss'), {'iss': 99})
        self.write('.agents/lipi-feedback/iss-101-feedback.md')
        self.write('history/choices/0088-older-decision.md')
        self.write('work/audit/2026/aud-010-run/pln-999-attachment.md')
        self.write('work/plan/2026/pln-005-plan.md')
        self.assertEqual(self.maxima('iss', 'adr', 'aud', 'pln', 'dsc'),
                         {'iss': 101, 'adr': 88, 'aud': 10, 'pln': 5, 'dsc': 0})

    def test_empty_workflow_setting_leaves_numbering_to_archives_and_feedback(self):
        self.write('lipi.json', b'{"workflow": ""}')
        self.write('iss-999-unrelated.md')
        self.write('history/iss-005-archive.md')
        self.assertEqual(self.maxima('iss'), {'iss': 5})

    def test_names_outside_project_and_in_linked_subdirectory_are_skipped(self):
        self.write('workflow/issue/2026/iss-005-local.md')
        sibling = self.linked / 'lib'
        support.w(sibling / 'iss-999-sibling.md', '')
        self.symlink('workflow/other-project', sibling, directory=True)
        self.symlink('workflow/iss-998-link.md', sibling / 'iss-999-sibling.md')
        self.write('workflow/iss-997-nested/.git', b'gitdir: ../../elsewhere')
        self.write('workflow/iss-997-nested/iss-997-foreign.md')
        self.assertEqual(self.maxima('iss'), {'iss': 5})

    def test_unavailable_and_unsafe_numbering_paths_are_errors(self):
        missing = self.base / 'missing'
        with self.assertRaises(worktree_members.WorktreeError):
            worktree_members.member_numbers(missing, self.key, ['iss'])
        for config in (b'[]', b'{', b'\xff', b'{"workflow": 3}',
                       b'{"workflow": "../lib"}', b'{"decisions": "../lib"}'):
            with self.subTest(config=config):
                self.write('lipi.json', config)
                with self.assertRaises(worktree_members.WorktreeError):
                    self.maxima('iss')
        self.write('lipi.json', b'{}')
        self.write('workflow/.git', b'gitdir: ../elsewhere')
        with self.assertRaises(worktree_members.WorktreeError):
            self.maxima('iss')

    def test_symlink_replacement_and_unsafe_config_are_rejected(self):
        self.symlink('alias', self.project, directory=True)
        with self.assertRaises(worktree_members.WorktreeError):
            worktree_members.member_numbers(self.project / 'alias', self.key, ['iss'])
        self.symlink('workflow', self.linked / 'lib', directory=True)
        with self.assertRaises(worktree_members.WorktreeError):
            self.maxima('iss')
        (self.project / 'lipi.json').unlink()
        self.symlink('lipi.json', self.linked / 'lib' / 'lipi.json')
        with self.assertRaises(worktree_members.WorktreeError):
            self.maxima('iss')

    def test_incomplete_name_scan_fails(self):
        self.write('workflow/issue/2026/iss-005-local.md')
        scan = os.scandir

        def inaccessible(path):
            if Path(path) == self.project / 'workflow' / 'issue':
                raise PermissionError('unreadable test directory')
            return scan(path)

        with patch('lipi.checker.workflow_layout.os.scandir', side_effect=inaccessible):
            with self.assertRaisesRegex(worktree_members.WorktreeError, 'unreadable test directory'):
                self.maxima('iss')

    @unittest.skipUnless(os.scandir in os.supports_fd, 'Requires directory descriptors')
    def test_directory_replaced_before_open_is_not_scanned(self):
        self.write('workflow/issue/iss-001-local.md')
        folder = self.project / 'workflow/issue'
        outside = self.base / 'outside'
        support.w(outside / 'iss-999-outside.md', '')
        original_open = os.open

        def replace_before_open(path, *args, **kwargs):
            if path == folder:
                folder.rename(folder.with_name('old'))
                folder.symlink_to(outside, target_is_directory=True)
            return original_open(path, *args, **kwargs)

        with patch('lipi.checker.workflow_layout.os.open', side_effect=replace_before_open):
            with self.assertRaises(worktree_members.WorktreeError):
                self.maxima('iss')
        self.assertTrue(folder.is_symlink())
