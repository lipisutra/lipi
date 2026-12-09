"""Refinement quotes follow direct workflow links and retain source addresses."""

import json
import tempfile
import unittest
from pathlib import Path

from tests import support

from lipi.checker.config import load_config
from lipi.checker.model import Project
from lipi.repo_index import RepoIndex
from lipi.slice_index import SliceIndex
from lipi.slice_evidence import workflow_evidence


class RefinementQuotes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='lipi-slice-refinement-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'local'

    @staticmethod
    def decision(root, number, body, *, header='', status='accepted'):
        path = 'decisions/adr-%03d-example.md' % number
        metadata = f'# ADR-{number:03d}\n\n- Status: {status}\n'
        if header:
            metadata += header + '\n'
        support.w(root / path, metadata + '\n' + body + '\n')
        return path

    @staticmethod
    def refines(number):
        return '- Refines: [ADR-%03d](adr-%03d-example.md)' % (number, number)

    @staticmethod
    def project(root, **config):
        support.w(root / 'lipi.json', json.dumps(dict(workflow=None, decisions='decisions', **config)))
        return Project(root, load_config(root, None))

    # @trace docs/ru/slice-output.md#evidence
    def test_quotes_only_direct_accepted_refinement_with_a_decision_passage(self):
        project = self.project(self.root)
        self.decision(self.root, 1, '## Decision\n\nThe base rule.')
        quote = '- Use the `explicit` rule.\n  Retain its indentation.'
        path = self.decision(self.root, 2,
                             '## Context\n\nContext to omit.\n\n'
                             '```md\n## Decision\n\nExample to omit.\n```\n\n'
                             '## Decision <a id="decision"></a>\n\n' + quote + '\n'
                             '- Second item to omit.\n\n## Consequences\n\nOutcome to omit.',
                             header='\n'.join([self.refines(1)] * 2))
        for number, status in enumerate(('proposed', 'superseded', 'rejected'), 3):
            self.decision(self.root, number, '## Decision\n\nInactive rule.',
                          header=self.refines(1), status=status)
        self.decision(self.root, 6, '## Decision\n\nIndirect rule.', header=self.refines(2))
        self.decision(self.root, 7, '## Decision\n\n[Ordinary link](adr-001-example.md).')
        self.decision(self.root, 8, '## Decision\n\n' + self.refines(1))
        self.decision(self.root, 9, '## Decision\n\n## Consequences\n\nNo decision body.',
                      header=self.refines(1))
        self.decision(self.root, 10, '## Decision\n\nAn accepted child of a proposed decision.',
                      header=self.refines(3))

        index = SliceIndex(project)
        source = (self.root / path).read_text(encoding='utf-8')
        self.assertEqual(workflow_evidence(index, index.nodes['ADR-001']), [
            {'kind': 'refinement', 'target': 'ADR-002', 'path': path,
             'line': source.splitlines().index(quote.splitlines()[0]) + 1,
             'quote': quote, 'status': 'accepted'},
        ])
        self.assertEqual(workflow_evidence(index, index.nodes['ADR-003']), [])

    # @trace docs/ru/slice-output.md#evidence
    def test_neighbor_refinement_retains_qualified_target_and_repo_relative_path(self):
        neighbor = self.root.parent / 'neighbor'
        self.project(neighbor)
        self.decision(neighbor, 1, '## Decision\n\nThe base rule.')
        path = self.decision(neighbor, 2, '## Decision\n\nThe refinement.',
                             header=self.refines(1))
        project = self.project(self.root, repos={'neighbor': {'path': '../neighbor',
                                                              'read': ['decisions']}})
        index = RepoIndex(project)

        base, error = index.resolve('neighbor::ADR-001')
        self.assertIsNone(error)
        self.assertEqual(workflow_evidence(index, base), [
            {'kind': 'refinement', 'target': 'neighbor::ADR-002', 'path': path,
             'line': 8, 'quote': 'The refinement.', 'status': 'accepted'},
        ])
