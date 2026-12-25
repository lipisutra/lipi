"""Quick check on an empty project and a tree of linked pages and source files.

Only the timing runner builds all 300 pages and 5,000 files. Each check
runs in its own project, with setup outside the two-second budget.
"""
import unittest

from tests import support


def add_pages(root, count):
    rows = []
    for i in range(count):
        name, anchor = "page-%03d" % i, "anchor-%03d" % i
        support.w(root / "docs" / (name + ".md"),
                  "# Страница %03d\n\n## Раздел %03d <a id=\"%s\"></a>\n\nТекст.\n"
                  % (i, i, anchor))
        rows.append("| %03d | [%03d](%s.md#%s) |" % (i, i, name, anchor))
    support.sub(root / "docs" / "README.md", "| --- | --- |",
                "| --- | --- |\n" + "\n".join(rows))


def add_code(root, count):
    src = root / "src"
    src.mkdir(exist_ok=True)
    for i in range(count):
        (src / ("module_%04d.py" % i)).write_text(
            "def function_%d(value):\n    return value + %d\n" % (i, i),
            encoding="utf-8")


class SpeedBudgetCase(support.Case):
    seed_project = False

    def test_small_project_is_cheap(self):
        root = self.project()
        with support.time_budget(self, "check: empty project"):
            code, out = support.check(root)
        self.assertEqual(code, 0, out)

    def test_big_project_fits_budget(self):
        pages, files = (300, 5000) if support.timing_enabled() else (3, 10)
        root = self.project()
        add_pages(root, pages)
        add_code(root, files)
        with support.time_budget(self, f"check: {pages} pages and {files} code files"):
            code, out = support.check(root)
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
