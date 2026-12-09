"""Discussion evidence comes from explicit Result links and addressed task passages."""

import tempfile
import unittest
from pathlib import Path

from tests import support

from lipi.checker.config import load_config
from lipi.checker.model import Project
from lipi.slice_evidence import workflow_evidence
from lipi.slice_index import SliceIndex


class DiscussionQuotes(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='lipi-discussion-')
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        support.w(self.root / 'lipi.json', '{"workflow": "workflow"}\n')

    def write(self, path, content):
        support.w(self.root / path, '# Record\n\n' + content)

    def evidence(self):
        index = SliceIndex(Project(self.root, load_config(self.root, None)))
        return workflow_evidence(index, index.nodes['DSC-001'])

    # @trace docs/ru/slice-output.md#evidence
    def test_closed_discussion_with_only_a_body_link_has_no_task_evidence(self):
        self.write('workflow/discussion/2026/dsc-001-proposals.md',
                   '- Status: closed\n- Result: Reviewed both proposals.\n\n'
                   '## Alternatives\n\n[Related work](../../issue/2026/iss-001-change.md).\n')
        self.write('workflow/issue/2026/iss-001-change.md',
                   '- Status: closed\n- Result: Wrote the report.\n\n'
                   '## Acceptance criteria\n\n- Keep the report in the archive.\n')
        self.assertEqual(self.evidence(), [])

    # @trace docs/ru/slice-output.md#evidence
    def test_only_navigation_links_in_the_header_result_supply_evidence(self):
        discussion = 'workflow/discussion/2026/dsc-001-proposals.md'
        issue = 'workflow/issue/2026/iss-001-change.md'
        other = '../../issue/2026/iss-002-other.md'
        result = ('Recorded [first item](\n  ../../issue/2026/iss-001-change.md).\n'
                  f'  ISS-002 `[{other}]({other})` ![image]({other}) <!-- [comment]({other}) -->\n'
                  f'  [unused]: {other}')
        self.write(discussion, '- Status: closed\n'
                   f'- Result: {result}\n- Other: [another heading field]({other})\n\n'
                   f'## Follow-up\n\n- Result: [an item in the body]({other})\n')
        self.write(issue, '- Status: closed\n- Result: Updated the display.  \n'
                   '  Kept the existing layout.\n\n## Acceptance criteria\n\n'
                   '- Display the original wording.\n  Keep its address beside it.\n'
                   '- Display the new wording.\n\n## Notes\n\n- Outside the criteria.\n')
        self.write('workflow/issue/2026/iss-002-other.md',
                   '- Status: closed\n- Result: Unrelated.\n')
        self.assertEqual(
            [(e['kind'], e['target'], e['path'], e['line'], e['quote']) for e in self.evidence()],
            [('discussion-result', 'DSC-001', discussion, 4, result),
             ('task-result', 'ISS-001', issue, 4, 'Updated the display.  \n  Kept the existing layout.'),
             ('possible-criterion', 'ISS-001', issue, 9,
              '- Display the original wording.\n  Keep its address beside it.'),
             ('possible-criterion', 'ISS-001', issue, 11, '- Display the new wording.')])

    # @trace docs/ru/slice-output.md#evidence
    def test_open_task_criterion_keeps_its_status_and_task_address(self):
        plan = 'workflow/plan/2026/pln-001-change.md'
        self.write('workflow/discussion/2026/dsc-001-proposals.md', '- Status: closed\n'
                   '- Result: Follow [the plan](../../plan/2026/pln-001-change.md#done).\n')
        self.write(plan, '- Status: in progress\n- Result: Retained from a prior closing.\n\n'
                   '## Completion criteria <a id="done"></a>\n\nKeep the address.\n')
        evidence = self.evidence()
        self.assertEqual([entry['kind'] for entry in evidence], ['discussion-result', 'possible-criterion'])
        self.assertEqual(evidence[1], {'kind': 'possible-criterion', 'target': 'PLN-001',
                                      'status': 'in progress', 'path': plan, 'line': 8,
                                      'quote': 'Keep the address.'})
