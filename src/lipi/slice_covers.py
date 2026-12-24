"""Resolve explicit covers for one slice, without extending the trace index."""

from functools import lru_cache

from .checker.conventions import RE_COVERS
from .checker.model import anchor_region, line_of
from .checker.targets import _external_path_kind, document_path_kind, normalize_work_id
from .repo_index import qualify, split_id
from .slice_diff_sections import local_section_address


def _tokens(node):
    page = node['page']
    region = (set(anchor_region(page, node['line']))
              if node['kind'] == 'section' else None)
    for match in RE_COVERS.finditer(page.masked):
        line = line_of(page.masked, match.start())
        if region is None or line in region:
            for token in map(str.strip, match[1].split(',')):
                if token:
                    yield line, token


def _step(index, node, line, address):
    repo = node.get('repo')
    owner = index.pr.sources.get(repo).project
    target_repo, target = split_id(address)
    step = {'path': owner.rel(node['page'].path), 'line': line, 'target': target}
    if hasattr(index, 'sources'):
        step.update(repo=repo, target_repo=target_repo)
    return step


def path_order(steps):
    return len(steps), tuple((s.get('repo') or '', s['path'], s['line'],
                              s.get('target_repo') or '', s['target']) for s in steps)


# @trace docs/ru/slice-diff.md#selection
def _indexed_sections(index, staged, tokens):
    """Batch the second step independently of the editor's anchors."""
    from .slice_diff import staged_cover_sources
    sections = {}
    for token in tokens:
        address = local_section_address(index.pr, token)
        if address:
            path, anchor = address
            sections[token] = (path, path + '#' + anchor)
    if not sections:
        return {}
    nodes = staged_cover_sources(index, staged, {aid for _, aid in sections.values()},
                                 paths={path for path, _ in sections.values()})
    return {token: (aid, nodes[aid]) for token, (_, aid) in sections.items() if aid in nodes}


# @trace docs/ru/slice-covers.md#paths,ADR-023
def _section_decisions(index, section, *, staged):
    """One hop inside documentation, or the unique ADR owning this anchor."""
    path = section['page'].path
    repo = section.get('repo')
    source = index.pr.sources.get(repo)
    if repo is not None and (not source.has_config or 'decisions' not in source.read):
        return
    owner = index.page_ids.get(path)
    if owner and index.nodes[owner]['kind'] == 'decision':
        yield owner, []
        return
    if staged and repo is None:
        # The editor may have removed an entire directory still in the index.
        workflow = index.pr.cfg.get('workflow')
        kind = document_path_kind(source, path,
                                  workflow=index.pr.lexical_path(workflow) if workflow else None,
                                  decisions=source.declared_decisions, bases=source.declared_page_roots)
    else:
        kind = _external_path_kind(source, path)
    if kind != 'docs':
        return
    for line, token in _tokens(section):
        # Only bare IDs owned by this same repository can continue the path.
        if '::' in token:
            continue
        did = normalize_work_id(token)
        if did and did.startswith('ADR-'):
            decision = qualify(repo, did)
            if decision in index.nodes:
                yield decision, [_step(index, section, line, decision)]


def _first_target(index, repo, token, sections):
    if repo is not None:
        # The neighbor's own covers can report T3 even without a local trace.
        if '::' in token:
            return None
        did = normalize_work_id(token)
        if not did or not did.startswith('ADR-'):
            return None
        target = qualify(repo, did)
        if target not in index.nodes:
            return None
    elif sections is not None and '#' in token and '::' not in token:
        # A missing indexed anchor must never fall back to the working tree.
        return sections.get(token)
    else:
        target = index.mark(token)
        if target is None:
            return None
    return target, index.nodes[target]


# @trace docs/ru/slice-covers.md#paths,ADR-023
def cover_paths(index, sources, staged=None):
    """Yield (via, canonical target ID, steps) only for the selected origins."""
    tokens = [(origin, line, token) for origin, node in sources.items()
              for line, token in _tokens(node)]
    sections = None
    if staged is not None:
        local = {token for origin, _, token in tokens if sources[origin].get('repo') is None}
        sections = _indexed_sections(index, staged, local)

    @lru_cache(maxsize=None)
    def resolve(repo, token):
        return _first_target(index, repo, token, sections)

    for origin, line, token in tokens:
        node = sources[origin]
        result = resolve(node.get('repo'), token)
        if result is None:
            continue
        target, destination = result
        step = _step(index, node, line, target)
        if destination['kind'] == 'section':
            for decision, suffix in _section_decisions(index, destination, staged=staged is not None):
                yield origin, decision, [step, *suffix]
        else:
            yield origin, target, [step]
