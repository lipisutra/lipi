"""Validation of explicit covers across documentation roots (ADR-023)."""
import json
import tempfile
import unittest
from pathlib import Path

from tests import support


PAGE = '# Help\n\n## Request <a id="request"></a>\n\n'
EXAMPLES = (
    '\n```markdown\n<!-- covers: nowhere.md#fenced -->\n```\n\n'
    'Example `<!-- covers: nowhere.md#inline -->`.\n'
)


# @trace docs/ru/codes.md#d6,ADR-023
class CoversValidation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='lipi-covers-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'consumer'

    def configure(self, root, **config):
        support.w(root / 'lipi.json', json.dumps({'workflow': None, **config}) + '\n')

    def assert_check(self, root, expected_exit, *args, errors=(), warnings=()):
        code, data = support.check_json(root, *args)
        self.assertIsNotNone(data, code)
        self.assertEqual(code, expected_exit, data)
        for key, expected in (('errors', errors), ('warnings', warnings)):
            findings = [(row['code'], row['file'], row['line'], row['subject'])
                        for row in data[key]]
            self.assertEqual(findings, list(expected), data)
            self.assertEqual(data['summary'][key], len(expected), data)
        return data

    def assert_levels(self, root, source_paths, target):
        missing = target + '#missing'
        findings = tuple(('D6', path, 5, missing) for path in sorted(source_paths))
        for path in source_paths:
            with (root / path).open('a', encoding='utf-8') as stream:
                stream.write('<!-- covers: %s -->\n' % missing + EXAMPLES)

        self.assert_check(root, 1, errors=findings)
        support.set_config(root, codes={'D6': 'warning'})
        self.assert_check(root, 0, warnings=findings)
        self.assert_check(root, 1, '--strict', warnings=findings)
        support.set_config(root, codes={'D6': 'off'})
        self.assert_check(root, 0)

        support.set_config(root, codes={})
        for path in source_paths:
            support.sub(root / path, missing, target + '#request')
        self.assert_check(root, 0)

    def test_covers_in_default_required_and_optional_editions(self):
        editions = {'en': 'docs/en', 'ru': 'docs/ru', 'de': 'docs/de'}
        self.configure(self.root, docs=editions['en'],
                       languages={'default': 'en', 'editions': editions,
                                  'required': ['en', 'ru']})
        paths = [base + '/README.md' for base in editions.values()]
        for path in paths:
            support.w(self.root / path, PAGE)

        self.assert_levels(self.root, paths, 'docs/en/README.md')

    def test_covers_in_separate_nested_and_shared_description(self):
        for description in ('system', 'docs/system', 'docs'):
            with self.subTest(description=description):
                root = self.root / description.replace('/', '-')
                path = description + '/README.md'
                self.configure(root, description=description, skip_dirs=['ignored'])
                support.w(root / 'docs/README.md', PAGE)
                support.w(root / path, PAGE)
                support.w(root / description / 'ignored/example.md',
                          PAGE + '<!-- covers: docs/README.md#missing -->\n')

                self.assert_levels(root, [path], 'docs/README.md')

    def test_description_contains_editions_and_excludes_ignored_files(self):
        self.configure(self.root, docs='docs/en', description='docs',
                       languages={'default': 'en', 'editions': {'en': 'docs/en', 'ru': 'docs/ru'}})
        support.git_init(self.root)
        support.w(self.root / '.gitignore', 'docs/private/\n')
        paths = ['docs/README.md', 'docs/en/README.md', 'docs/ru/README.md']
        for path in paths + ['docs/private/example.md']:
            links = '[EN](en/README.md) [RU](ru/README.md)\n' if path == 'docs/README.md' else ''
            support.w(self.root / path, PAGE + '<!-- covers: docs/en/README.md#missing -->\n' + links)
        self.assert_check(self.root, 1, errors=[
            ('D6', path, 5, 'docs/en/README.md#missing') for path in paths])

    def test_alias_preserves_existing_edges_but_does_not_repeat_findings(self):
        self.configure(self.root)
        support.w(self.root / 'docs/README.md', PAGE + '[Guide](guide.md)\n')
        support.w(self.root / 'docs/guide.md',
                  PAGE + '<!-- covers: docs/README.md#request, docs/README.md#missing -->\n')
        try:
            (self.root / 'docs/alias.md').symlink_to('guide.md')
        except (OSError, NotImplementedError) as error:
            self.skipTest(str(error))
        data = self.assert_check(self.root, 1, '--structure', errors=[
            ('D6', 'docs/guide.md', 5, 'docs/README.md#missing')])
        edges = [edge for edge in data['structure']['edges'] if edge['type'] == 'covers']
        self.assertEqual(edges, [{'from': 'docs/guide.md', 'to': 'docs/README.md#request',
                                  'type': 'covers'}] * 2)

    def external_decision(self, status):
        neighbor = self.root.parent / 'core'
        self.configure(neighbor, decisions='decisions')
        support.w(neighbor / 'decisions/adr-001-rule.md',
                  '# Rule\n\n- Created: 2026-01-01\n- Updated: 2026-01-01\n'
                  '- Status: %s\n\n## Decision\n\nRule.\n' % status)
        return neighbor

    def test_covers_respect_read_and_keep_t3_and_t4_when_d6_is_off(self):
        neighbor = self.external_decision('rejected')
        support.w(neighbor / 'docs/README.md', PAGE)
        repos = {'core': {'path': '../core', 'read': ['decisions']},
                 'offline': {'path': '../absent', 'read': ['decisions']}}
        self.configure(self.root, description='system', repos=repos)
        support.w(self.root / 'docs/README.md', PAGE)
        path = 'system/README.md'
        denied = 'core::docs/README.md#request'
        support.w(self.root / path, PAGE + '<!-- covers: %s -->\n' % denied
                  + '<!-- covers: core::ADR-001 -->\n'
                  + '<!-- covers: offline::ADR-001 -->\n')

        warnings = (('T3', path, 6, 'core::ADR-001 rejected'),
                    ('T4', path, 7, 'offline::ADR-001'))
        data = self.assert_check(self.root, 1, errors=(('D6', path, 5, denied),),
                                 warnings=warnings)
        self.assertIn('requires docs', data['errors'][0]['message'])

        support.set_config(self.root, codes={'D6': 'off'})
        self.assert_check(self.root, 0, warnings=warnings)

    def test_unreadable_external_target_in_translation_leaves_primary_traces_intact(self):
        neighbor = self.external_decision('accepted')
        (neighbor / 'decisions/adr-002-unreadable.md').write_bytes(b'\xff')
        self.configure(self.root, docs='docs/en',
                       languages={'default': 'en', 'editions': {'en': 'docs/en', 'ru': 'docs/ru'}},
                       repos={'core': {'path': '../core', 'read': ['decisions']}})
        support.w(self.root / 'docs/en/README.md', PAGE + '<!-- covers: core::ADR-001 -->\n')
        support.w(self.root / 'src/main.py', '# %s core::ADR-001\nrun()\n' % support.TAG)
        path = 'docs/ru/README.md'
        support.w(self.root / path, PAGE)
        before = self.assert_check(self.root, 0, '--structure')['structure']
        self.assertEqual({e['type'] for e in before['edges'] if e['to'] == 'core::ADR-001'},
                         {'trace', 'covers'})
        support.w(self.root / path, PAGE + '<!-- covers: core::ADR-002 -->\n')
        data = self.assert_check(self.root, 0, '--structure',
                                 warnings=[('T4', path, 5, 'core::ADR-002')])
        self.assertEqual(data['structure'], before)

    # @trace docs/ru/codes.md#t2
    def test_covers_in_new_roots_leave_structure_and_drift_unchanged(self):
        self.external_decision('accepted')
        self.configure(self.root, docs='docs/en', description='system',
                       languages={'default': 'en', 'editions': {'en': 'docs/en', 'ru': 'docs/ru'}},
                       repos={'core': {'path': '../core', 'read': ['decisions']}})
        main = 'docs/en/README.md'
        new_pages = ('docs/ru/README.md', 'system/README.md')
        target = 'architecture.md#request'
        code_path = 'src/request.py'
        for path in (main, *new_pages, 'architecture.md'):
            support.w(self.root / path, PAGE + 'Contract.\n')
        support.w(self.root / code_path,
                  '# %s %s#request\ndef request():\n    return 1\n' % (support.TAG, main))
        support.git_init(self.root)
        code, out = support.commit(self.root)
        self.assertEqual(code, 0, out)

        support.sub(self.root / 'architecture.md', 'Contract.', 'Changed contract.')
        support.sub(self.root / code_path, 'return 1', 'return 2')
        code, out = support.git(self.root, 'add', 'architecture.md', code_path)
        self.assertEqual(code, 0, out)

        flags = ('--staged', '--structure')
        drift = (('T2', code_path, 0, main + '#request'),)
        control = self.assert_check(self.root, 0, *flags, warnings=drift)['structure']
        self.assertEqual([row['anchor'] for row in control['stale']], [main + '#request'])
        self.assertFalse({target, 'core::ADR-001'} & {row['id'] for row in control['nodes']})
        for path in new_pages:
            with self.subTest(path=path):
                support.w(self.root / path, PAGE + '<!-- covers: %s, core::ADR-001 -->\n' % target)
                data = self.assert_check(self.root, 0, *flags, warnings=drift)
                self.assertEqual(data['structure'], control)
            support.w(self.root / path, PAGE + 'Contract.\n')
