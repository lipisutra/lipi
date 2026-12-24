"""Decision paths from the selected page or section (ADR-023 and ISS-037)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import support

from lipi.checker.config import load_config, validate_config
from lipi.checker.model import Project
from lipi.i18n import use_language
from lipi.slice_output import select_response
from lipi.slice_query import build_slice


API = 'docs/api.md'
DECISIONS = 'workflow/adr'
FIRST_DECISION = DECISIONS + '/adr-001-rule.md'
SECTION = '# Contract\n\n## Request <a id="request"></a>\n\n'


def section(anchor, *targets):
    return '## %s <a id="%s"></a>\n\n<!-- covers: %s -->\n' % (
        anchor.capitalize(), anchor, ', '.join(targets))


def keys(items):
    return [(item.get('repo'), item['target']) for item in items]


def items(response, kind):
    return [item for block in response['blocks'] if block['kind'] == kind
            for item in block['items']]


# @trace docs/ru/slice-covers.md#paths,docs/ru/slice-covers.md#output
class SliceCovers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='lipi-slice-covers-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / 'client'
        self.core = self.base / 'core'
        for owner in (self.root, self.core):
            support.w(owner / 'lipi.json', json.dumps({'workflow': None, 'decisions': DECISIONS}))
            support.w(owner / 'docs/README.md', '# Guide\n\n[API](api.md)\n')
            support.git_init(owner)
        self.connect('docs', 'decisions')

    def connect(self, *scopes, **options):
        support.set_config(self.root, repos={'core': {'path': '../core', 'read': list(scopes), **options}})

    def decision(self, owner, number, *, path=None, body='Rule.'):
        path = path or (DECISIONS + '/adr-%03d-rule.md' % number)
        support.w(owner / path, '# Rule %d\n\n- Created: 2026-01-01\n- Updated: 2026-01-01\n'
                  '- Status: accepted\n\n## Decision <a id="example"></a>\n\n%s\n' % (number, body))
        return path

    def write_paths(self, *, external):
        owner = self.core if external else self.root
        qualifier = 'core::' if external else ''
        intermediate = API if external else 'docs/contract.md'
        if not external:
            support.w(owner / 'docs/README.md', '# Guide\n\n[API](api.md) and [Contract](contract.md)\n')
        self.decision(owner, 1)
        support.w(owner / intermediate, SECTION + '<!-- covers: ADR-001 -->\n')
        targets = ('ADR-001', intermediate + '#request', FIRST_DECISION + '#example')
        anchors = ('request', 'indirect', 'section')
        support.w(self.root / API, '# API\n\n' + '\n'.join(
            section(anchor, qualifier + target) for anchor, target in zip(anchors, targets)))
        return targets

    def marker(self, *targets):
        support.w(self.root / 'src/other.py', '# %s %s\ndef run():\n    return 1\n' % (
            support.TAG, ', '.join(targets)))

    def command(self, *args, language='en', fmt='json', expected=0):
        env = support.language_env(self.base / ('profile-' + language), language)
        code, output = support.run(support.PY + [str(support.CLI), *args, '--format', fmt],
                                   cwd=self.root, env=env)
        self.assertEqual(code, expected, output)
        return json.loads(output) if fmt == 'json' else output

    def sliced(self, query):
        # Fixtures change files and read scopes between queries. Rebuild the project each time.
        with use_language('en'):
            project = self.project()
            self.assertEqual(validate_config(self.root, project.cfg), [])
            response, code = build_slice(project, query)
            self.assertEqual(code, 0, response)
            return select_response(response, project.cfg['slice_budget'])

    def step(self, path, line, target, *, repo=None, target_repo=None, connected=True):
        result = {'path': path, 'line': line, 'target': target}
        if connected:
            result.update(repo=repo, target_repo=target_repo)
        return result

    def assert_obligations(self, response, expected):
        obey = items(response, 'obey')
        self.assertCountEqual(keys(obey), expected)
        self.assertEqual(response['summary']['decisions'], len(expected))
        return {(item.get('repo'), item['target']): item for item in obey}

    def assert_three_paths(self, targets, *, external, localized=False):
        repo = 'core' if external else None
        decision = (repo, 'ADR-001')
        for anchor, line, target in zip(('request', 'indirect', 'section'), (5, 9, 13), targets):
            with self.subTest(anchor=anchor):
                query = API + '#' + anchor
                result = self.sliced(query)
                obey = self.assert_obligations(result, [decision])[decision]
                expected = [self.step(API, line, target, target_repo=repo, connected=external)]
                if anchor == 'indirect':
                    expected.append(self.step(target.split('#')[0], 5, 'ADR-001', repo=repo,
                                              target_repo=repo, connected=external))
                self.assertEqual(obey['covers'], expected)
                self.assertEqual((obey['status'], obey['relation']), ('accepted', 'mark'))
                if localized:
                    for language, line_label in (('en', 'line'), ('ru', 'строка')):
                        self.assertEqual(self.command('slice', query, language=language), result)
                        suffix = ', %s 5' % line_label if anchor == 'indirect' else ''
                        explanation = ' (covers %s:%d → core::%s%s)' % (API, line, target, suffix)
                        text = self.command('slice', query, language=language, fmt='text')
                        rule, = [row.strip() for row in text.splitlines()
                                 if row.strip().startswith('core::ADR-001 ')]
                        self.assertTrue(rule.endswith(explanation), text)
        page = self.assert_obligations(self.sliced(API), [decision])[decision]
        self.assertEqual(page['covers'], [self.step(API, 5, 'ADR-001', target_repo=repo,
                                                  connected=external)])

    def test_external_paths_match_issue_with_or_without_a_code_mark(self):
        targets = self.write_paths(external=True)
        self.assert_three_paths(targets, external=True, localized=True)
        self.marker('core::ADR-001')
        self.assert_three_paths(targets, external=True)

    def test_local_paths_and_document_by_number(self):
        support.set_config(self.root, repos={})
        targets = self.write_paths(external=False)
        self.assert_three_paths(targets, external=False)
        self.marker('ADR-001')
        self.assert_three_paths(targets, external=False)

        path = self.decision(self.root, 2, body='<!-- covers: docs/contract.md#request -->')
        numbered = self.assert_obligations(self.command('slice', 'ADR-002'),
                                            [(None, 'ADR-001'), (None, 'ADR-002')])
        self.assertEqual(numbered[None, 'ADR-001']['covers'], [
            self.step(path, 9, 'docs/contract.md#request', connected=False),
            self.step('docs/contract.md', 5, 'ADR-001', connected=False)])

    def test_sections_keep_distinct_numbers_and_owners_and_ignore_code_examples(self):
        self.write_paths(external=True)
        for number in (2, 3, 4, 5):
            self.decision(self.core, number)
        self.decision(self.root, 1)
        support.w(self.core / API, SECTION + '<!-- covers: ADR-002 -->\n\n'
                  + section('sibling', 'ADR-004'))
        support.sub(self.root / API, 'core::ADR-001', 'core::adr-0001, ADR-001')
        support.sub(self.root / API, 'adr-001-rule.md', 'adr-003-rule.md')
        support.w(self.root / API, (self.root / API).read_text(encoding='utf-8')
                  + '\n```markdown\n<!-- covers: core::ADR-004 -->\n```\n\n'
                  + 'Example `<!-- covers: core::ADR-005 -->`.\n')

        expected = {'request': [(None, 'ADR-001'), ('core', 'ADR-001')],
                    'indirect': [('core', 'ADR-002')], 'section': [('core', 'ADR-003')]}
        for anchor, obligations in expected.items():
            with self.subTest(anchor=anchor):
                self.assert_obligations(self.sliced(API + '#' + anchor), obligations)
        whole = self.assert_obligations(self.sliced(API),
                                        [item for group in expected.values() for item in group])
        self.assertEqual(whole['core', 'ADR-001']['covers'], [
            self.step(API, 5, 'ADR-001', target_repo='core')])

    def test_local_intermediates_are_documentation_including_all_editions_and_root_readme(self):
        support.set_config(self.root, repos={}, workflow='workflow', description='system',
                           docs='docs/en', languages={'default': 'en', 'required': ['en'],
                                                      'editions': {'en': 'docs/en', 'de': 'docs/de'}})
        self.decision(self.root, 1)
        permitted = ('README.md', 'system/guide.md', 'docs/en/guide.md', 'docs/de/guide.md')
        forbidden = ('notes/private.md', '.agents/guide.md', 'docs/en/AGENTS.md',
                     'workflow/issue/2026/iss-001-example.md', DECISIONS + '/adr-002/attachment.md')
        for path in (*permitted, *forbidden):
            support.w(self.root / path, SECTION + '<!-- covers: ADR-001 -->\n')
        support.w(self.root / 'docs/en/api.md', '# API\n\n' + '\n'.join(
            section('case-%d' % number, path + '#request')
            for number, path in enumerate((*permitted, *forbidden))))

        for number, path in enumerate((*permitted, *forbidden)):
            if path == forbidden[1]:
                # The documentation root can overlap with work and agent files.
                support.set_config(self.root, description='.')
            with self.subTest(path=path):
                expected = [(None, 'ADR-001')] if path in permitted else []
                self.assert_obligations(self.sliced('docs/en/api.md#case-%d' % number), expected)

    def test_explicit_documentation_under_agents_can_be_an_intermediate(self):
        manual = '.agents/manual'
        guide = manual + '/guide.md'
        support.set_config(self.root, description=manual)
        support.set_config(self.core, docs=manual)
        for owner in (self.root, self.core):
            self.decision(owner, 1)
            support.w(owner / guide, SECTION + '<!-- covers: ADR-001 -->\n')
        support.w(self.root / API, '# API\n\n' + section('request', guide + '#request',
                                                       'core::' + guide + '#request'))
        self.assert_obligations(self.sliced(API + '#request'), [(None, 'ADR-001'), ('core', 'ADR-001')])

    def test_decision_anchor_requires_a_unique_main_file_and_unambiguous_anchor(self):
        for owner, prefix in ((self.root, ''), (self.core, 'core::')):
            with self.subTest(owner=owner.name):
                duplicate = DECISIONS + '/0001-duplicate.md'
                main = DECISIONS + '/adr-002-split/adr-002-readme.md'
                attachment = DECISIONS + '/adr-002-split/attachment.md'
                self.decision(owner, 1)
                self.decision(owner, 1, path=duplicate)
                self.decision(owner, 2, path=main)
                support.w(owner / attachment, SECTION + '<!-- covers: ADR-002 -->\n')
                support.sub(owner / main, 'Rule.', 'Rule.\n\n## Same <a id="example"></a>\n')
                support.w(self.root / API, '# API\n\n' + '\n'.join((
                    section('duplicate', prefix + FIRST_DECISION + '#example'),
                    section('attachment', prefix + attachment + '#request'),
                    section('anchor', prefix + main + '#example'))))
                for anchor in ('duplicate', 'attachment', 'anchor'):
                    self.assert_obligations(self.sliced(API + '#' + anchor), [])
                checked = self.command('check', expected=1)
                d6 = [row['subject'] for row in checked['errors'] if row['code'] == 'D6']
                self.assertEqual(d6, [prefix + main + '#example'])
                support.sub(owner / main, '## Same <a id="example"></a>', '## Same')
                self.assert_obligations(self.sliced(API + '#anchor'), [
                    (prefix.rstrip(':') or None, 'ADR-002')])

    def test_neighbor_docs_can_use_page_dirs_but_cannot_take_a_third_step(self):
        for number in range(1, 6):
            self.decision(self.core, number)
        self.decision(self.root, 6)
        third = self.core / 'vendor'
        support.w(third / 'lipi.json', json.dumps({'workflow': None, 'decisions': DECISIONS}))
        self.decision(third, 7)
        support.git_init(third)
        support.set_config(self.core, repos={'client': {'path': '../client', 'read': ['decisions']},
                                             'vendor': {'path': 'vendor', 'read': ['decisions']}})
        self.connect('docs', 'decisions', 'code', page_dirs=['notes', 'vendor'])
        notes = 'notes/contract.md'
        support.w(self.core / notes, SECTION + '<!-- covers: adr-0001, client::ADR-006, vendor::ADR-007 -->\n'
                  '<!-- covers: notes/contract.md#request, notes/contract.md#chained -->\n'
                  '[Comparison](../workflow/adr/adr-003-rule.md#example)\n'
                  '```markdown\n<!-- covers: ADR-004 -->\n```\n\n'
                  'Example `<!-- covers: ADR-005 -->`.\n\n' + section('chained', 'ADR-002'))
        support.w(self.core / 'src/other.py', '# %s %s#request, ADR-004\n' % (support.TAG, notes))
        support.w(self.root / API, '# API\n\n' + section('request', 'core::' + notes + '#request'))
        with self.forbid_neighbor_reads(third):
            result, code = build_slice(self.project(), API + '#request')
        self.assertEqual(code, 0)
        only = self.assert_obligations(result, [('core', 'ADR-001')])['core', 'ADR-001']
        self.assertEqual(only['covers'], [self.step(API, 5, notes + '#request', target_repo='core'),
                                         self.step(notes, 5, 'ADR-001', repo='core', target_repo='core')])
        self.assertEqual([row['repo'] for row in result['checks']['repos']], [None, 'core'])
        self.assert_obligations(self.command('slice', API + '#request'), [('core', 'ADR-001')])

        self.connect('docs', 'decisions')
        with self.forbid_neighbor_reads(self.core / notes, third):
            result, code = build_slice(self.project(), API + '#request')
        self.assertEqual(code, 0)
        self.assert_obligations(result, [])

    def project(self):
        return Project(self.root, load_config(self.root, None))

    def forbid_neighbor_reads(self, *paths):
        read_text = Path.read_text

        def guarded(path, *args, **kwargs):
            self.assertFalse(any(path == item or item in path.parents for item in paths), path)
            return read_text(path, *args, **kwargs)

        return patch.object(Path, 'read_text', guarded)

    def test_read_scopes_and_exclusions_do_not_open_denied_files(self):
        self.write_paths(external=True)
        excluded = ('docs/ignored/private.md', 'docs/skipped/private.md', 'AGENTS.md')
        support.w(self.core / '.gitignore', 'docs/ignored/\n')
        support.set_config(self.core, skip_dirs=['skipped'])
        for path in excluded:
            support.w(self.core / path, SECTION + '<!-- covers: ADR-001 -->\n')
        support.w(self.root / 'docs/excluded.md', SECTION + '<!-- covers: %s -->\n' % ', '.join(
            'core::' + path + '#request' for path in excluded))

        for read, forbidden in ((('docs',), (DECISIONS,)), (('decisions',), (API,))):
            self.connect(*read)
            decision_only = [('core', 'ADR-001')] if read == ('decisions',) else []
            for query, expected in ((API + '#request', decision_only), (API + '#section', decision_only),
                                    (API + '#indirect', []), ('docs/excluded.md#request', [])):
                with self.subTest(read=read, query=query), self.forbid_neighbor_reads(
                        *(self.core / path for path in (*forbidden, *excluded))):
                    response, code = build_slice(self.project(), query)
                    self.assertEqual(code, 0)
                    self.assert_obligations(response, expected)
                    self.assertFalse(response['incomplete'])
                    self.assertEqual(items(response, 'signals'), [])

            checked = self.command('check', expected=1)
            d6 = [row['subject'] for row in checked['errors'] if row['code'] == 'D6']
            denied = ['core::' + API + '#request'] if decision_only else [
                'core::ADR-001', 'core::' + FIRST_DECISION + '#example']
            self.assertCountEqual(d6, denied + ['core::' + path + '#request' for path in excluded])
            self.assertEqual(checked['warnings'], [])

    def test_neighbor_without_config_does_not_look_up_numbers_in_readable_section(self):
        self.write_paths(external=True)
        (self.core / 'lipi.json').unlink()
        with self.forbid_neighbor_reads(self.core / DECISIONS):
            result, code = build_slice(self.project(), API + '#indirect')
        self.assertEqual(code, 0)
        self.assert_obligations(result, [])
        self.assertFalse(result['incomplete'])
        self.assertEqual(items(result, 'signals'), [])
        self.assertTrue(items(self.command('slice', 'core::' + API + '#request'), 'excerpt'))

    def test_unavailable_neighbor_preserves_local_covers_even_with_t4_off(self):
        self.write_paths(external=True)
        self.decision(self.root, 2)
        support.sub(self.root / API, 'core::ADR-001', 'core::ADR-001, ADR-002')
        self.assert_obligations(self.sliced(API), [(None, 'ADR-002'), ('core', 'ADR-001')])
        support.wb(self.core / API, b'\xff')
        for level in ('warning', 'off'):
            with self.subTest(level=level):
                support.set_config(self.root, codes={'T4': level})
                result = self.sliced(API)
                self.assert_obligations(result, [(None, 'ADR-002')])
                self.assertTrue(result['incomplete'])
                self.assertFalse(result['reproducible'])
                self.assertEqual(result['checks']['repos'][1]['state'], 'unavailable')
                self.assertIn('repos-incomplete', [note['code'] for note in result['notes']])
                self.assertEqual([(row['code'], row['target_repo']) for row in items(result, 'signals')],
                                 [('T4', 'core')] if level == 'warning' else [])

    def test_page_admission_does_not_change_external_queries_code_slices_or_map(self):
        self.write_paths(external=True)
        self.marker(API + '#request', 'core::' + API + '#request')
        self.assert_obligations(self.sliced(API + '#request'), [('core', 'ADR-001')])
        external = self.sliced('core::' + API + '#request')
        self.assertTrue(items(external, 'excerpt'))
        self.assert_obligations(external, [])
        self.assert_obligations(self.sliced('core::ADR-001'), [])
        self.assert_obligations(self.command('slice', 'src/other.py'), [])
        self.assertNotIn(('core', 'ADR-001'), keys(self.command('map')['rows']))

        self.marker(API + '#request', 'core::' + API + '#request', 'core::ADR-001')
        self.assert_obligations(self.sliced('core::' + API + '#request'), [('core', 'ADR-001')])
        code_only = self.assert_obligations(self.command('slice', 'src/other.py'), [('core', 'ADR-001')])
        self.assertNotIn('covers', code_only['core', 'ADR-001'])
        self.assertIn(('core', 'ADR-001'), keys(self.command('map')['rows']))
