"""Synthetic slice projects shared by local and connected repository tests."""
from typing import NamedTuple

from tests import support


TARGET = "docs/pricing.md#threshold"


class ProfileSize(NamedTuple):
    places: int
    pages: int
    issues: int
    separate_commits: bool

    @property
    def commits(self):
        return 40 if self.separate_commits else 4


def profile_size():
    # Both sizes exceed the 64-file cheap pass and the 16-file precise pass.
    if support.timing_enabled():
        return ProfileSize(1000, 100, 300, True)
    return ProfileSize(70, 3, 3, False)


def write_section(root, name="threshold", text="Порог скидки."):
    support.w(root / "docs/pricing.md", '# Цены\n\n## Порог скидки <a id="%s"></a>\n\n%s\n' % (name, text))


def write_work(root, kind, number, status, body="", title=None, outcome=""):
    target = "%s-%03d" % (kind.upper(), number)
    directory = support.TYPE_DIRS[kind.lower()] + ("" if kind == "adr" else "/2026")
    path = "workflow/%s/%s-item.md" % (directory, target.lower())
    header = ["# " + (title or target), "", "- Created: 2026-10-03",
              "- Updated: 2026-10-03"]
    if kind != "aud":
        header.append("- Status: " + status)
        if status in ("completed", "canceled", "closed", "superseded", "rejected"):
            header.append("- Closed: 2026-10-03")
    if outcome:
        header.append("- Result: " + outcome)
    support.w(root / path, "\n".join(header) + "\n\n" + body + "\n")
    return path


def _implementation(n, changed):
    suffix = f"{n:04d}"
    return (f"def discount_{suffix}(amount):\n"
            f"    subtotal_{suffix} = amount * {3 if changed else 2}\n"
            f"    allowance_{suffix} = subtotal_{suffix} // 10\n"
            f"    remainder_{suffix} = subtotal_{suffix} - allowance_{suffix}\n"
            f"    delivery_{suffix} = remainder_{suffix} // 100\n"
            f"    adjusted_{suffix} = remainder_{suffix} + delivery_{suffix}\n"
            f"    return adjusted_{suffix} + {n}\n")


def _commit(root, message, date):
    code, out = support.commit(root, message, date=date)
    if code:
        raise AssertionError(out)


def build_profile(root, size):
    """Move 18 pairs, refresh the docs, then change 20 functions.

    The small project groups moves and edits into one commit each. The
    timing project keeps one commit per operation for the full blame cost.
    """
    support.w(root / "lipi.json", "{}\n")
    write_section(root)
    locations = {n: n for n in range(size.places)}

    def write_module(module, function, *, changed=False):
        body = _implementation(function, changed)
        support.w(root / f"src/module_{module:04d}.py",
                  f'"""Permanent module {module:04d}: pricing integration boundary."""\n\n'
                  f"# {support.TAG} {TARGET}\n{body}")

    for n in range(size.places):
        write_module(n, n)
    for n in range(size.pages - 1):
        support.w(root / f"docs/page_{n:03d}.md", f'# Page {n} <a id="page-{n}"></a>\n')
    for n in range(size.issues):
        write_work(root, "iss", n + 1, "open")
    support.git_init(root)
    _commit(root, "initial", "2026-10-03T18:40:00+00:00")

    for n in range(18):
        other = size.places // 2 + n
        write_module(n, other)
        write_module(other, n)
        locations[n], locations[other] = other, n
        if size.separate_commits:
            message = f"move discount_{n:04d} and discount_{other:04d} between existing modules"
            _commit(root, message, f"2026-10-04T09:{n:02d}:00+00:00")
    if not size.separate_commits:
        _commit(root, "move implementations between existing modules", "2026-10-04T09:00:00+00:00")

    write_section(root, text="Порог скидки. Описание актуализировано после переноса реализаций.")
    _commit(root, "refresh description after old moves", "2026-11-01T09:00:00+00:00")
    for n in range(20):
        write_module(locations[n], n, changed=True)
        if size.separate_commits:
            _commit(root, f"change discount_{n:04d} semantics", f"2026-11-12T09:{n:02d}:00+00:00")
    if not size.separate_commits:
        _commit(root, "change twenty implementations", "2026-11-12T09:00:00+00:00")

    code, out = support.git(root, "rev-list", "--count", "HEAD")
    if code or int(out) != size.commits:
        raise AssertionError(f"Expected {size.commits} commits, got {out}")
    return locations
