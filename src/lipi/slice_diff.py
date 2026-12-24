"""Read-only Git changes and their explicit links in the current slice index."""

import os
import re
import subprocess
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from .i18n import tr
from .checker.conventions import MAX_CODE_FILE
from .checker.marks import physical_lines, trace_groups
from .checker.model import Page, is_within
from .checker.targets import decision_path_id, target_excluded
from .slice_diff_sections import local_section_address, section_changes

HUNK = re.compile(rb'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@', re.M)
REGULAR_MODES = (b'100644', b'100755')


def _git(root, *args, data=None):
    try:
        result = subprocess.run(['git', '-C', str(root), *args],
                                input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=dict(os.environ, GIT_OPTIONAL_LOCKS='0'))
    except OSError as error:
        raise ValueError(tr('slice.git.unavailable') % error) from error
    if result.returncode:
        raise ValueError('Git: %s' % result.stderr.decode('utf-8', 'replace').strip())
    return result.stdout


def _raw_records(raw):
    """Read --raw records and optional --numstat paths without unquoting names."""
    if not raw:
        return [], set()
    fields, pos = raw.removesuffix(b'\0').split(b'\0'), 0
    records = []
    while pos < len(fields) and fields[pos].startswith(b':'):
        header = fields[pos].split()
        if len(header) != 5:
            raise ValueError(tr('slice.git.invalid_header'))
        old_mode, new_mode, old_oid, new_oid, status = header
        if status.startswith(b'U'):
            raise ValueError(tr('slice.git.conflict'))
        pos += 1
        old_path = new_path = os.fsdecode(fields[pos])
        pos += 1
        if status[:1] in (b'R', b'C'):
            new_path = os.fsdecode(fields[pos])
            pos += 1
        records.append((old_path, new_path, old_mode[1:], new_mode, old_oid, new_oid, status))

    # With --ignore-cr-at-eol, --raw can still list EOL-only files. The
    # --numstat -z entries that follow identify the paths with patches.
    patch_paths = set()
    while pos < len(fields):
        stat = fields[pos].split(b'\t', 2)
        if len(stat) != 3:
            raise ValueError(tr('slice.git.invalid_header'))
        name = stat[2]
        pos += 1
        if not name:  # rename: empty field, old name, new name
            name = fields[pos + 1]
            pos += 2
        patch_paths.add(os.fsdecode(name))
    return records, patch_paths


def _records(data):
    # Git 2.56 can emit just the NUL separator when all edits were ignored.
    if data in (b'', b'\0'):
        return []
    raw, separator, patch = data.partition(b'\0\0')
    if not separator:
        raise ValueError(tr('slice.git.incomplete_diff'))
    records = []
    changes, patch_paths = _raw_records(raw)
    for old_path, new_path, old_mode, new_mode, old_oid, new_oid, status in changes:
        if new_path not in patch_paths:
            continue
        if status == b'T':
            # Git emits separate patches for the old and new entry.
            records.append((old_path, old_path, old_mode, b'000000', old_oid, b'0'))
            records.append((new_path, new_path, b'000000', new_mode, b'0', new_oid))
        else:
            records.append((old_path, new_path, old_mode, new_mode, old_oid, new_oid))
    patches = re.split(rb'^diff --git ', patch, flags=re.M)[1:]
    if len(records) != len(patches):
        raise ValueError(tr('slice.git.inconsistent_diff'))
    return list(zip(records, patches))


def _code_path(pr, relative):
    path = Path(relative)
    if path.is_absolute() or '..' in path.parts or path.suffix.lower() == '.md':
        return False
    absolute = pr.root / path
    if (pr.skip_dirs.excludes(absolute) or pr.sources.local.is_archived(absolute)
            or pr.in_connected_repo(absolute)):
        return False
    # Use configured paths even if the last file in a directory was deleted.
    directories = [pr.docs, pr.wf, pr.decisions]
    directories += [pr.lexical_path(pr.cfg[key]) for key in ('docs', 'workflow', 'decisions')
                    if pr.cfg.get(key)]
    return not any(directory and directory != pr.root and
                   (absolute == directory or directory in absolute.parents)
                   for directory in directories)


def _text(data, *, markdown=False):
    if (not markdown and len(data) > MAX_CODE_FILE) or b'\0' in data:
        return None
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        return None
    if markdown:
        return text.replace('\r\n', '\n')
    return physical_lines(text)


def _snapshot(pr, path, oid, mode, working=False, *, markdown=False):
    if mode == b'000000':
        return []
    if mode not in REGULAR_MODES:
        return None
    if working:
        source = pr.file_path(path)
        if source != pr.root / path:
            return None
        try:
            if source.is_symlink() or (not markdown and source.stat().st_size > MAX_CODE_FILE):
                return None
            data = source.read_bytes()
        except OSError as error:
            raise ValueError(tr('slice.git.read') % (path, error)) from error
    else:
        blob = oid.decode('ascii')
        if not markdown and int(_git(pr.root, 'cat-file', '-s', blob)) > MAX_CODE_FILE:
            return None
        data = _git(pr.root, 'cat-file', 'blob', blob)
    return _text(data, markdown=markdown)


def _document_allowed(pr, path):
    return not target_excluded(pr, path) and not pr.sources.local.is_archived(path)


def _document_snapshot(pr, relative, oid, mode, working=False):
    if mode not in REGULAR_MODES or Path(relative).suffix.lower() != '.md':
        return None, None
    if not _document_allowed(pr, pr.lexical_path(relative)):
        return None, None
    text = _snapshot(pr, relative, oid, mode, working=working, markdown=True)
    if text is None:
        return None, None
    return relative, Page(pr.root / relative, text)


def _collect_documents(pr, result, record, hunks, staged):
    old_path, new_path, old_mode, new_mode, old_oid, new_oid = record
    old, before = _document_snapshot(pr, old_path, old_oid, old_mode)
    new, after = _document_snapshot(pr, new_path, new_oid, new_mode, working=not staged)
    if old is None and new is None:
        return {}, {}
    sections, outside, old_anchors, new_anchors = section_changes(old, before, new, after, hunks)
    if staged and new is not None:
        result.setdefault('staged_pages', {})[new] = after
    result.setdefault('sections', {}).update(sections)
    result['unanchored'] = result.get('unanchored', 0) + outside
    paths = result.setdefault('document_paths', set())
    paths.update(path for path in (old, new) if path is not None)
    return (
        {old: old_anchors} if old is not None else {},
        {new: new_anchors} if new is not None else {},
    )


def _indexed_pages(pr, paths):
    """Batch-read selected Markdown files outside the patch from index stage 0."""
    if not paths:
        return
    entries = []
    raw = _git(pr.root, 'ls-files', '--stage', '-z', '--', ':(icase,glob)**/*.md')
    for row in raw.split(b'\0'):
        fields, _, name = row.partition(b'\t')
        path = os.fsdecode(name)
        if path not in paths:
            continue
        mode, oid, stage = fields.split()
        if stage == b'0' and mode in REGULAR_MODES and _document_allowed(pr, pr.root / path):
            entries.append((path, oid))
    if not entries:
        return
    # Use object IDs, so even a filename containing LF cannot split a request.
    request = b''.join(oid + b'\n' for _, oid in entries)
    blobs = BytesIO(_git(pr.root, 'cat-file', '--batch', data=request))
    for path, oid in entries:
        header = blobs.readline().split()
        if len(header) != 3 or header[:2] != [oid, b'blob']:
            raise ValueError(tr('slice.git.incomplete_diff'))
        data = blobs.read(int(header[2]))
        if blobs.read(1) != b'\n':
            raise ValueError(tr('slice.git.incomplete_diff'))
        text = _text(data, markdown=True)
        if text is not None:
            yield path, Page(pr.root / path, text)


# @trace docs/ru/slice-diff.md#selection
def staged_cover_sources(index, diff, targets, *, paths=()):
    """Use full index pages for local covers, including anchors lost in the editor."""
    pages = diff.setdefault('staged_pages', {})
    sources, paths = {}, set(paths)
    for aid in targets:
        node = index.nodes.get(aid)
        if node is None:
            continue
        if node.get('repo') is not None:
            sources[aid] = node
        else:
            paths.add(index.pr.rel(node['page'].path))
    pages.update(_indexed_pages(index.pr, paths - pages.keys()))
    for path, page in pages.items():
        page_id = index.page_ids.get(page.path)
        if page_id in targets:
            sources[page_id] = dict(index.nodes[page_id], page=page)
        duplicates = {anchor for _, anchor in page.dup}
        for line, anchor in page.anchor_order:
            aid = path + '#' + anchor
            if aid in targets and anchor not in duplicates:
                sources[aid] = {'kind': 'section', 'page': page, 'line': line}
    return sources


def _snapshot_mark(index, document_paths, snapshot):
    @lru_cache(maxsize=None)
    def resolve(token):
        parts = local_section_address(index.pr, token)
        if parts is not None and parts[0] in document_paths:
            path, anchor = parts
            return '#'.join(parts) if anchor in snapshot.get(path, ()) else None
        return index.mark(token)

    return resolve


def _decision_files(pr, directory, *, revision, staged):
    if not staged and revision is None:
        yield from (path for path in pr.walk_md(directory, exclusions=pr.target_skip_dirs)
                    if pr.file_path(path) == path)
        return
    pathspec = ':(literal)' + pr.rel(directory)
    args = ['ls-files', '--stage', '-z'] if staged else ['ls-tree', '-r', '-z', revision]
    for row in _git(pr.root, *args, '--', pathspec).split(b'\0'):
        fields, _, name = row.partition(b'\t')
        if fields.partition(b' ')[0] in REGULAR_MODES and (not staged or fields.endswith(b' 0')):
            yield pr.root / os.fsdecode(name)


def _changed_decisions(pr, changed_paths, *, revision=None, staged=False):
    workflow = pr.cfg.get('workflow')
    configured = pr.cfg.get('decisions', Path(workflow) / 'adr' if workflow else None)
    if not changed_paths or configured is None:
        return set()
    directory = pr.lexical_path(configured)
    if not is_within(directory, pr.root):
        return set()
    changed = {identifier: pr.root / relative for relative in changed_paths
               if (identifier := decision_path_id(directory, pr.root / relative)) is not None}
    if not changed:
        return set()
    candidates = {}
    for path in _decision_files(pr, directory, revision=revision, staged=staged):
        identifier = decision_path_id(directory, path)
        if identifier in changed and _document_allowed(pr, path):
            candidates.setdefault(identifier, set()).add(path)
    return {identifier for identifier, path in changed.items()
            if candidates.get(identifier) == {path}}


def _code_snapshot(old_path, new_path, before, after, hunks):
    return {'old_path': old_path, 'new_path': new_path,
            'before': before, 'after': after, 'hunks': hunks}


def _staged_worktree(pr, staged_paths, snapshots):
    """Keep the unchanged index version of a file with worktree-only edits."""
    untracked = _git(pr.root, 'ls-files', '--others', '--exclude-standard', '-z', '--', '.')
    dirty_paths = {os.fsdecode(path) for path in untracked.split(b'\0') if path}
    raw = _git(pr.root, 'diff', '--raw', '-z', '--no-abbrev', '--no-renames', '--relative', '--')
    changes, _ = _raw_records(raw)
    for path, _, mode, _, oid, _, _ in changes:
        dirty_paths.add(path)
        if path in staged_paths or mode not in REGULAR_MODES or not _code_path(pr, path):
            continue
        rows = _snapshot(pr, path, oid, mode)
        if rows is not None:
            snapshots.append(_code_snapshot(path, path, rows, rows, []))
    return dirty_paths


def _touched(groups, start, count):
    if not count:
        return [], 0
    end = start + count - 1
    touched = [group for group in groups if group['start'] <= end and group['region_end'] >= start]
    # Unresolved markers break ownership just like resolved marker boundaries.
    # Consecutive unresolved regions are one continuous unmarked interval.
    marked = [(max(start, group['start']), min(end, group['region_end']))
              for group in touched if group['targets']]
    cursor, unmarked = start, 0
    for first, last in marked:
        if first > cursor:
            unmarked += 1
        cursor = last + 1
    return touched, unmarked + int(cursor <= end)


def _hunks(patch):
    return [tuple(int(value) if value is not None else 1 for value in match.groups())
            for match in HUNK.finditer(patch)]


def _unchanged(rows, hunks):
    """Exact unchanged intervals from Git; repeated lines cannot steal ownership."""
    blocks, old_cursor, new_cursor = [], 0, 0
    for old, removed, new, added in hunks:
        old_start = old - int(removed > 0)
        new_start = new - int(added > 0)
        length = old_start - old_cursor
        if length > 0:
            blocks.append((old_cursor, new_cursor, length))
        old_cursor, new_cursor = old_start + removed, new_start + added
    if old_cursor < len(rows):
        blocks.append((old_cursor, new_cursor, len(rows) - old_cursor))
    return blocks


def _mapped_groups(groups, blocks, destination):
    found = {}
    for group in groups:
        for old, new, length in blocks:
            first = max(old, group['start'] - 1)
            last = min(old + length, group['region_end'])
            if first >= last:
                continue
            first_line, last_line = new + first - old + 1, new + last - old
            for owner in destination:
                if owner['start'] <= last_line and owner['region_end'] >= first_line:
                    found[owner['start']] = owner
    return found


def _current_places(index, path, rows, groups, staged):
    """Translate staged regions through exact index-to-working-tree hunks."""
    if not groups or not index.by_file.get(path):
        return set()
    if not staged:
        return {(path, group['start']) for group in groups if group['targets']}
    working = index.pr.file_path(path)
    if working != index.pr.root / path:
        return set()
    try:
        current = _text(working.read_bytes())
    except OSError:
        return set()
    if current is None:
        return set()
    patch = _git(index.pr.root, 'diff', '-U0', '--inter-hunk-context=0', '--ignore-cr-at-eol',
                 '--no-color', '--no-ext-diff', '--no-textconv', '--no-renames',
                 '--relative', '--', ':(literal)' + path)
    mapped = _mapped_groups(groups, _unchanged(rows, _hunks(patch)), trace_groups(current, index.mark))
    return {(path, group['start']) for group in mapped.values() if group['targets']}


# @trace docs/ru/slice-diff.md#selection
def collect_diff(index, base=None, staged=False):
    """Collect seeds and changed declarations without checks or Git writes.

    Each zero-context hunk contributes max(old_unmarked, new_unmarked), where
    each side counts continuous changed intervals without a resolvable marker.
    A replacement therefore does not count the same unmarked place twice.
    Markers on changed Markdown pages resolve against the corresponding Git
    snapshot. Other targets still resolve against the current slice index.
    """
    if staged == (base is not None):
        raise ValueError(tr('slice.arguments.diff'))
    root = index.pr.root
    if _git(root, 'rev-parse', '--is-inside-work-tree').strip() != b'true':
        raise ValueError(tr('slice.git.worktree'))
    revision = []
    if not staged:
        if not isinstance(base, str) or not base or base.startswith('-') or '\0' in base:
            raise ValueError(tr('slice.git.base'))
        revision = [_git(root, 'rev-parse', '--verify', '--end-of-options',
                         base + '^{commit}').decode('ascii').strip()]
    arguments = ['diff', '--raw', '--numstat', '-z', '--patch', '--no-abbrev', '--full-index',
                 '--ignore-cr-at-eol',
                 '-U0', '--inter-hunk-context=0', '--no-color', '--no-ext-diff',
                 '--no-textconv', '--find-renames', '--relative']
    arguments += ['--cached'] if staged else revision
    patches = _records(_git(root, *arguments, '--'))
    records = [(record, patch, _hunks(patch)) for record, patch in patches]
    result = {'seeds': set(), 'changed': set(), 'unmarked': 0, 'files': 0}
    old_documents, new_documents = {}, {}
    for record, _, hunks in records:
        if hunks and any(path.lower().endswith('.md') for path in record[:2]):
            old, new = _collect_documents(index.pr, result, record, hunks, staged)
            old_documents.update(old)
            new_documents.update(new)
    old_mark = new_mark = index.mark
    snapshots = None
    if 'document_paths' in result:
        old_mark = _snapshot_mark(index, result['document_paths'], old_documents)
        new_mark = _snapshot_mark(index, result['document_paths'], new_documents)
        result['decisions'] = _changed_decisions(
            index.pr, old_documents, revision='HEAD' if staged else revision[0])
        result['decisions'].update(_changed_decisions(index.pr, new_documents, staged=staged))
        snapshots = result['code_snapshots'] = []
        if staged:
            staged_paths = {path for record, _, _ in records for path in record[:2]}
            result['worktree_only_paths'] = _staged_worktree(index.pr, staged_paths, snapshots)
    for record, patch, hunks in records:
        old_path, path, old_mode, new_mode, old_oid, new_oid = record
        old_code, new_code = _code_path(index.pr, old_path), _code_path(index.pr, path)
        if not old_code and not new_code:
            continue
        before = _snapshot(index.pr, old_path, old_oid, old_mode) if old_code else []
        after = _snapshot(index.pr, path, new_oid, new_mode, working=not staged) if new_code else []
        binary_patch = b'Binary files ' in patch
        if snapshots is not None:
            old = old_path if old_code and old_mode in REGULAR_MODES and before is not None else None
            new = path if new_code and new_mode in REGULAR_MODES and after is not None else None
            if (old or new) and (hunks or not binary_patch or old is None or new is None):
                snapshots.append(_code_snapshot(old, new, before or [], after or [], hunks))
        # Counters keep their existing scope when either snapshot is excluded.
        if before is None or after is None or binary_patch:
            continue
        result['files'] += 1
        old_groups, new_groups = trace_groups(before, old_mark), trace_groups(after, new_mark)
        old_touched, new_touched = {}, {}
        for old, removed, new, added in hunks:
            left, left_unmarked = _touched(old_groups, old, removed) if old_code else ([], 0)
            right, right_unmarked = _touched(new_groups, new, added) if new_code else ([], 0)
            result['unmarked'] += max(left_unmarked, right_unmarked)
            old_touched.update((group['start'], group) for group in left)
            new_touched.update((group['start'], group) for group in right)
            for group in left + right:
                result['seeds'].update(group['targets'])
        new_touched.update(_mapped_groups(old_touched.values(),
                                          _unchanged(before, hunks), new_groups))
        if staged and snapshots is None:
            changed_index = {(path, line) for line, group in new_touched.items() if group['targets']}
            if changed_index:
                result.setdefault('changed_index', set()).update(changed_index)
        result['changed'].update(_current_places(index, path, after, new_touched.values(), staged))
    return result
