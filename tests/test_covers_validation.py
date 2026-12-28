"""Validation and graph of explicit covers across documentation roots (ADR-023, ADR-026)."""
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from tests import support


PAGE = '# Help\n\n## Request <a id="request"></a>\n\n'
EXAMPLES = (
    '\n```markdown\n<!-- covers: nowhere.md#fenced -->\n```\n\n'
    'Example `<!-- covers: nowhere.md#inline -->`.\n'
)


# @trace docs/ru/codes.md#d6,docs/ru/checking.md#structure,ADR-023,ADR-026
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

    def assert_covers_graph(self, structure, expected):
        nodes, edges = structure['nodes'], structure['edges']
        covers = [(edge['from'], edge['to']) for edge in edges if edge['type'] == 'covers']
        self.assertCountEqual(covers, expected)
        node_ids = {node['id'] for node in nodes}
        self.assertEqual(len(node_ids), len(nodes))
        self.assertEqual({endpoint for edge in covers for endpoint in edge} - node_ids, set())
        self.assertEqual(structure['counts'], {
            'nodes': len(nodes), 'edges': len(edges),
            'nodeTypes': dict(Counter(node['type'] for node in nodes)),
            'edgeTypes': dict(Counter(edge['type'] for edge in edges)),
        })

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
        valid_target = target + '#request'
        for path in source_paths:
            support.sub(root / path, missing, valid_target)
        data = self.assert_check(root, 0, '--structure')
        self.assert_covers_graph(data['structure'], [(path, valid_target) for path in source_paths])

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
        target = 'docs/en/README.md#request'
        for path in paths:
            support.sub(self.root / path, 'docs/en/README.md#missing', target)
        data = self.assert_check(self.root, 0, '--structure')
        self.assert_covers_graph(data['structure'], [(path, target) for path in paths])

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

    def external_decision(self, status, count=1):
        neighbor = self.root.parent / 'core'
        self.configure(neighbor, decisions='decisions')
        for number in range(1, count + 1):
            support.w(neighbor / ('decisions/adr-%03d-rule.md' % number),
                      '# Rule\n\n- Created: 2026-01-01\n- Updated: 2026-01-01\n'
                      '- Status: %s\n\n## Decision\n\nRule.\n' % status)
        return neighbor

    def test_covers_to_external_decisions_regardless_of_description(self):
        self.external_decision('accepted', count=4)
        repos = {'core': {'path': '../core', 'read': ['decisions']}}
        main = 'docs/README.md'
        development = 'docs/development/README.md'
        support.w(self.root / main, PAGE + '[Development](development/README.md)\n'
                  + '<!-- covers: core::ADR-001 -->\n')
        support.w(self.root / development, PAGE + '<!-- covers: core::ADR-002 -->\n'
                  + '<!-- covers: core::ADR-003 -->\n'
                  + '<!-- covers: core::ADR-004 -->\n')
        expected = [(main, 'core::ADR-001'), (development, 'core::ADR-002'),
                    (development, 'core::ADR-003'), (development, 'core::ADR-004')]
        for description in (None, 'docs/development', 'docs'):
            with self.subTest(description=description):
                self.configure(self.root, description=description, repos=repos)
                data = self.assert_check(self.root, 0, '--structure')
                self.assert_covers_graph(data['structure'], expected)

    def test_graph_preserves_existing_links_and_stops_at_external_anchor(self):
        neighbor = self.external_decision('accepted')
        support.w(neighbor / 'docs/README.md', PAGE + '[More](more.md)\n<!-- covers: ADR-001 -->\n')
        self.configure(self.root, description='system',
                       repos={'core': {'path': '../core', 'read': ['docs', 'decisions']}})
        guide = 'docs/README.md'
        system = 'system/README.md'
        target = 'core::docs/README.md#request'
        support.w(self.root / guide, PAGE + '<!-- covers: system/README.md#request -->\n')
        support.w(self.root / system, PAGE + '[Guide](../docs/README.md)\n'
                  + '<!-- covers: %s -->\n' % target)

        graph = self.assert_check(self.root, 0, '--structure')['structure']
        self.assert_covers_graph(graph, [(guide, system + '#request'), (system, target)])
        self.assertEqual([(e['from'], e['to']) for e in graph['edges'] if e['type'] == 'link'],
                         [(system, guide)])
        foreign = {n['id']: n['path'] for n in graph['nodes'] if n['id'].startswith('core::')}
        self.assertEqual(foreign, {target: 'core::docs/README.md',
                                   'core::docs/README.md': 'core::docs/README.md'})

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
        data = self.assert_check(self.root, 1, '--structure', errors=(('D6', path, 5, denied),),
                                 warnings=warnings)
        self.assertIn('requires docs', data['errors'][0]['message'])
        self.assert_covers_graph(data['structure'], [(path, 'core::ADR-001')])

        support.set_config(self.root, codes={'D6': 'off'})
        muted = self.assert_check(self.root, 0, '--structure', warnings=warnings)
        self.assertEqual(muted['structure'], data['structure'])

    def test_unreadable_external_target_in_translation_leaves_primary_traces_intact(self):
        neighbor = self.external_decision('accepted')
        (neighbor / 'decisions/adr-002-unreadable.md').write_bytes(b'\xff')
        self.configure(self.root, docs='docs/en',
                       languages={'default': 'en', 'editions': {'en': 'docs/en', 'ru': 'docs/ru'}},
                       repos={'core': {'path': '../core', 'read': ['decisions']}})
        support.w(self.root / 'docs/en/README.md', PAGE + '<!-- covers: core::ADR-001 -->\n')
        support.w(self.root / 'src/main.py', '# %s core::ADR-001\nrun()\n' % support.TAG)
        path = 'docs/ru/README.md'
        translated = PAGE + '<!-- covers: core::ADR-001 -->\n'
        support.w(self.root / path, translated)
        before = self.assert_check(self.root, 0, '--structure')['structure']
        self.assert_covers_graph(before, [('docs/en/README.md', 'core::ADR-001'),
                                          (path, 'core::ADR-001')])
        self.assertEqual({e['type'] for e in before['edges'] if e['to'] == 'core::ADR-001'},
                         {'trace', 'covers'})
        support.w(self.root / path, translated + '<!-- covers: core::ADR-002 -->\n')
        data = self.assert_check(self.root, 0, '--structure',
                                 warnings=[('T4', path, 6, 'core::ADR-002')])
        self.assertEqual(data['structure'], before)

    # @trace docs/ru/codes.md#t2
    def test_additional_covers_in_structure_leave_staged_drift_unchanged(self):
        self.external_decision('accepted')
        self.configure(self.root, docs='docs/en', description='system',
                       languages={'default': 'en', 'editions': {'en': 'docs/en', 'ru': 'docs/ru'}},
                       repos={'core': {'path': '../core', 'read': ['decisions']}})
        main = 'docs/en/README.md'
        additional_pages = ('docs/ru/README.md', 'system/README.md')
        stale_anchor = main + '#request'
        targets = ('architecture.md#request', stale_anchor, 'core::ADR-001')
        code_path = 'src/request.py'
        for path in (main, *additional_pages, 'architecture.md'):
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
        drift = (('T2', code_path, 0, stale_anchor),)
        control = self.assert_check(self.root, 0, *flags, warnings=drift)['structure']
        self.assertEqual([row['anchor'] for row in control['stale']], [stale_anchor])
        for path in additional_pages:
            support.w(self.root / path, PAGE + '<!-- covers: %s -->\n' % ', '.join(targets))

        data = self.assert_check(self.root, 0, *flags, warnings=drift)
        self.assertEqual(data['structure']['stale'], control['stale'])
        self.assert_covers_graph(data['structure'],
                                 [(path, target) for path in additional_pages for target in targets])
