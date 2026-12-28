"""Git identity and bounded name scans for members of a numbering group."""

from __future__ import annotations

from dataclasses import dataclass
import errno
import json
import os
from pathlib import Path
import stat
import subprocess
from typing import Iterable, Optional, Tuple

from lipi.i18n import tr
from .config import CONFIG_SCHEMA, DEFAULTS
from .conventions import CONFIG_NAME, HISTORY_DIR
from .model import feedback_dir, is_within
from .workflow_layout import (numbering_link, numbering_repository, numbering_status,
                              reserved_numbers)


class WorktreeError(Exception):
    pass


@dataclass(frozen=True)
class _Checkout:
    root: Path
    top: Path
    common: Path
    prefix: str

    @property
    def key(self):
        return self.common, self.prefix


def _git(root, *args, discover=False, optional=False):
    env = {name: value for name, value in os.environ.items() if not name.startswith('GIT_')}
    env.update(GIT_OPTIONAL_LOCKS='0', LC_ALL='C')
    try:
        result = subprocess.run(['git', '-C', str(root), *args], env=env, capture_output=True)
    except OSError as error:
        if discover and isinstance(error, FileNotFoundError):
            if not any(numbering_status(path / '.git') for path in (root, *root.parents)):
                return None
        raise WorktreeError(tr('worktree.member_git') % (root, error)) from error
    if result.returncode == 0:
        return result.stdout
    if optional and result.returncode == 1:
        return None
    if discover:
        if b'must be run in a work tree' in result.stderr:
            return None
        if b'not a git repository' in result.stderr:
            if not any(numbering_status(path / '.git') for path in (root, *root.parents)):
                return None
    detail = os.fsdecode(result.stderr).strip() or str(result.returncode)
    raise WorktreeError(tr('worktree.member_git') % (root, detail))


def _git_line(data):
    return os.fsdecode(data.removesuffix(b'\n').removesuffix(b'\r'))


def _checkout(root):
    options = ('--show-toplevel', '--git-common-dir', '--show-prefix')
    output = _git(root, 'rev-parse', *options, discover=True)
    if output is None:
        return None
    fields = output.removesuffix(b'\n').split(b'\n')
    if len(fields) != len(options):
        # Each result has a terminating LF; a checkout path can itself contain LF.
        fields = [_git(root, 'rev-parse', option) for option in options]
    top, common, prefix = map(_git_line, fields)
    top = Path(top)
    canonical = top / prefix
    try:
        if (not top.is_absolute() or '..' in Path(prefix).parts
                or not is_within(canonical, top) or not canonical.samefile(root)):
            raise WorktreeError(tr('worktree.member_identity') % root)
        return _Checkout(canonical, top, (canonical / common).resolve(strict=True), prefix)
    except (OSError, RuntimeError) as error:
        raise WorktreeError(tr('worktree.member_git') % (root, error)) from error


# @trace ADR-025
def identity(root: Path) -> Optional[Tuple[Path, str]]:
    """Return the physical Git common directory and Git's worktree-relative prefix."""
    checkout = _checkout(root)
    return checkout.key if checkout is not None else None


def _regular_file_bytes(path, info):
    """Check the opened inode before reading, using O_NOFOLLOW where available."""
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        found = os.fstat(stream.fileno())
        current = path.lstat()
        if (not stat.S_ISREG(found.st_mode) or numbering_link(current)
                or not os.path.samestat(info, found) or not os.path.samestat(current, found)):
            raise OSError(errno.EAGAIN, os.strerror(errno.EAGAIN), str(path))
        return stream.read()


def _registered(checkout):
    """A linked checkout must be the one named by its own Git admin directory."""
    marker = checkout.top / '.git'
    info = numbering_status(marker)
    if info is None or numbering_link(info):
        return False
    if stat.S_ISDIR(info.st_mode):
        return marker.resolve(strict=True) == checkout.common
    if not stat.S_ISREG(info.st_mode):
        return False
    admin = Path(_git_line(_git(checkout.top, 'rev-parse', '--absolute-git-dir'))).resolve(strict=True)
    if admin == checkout.common:
        # A gitfile alone can be copied. Separate metadata for the primary worktree
        # must also specify the worktree explicitly in the repository configuration.
        configured = _git(checkout.top, 'config', '--local', '--no-includes',
                          '--get', 'core.worktree', optional=True)
        if not configured:
            return False
        return Path(os.path.abspath(admin / _git_line(configured))) == checkout.top
    if admin.parent != checkout.common / 'worktrees':
        return False
    backlink = admin / 'gitdir'
    info = numbering_status(backlink)
    if info is None or numbering_link(info) or not stat.S_ISREG(info.st_mode):
        return False
    target = _git_line(_regular_file_bytes(backlink, info))
    return Path(os.path.abspath(admin / target)) == marker


def _verify_member(root, expected):
    if not root.is_absolute() or '..' in root.parts:
        raise WorktreeError(tr('worktree.member_identity') % root)
    try:
        for path in reversed((root, *root.parents)):
            info = numbering_status(path)
            if info is None:
                raise WorktreeError(tr('worktree.member_unavailable') % root)
            if numbering_link(info):
                raise WorktreeError(tr('worktree.member_identity') % root)
            if not stat.S_ISDIR(info.st_mode):
                raise WorktreeError(tr('worktree.member_unavailable') % root)
        checkout = _checkout(root)
        if checkout is None or checkout.key != expected or not _registered(checkout):
            raise WorktreeError(tr('worktree.member_identity') % root)
        if not os.path.samestat(info, checkout.root.lstat()):
            raise WorktreeError(tr('worktree.member_identity') % root)
        return checkout.root, info
    except (OSError, RuntimeError) as error:
        raise WorktreeError(tr('worktree.member_git') % (root, error)) from error


def _member_config(path):
    try:
        info = numbering_status(path)
        if info is None or numbering_link(info) or not stat.S_ISREG(info.st_mode):
            raise WorktreeError(tr('worktree.member_config_path') % path)
        data = json.loads(_regular_file_bytes(path, info).decode('utf-8'))
    except (OSError, ValueError, RecursionError) as error:
        raise WorktreeError(tr('worktree.member_config') % (path, error)) from error
    if not isinstance(data, dict):
        raise WorktreeError(tr('worktree.member_config') % (path, tr('checker.config.object_required')))
    return data


def _directory_setting(root, key, value):
    if (CONFIG_SCHEMA[key](value) is not None
            or (isinstance(value, str) and '\x00' in value)):
        raise WorktreeError(tr('worktree.member_setting') % (root / CONFIG_NAME, key))
    return Path(os.path.abspath(root / value)) if value else None


def verify_directory(root, path):
    if not is_within(path, root):
        raise WorktreeError(tr('worktree.member_path') % path)
    here = root
    for component in path.relative_to(root).parts:
        here /= component
        if component.lower() == '.git':
            raise WorktreeError(tr('worktree.member_path') % here)
        info = numbering_status(here)
        if info is None:
            return
        if numbering_link(info) or not stat.S_ISDIR(info.st_mode) or numbering_repository(here):
            raise WorktreeError(tr('worktree.member_path') % here)


@dataclass(frozen=True)
class _NumberingPaths:
    root: Path
    wf: Optional[Path]
    decisions: Optional[Path]


# @trace ADR-025
def member_numbers(root: Path, expected: Tuple[Path, str], prefixes: Iterable[str]) -> dict[str, int]:
    """Verify a saved member and reserve numbers using only its settings and names."""
    root, info = _verify_member(root, expected)
    data = _member_config(root / CONFIG_NAME)
    workflow = _directory_setting(root, 'workflow', data.get('workflow', DEFAULTS['workflow']))
    decisions = (_directory_setting(root, 'decisions', data['decisions']) if 'decisions' in data
                 else workflow / 'adr' if workflow is not None else None)
    try:
        paths = (workflow, decisions, root / HISTORY_DIR, feedback_dir(root))
        for directory in dict.fromkeys(path for path in paths if path is not None):
            verify_directory(root, directory)
        view = _NumberingPaths(root, workflow, decisions)
        maxima = {prefix: max(reserved_numbers(view, prefix, strict=True), default=0)
                  for prefix in prefixes}
        if not os.path.samestat(info, root.lstat()):
            raise WorktreeError(tr('worktree.member_identity') % root)
        return maxima
    except (OSError, UnicodeError) as error:
        raise WorktreeError(tr('worktree.member_scan') % (root, error)) from error
