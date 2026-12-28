"""Local document numbering for explicitly connected Git worktrees (ADR-025)."""
import errno
import hashlib
import json
import os
from pathlib import Path
import shlex
import stat
import sys
import tempfile
import time
from contextlib import contextmanager

from .checker.conventions import TYPES
from .checker.workflow import next_number
from .checker.workflow_layout import numbering_link
from .checker.worktree_members import WorktreeError, identity, member_numbers, verify_directory
from .i18n import tr


def _exists(path, *, directory=False):
    """Missing is normal before opt-in. Never follow a pointer to external state."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    safe = stat.S_ISDIR(info.st_mode) if directory else (
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    if not safe or numbering_link(info):
        raise WorktreeError(tr("worktree.unsafe") % path)
    return True


def _try_lock(fd):
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def _lock(path, timeout=10):
    """Lock a stable file descriptor, never the JSON inode replaced on each write."""
    _exists(path)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                _try_lock(fd)
                break
            except OSError as exc:
                if exc.errno not in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise WorktreeError(tr("worktree.locked") % path) from exc
                time.sleep(0.05)
        yield fd
    finally:
        os.close(fd)


def _unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _same(left, right):
    if left == right:
        return True
    try:
        return left.samefile(right)
    except OSError:
        return False


# @trace ADR-025
class Registry:
    def __init__(self, key):
        self.key = key
        common, project = key
        name = hashlib.sha256(os.fsencode(project)).hexdigest()
        self.path = common / "lipi" / (name + ".json")
        self.lock = self.path.with_suffix(".lock")
        self.members = []
        self.maxima = dict.fromkeys(TYPES, 0)

    def exists(self):
        if not _exists(self.path.parent, directory=True):
            return False
        # An interrupted first connect can leave only an empty lock file.
        # Once initialized, a missing registry must stop allocation instead.
        return _exists(self.path) or (_exists(self.lock) and self.lock.stat().st_size > 0)

    def load(self):
        try:
            if not _exists(self.path):
                raise ValueError
            data = json.loads(self.path.read_bytes(), object_pairs_hook=_unique_keys)
            if (not isinstance(data, dict) or set(data) != {'schema', 'project', 'members', 'maxima'}
                    or type(data['schema']) is not int or data['schema'] != 1
                    or data['project'] != self.key[1]):
                raise ValueError
            members, maxima = data['members'], data['maxima']
            if (not isinstance(members, list)
                    or any(not isinstance(p, str) or '\0' in p or not Path(p).is_absolute()
                           or os.path.normpath(p) != p for p in members)
                    or len(set(members)) != len(members)
                    or not isinstance(maxima, dict) or set(maxima) != set(TYPES)
                    or any(type(n) is not int or n < 0 for n in maxima.values())):
                raise ValueError
        except (ValueError, RecursionError) as exc:
            raise WorktreeError(tr('worktree.bad_registry') % self.path) from exc
        self.members = list(map(Path, members))
        self.maxima = maxima

    def save(self):
        data = dict(schema=1, project=self.key[1], members=list(map(str, self.members)),
                    maxima=self.maxima)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
                temp = Path(stream.name)
                stream.write((json.dumps(data, sort_keys=True, indent=2) + '\n').encode())
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def has(self, root):
        return any(_same(p, root) for p in self.members)

    def scan(self, prefixes, *, add=()):
        previous = len(self.members)
        for path in add:
            if not self.has(path):
                self.members.append(path)
        for index, path in enumerate(self.members):
            try:
                numbers = member_numbers(path, self.key, prefixes)
            except WorktreeError as exc:
                if index >= previous:
                    raise
                raise WorktreeError(tr('worktree.missing') % (exc, shlex.quote(str(path)))) from exc
            for kind, number in numbers.items():
                self.maxima[kind] = max(self.maxima[kind], number)

    def connect(self, root, other):
        if _same(root, other):
            raise WorktreeError(tr("worktree.same"))
        first = not self.exists()
        # Validate the first group before creating any state. A failed scan
        # must not leave an orphan lock that disables autonomous numbering.
        if first:
            self.scan(TYPES, add=(root, other))
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        with _lock(self.lock) as fd:
            if not first or _exists(self.path):
                self.load()
                self.scan(TYPES, add=(root, other))
            self.save()
            if os.fstat(fd).st_size == 0:
                os.write(fd, b'1')

    def disconnect(self, path):
        if not self.exists():
            raise WorktreeError(tr('worktree.unknown') % path)
        with _lock(self.lock):
            self.load()
            # Do not require the member to still be on disk.
            if path not in self.members:
                raise WorktreeError(tr('worktree.unknown') % path)
            self.members.remove(path)
            self.save()

    def show(self, root):
        if self.exists():
            self.load()
        print(tr('worktree.current_yes') if self.has(root) else tr('worktree.current_no'))
        for path in self.members:
            try:
                member_numbers(path, self.key, TYPES)
                state = tr('worktree.available')
            except WorktreeError as exc:
                state = tr('worktree.unavailable') % exc
            print(f"{path} — {state}")


# @trace ADR-025
@contextmanager
def numbering(root, prefix, *, custom_config=False):
    """Serialize reservation, creation and local index refresh, including collect batches."""
    key = identity(root)
    registry = Registry(key) if key else None
    if not registry or not registry.exists():
        yield _local_numbers(prefix, 0)
        return
    with _lock(registry.lock):
        registry.load()
        if not registry.members:
            yield _local_numbers(prefix, registry.maxima[prefix])
            return
        if not registry.has(root):
            raise WorktreeError(tr('worktree.join') % shlex.quote(str(registry.members[0])))
        if custom_config:
            raise WorktreeError(tr('worktree.custom_config'))
        registry.scan((prefix,))

        def reserve(project, directory):
            # Type/year directories below a valid workflow root can themselves
            # be links or separate repositories skipped by the name scan.
            verify_directory(root, directory)
            registry.maxima[prefix] += 1
            registry.save()
            return registry.maxima[prefix]

        yield reserve


def _local_numbers(prefix, floor):
    current = None

    def reserve(project, directory):
        nonlocal current
        if current is None:
            current = max(floor + 1, int(next_number(project, prefix)))
        else:
            current += 1
        return current

    return reserve


# @trace docs/ru/commands.md#worktree
def main(args):
    if args == ["help"] or any(arg in ("-h", "--help") for arg in args):
        print(tr("worktree.usage"))
        return 0
    if args != ["list"] and not (len(args) == 2 and args[0] in ("connect", "disconnect")):
        print(tr("worktree.usage"), file=sys.stderr)
        return 2
    try:
        root = Path.cwd()
        key = identity(root)
        if not key:
            raise WorktreeError(tr('worktree.git_required'))
        registry = Registry(key)
        if args[0] == "list":
            registry.show(root)
        elif args[0] == "connect":
            other = Path(args[1]).resolve()
            registry.connect(root, other)
            print(tr("worktree.connected") % (root, other))
        else:
            other = Path(os.path.abspath(args[1]))
            registry.disconnect(other)
            print(tr('worktree.disconnected') % other)
    except (WorktreeError, OSError, RuntimeError) as exc:
        print(exc if isinstance(exc, WorktreeError) else tr("worktree.io") % exc, file=sys.stderr)
        return 2
    return 0
