"""Source passages for the explicit workflow relationships shown in a slice."""

from .checker.conventions import DECISION_HEADING, K_RESULT
from .checker.markdown_links import markdown_links
from .checker.marks import physical_lines
from .checker.model import resolve_target
from .checker.workflow_layout import is_final
from .search_match import visible_paragraphs
from .slice_index import HEADING, document_order


CRITERIA_HEADINGS = (
    'Acceptance criteria', 'Completion criteria', 'Критерии приёмки',
    'Критерий завершения', 'Критерий закрытия',
)


def _section_passages(page, titles):
    """Yield the source line and original Markdown of visible paragraphs in a section."""
    raw = physical_lines(page.text)
    names = {title.casefold() for title in titles}
    level = None
    for paragraph in visible_paragraphs(page):
        first, title = paragraph[0]
        heading = HEADING.match(raw[first - 1])
        if heading:
            depth = len(heading[1])
            if level is not None and depth <= level:
                break
            if level is None and title.casefold() in names:
                level = depth
        elif level is not None and not raw[first - 1].lstrip().startswith('|'):
            yield first, '\n'.join(raw[first - 1:paragraph[-1][0]])


def _quote(index, node, kind, passage):
    line, quote = passage
    repo = node.get('repo')
    project = index.indices[repo].pr if repo is not None else index.pr
    return {'kind': kind, 'target': node['target'], 'path': project.rel(node['page'].path),
            'line': line, 'quote': quote, 'status': node['status']}


def _refinement_quotes(index, node):
    quotes = []
    targets = index.refinements.get(node['target'], ())
    for target in sorted(targets, key=lambda item: document_order(item.rpartition('::')[2])):
        refinement = index.nodes[target]
        if refinement.get('status') != 'accepted':
            continue
        page = refinement['page']
        excerpt = next(_section_passages(page, (DECISION_HEADING,)), None)
        if excerpt is None:
            continue
        quotes.append(_quote(index, refinement, 'refinement', excerpt))
    return quotes


def result_field(page):
    result = None
    for key, line, value in page.header_fields():
        if key == K_RESULT:
            result = (line, value) if value.strip() else None
    return result


def _linked_tasks(index, page, result):
    seen = set()
    for link in markdown_links('- Result: ' + result, navigation_only=True):
        path, anchor = resolve_target(page, link.address, index.pr)
        target = index.page_ids.get(path, '')
        if not target.startswith(('ISS-', 'PLN-')) or target in seen:
            continue
        task = index.nodes[target]
        if task['kind'] != 'work':
            continue
        if anchor and index.pr.rel(path) + '#' + anchor not in index.anchors[path]:
            continue
        seen.add(target)
        yield task


def _discussion_quotes(index, node):
    page = node['page']
    discussion_result = result_field(page)
    if discussion_result is None:
        return []
    results, criteria = [], []
    for task in _linked_tasks(index, page, discussion_result[1]):
        prefix = task['target'].partition('-')[0].lower()
        if is_final(prefix, task['status']) and (result := result_field(task['page'])):
            results.append(_quote(index, task, 'task-result', result))
        criteria.extend(_quote(index, task, 'possible-criterion', passage)
                        for passage in _section_passages(task['page'], CRITERIA_HEADINGS))
    if not (results or criteria):
        return []
    return [_quote(index, node, 'discussion-result', discussion_result), *results, *criteria]


# @trace docs/ru/slice-output.md#evidence
def workflow_evidence(index, node):
    if node['kind'] == 'decision' and node.get('status') == 'accepted':
        return _refinement_quotes(index, node)
    if node['kind'] == 'work' and node['target'].startswith('DSC-'):
        return _discussion_quotes(index, node)
    return []
