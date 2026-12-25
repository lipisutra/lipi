"""Smoke-test the installed package on the oldest supported Python.

Run with the virtual environment on PATH, outside the checkout, without PYTHONPATH.
"""
import importlib
import json
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile


def main():
    source = Path(__file__).resolve().parents[1] / "src"
    site = Path(sysconfig.get_path("purelib"))
    for path in sorted((source / "lipi").rglob("*.py")):
        relative = path.relative_to(source)
        module = relative.parent if path.name == "__init__.py" else relative.with_suffix("")
        loaded = importlib.import_module(".".join(module.parts))
        assert Path(loaded.__file__).resolve() == (site / relative).resolve(), loaded.__file__

    cli = Path(sys.executable).with_name("lipi")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run([cli, "init", "."], cwd=root, check=True)
        target = "docs/README.md#sample"
        with (root / "docs/README.md").open("a", encoding="utf-8") as page:
            page.write('\n## Sample <a id="sample"></a>\n\nAn example.\n')
        example = f"# @trace {target}\nvalue = 1\n"  # lipi: ignore-trace
        (root / "sample.py").write_text(example, encoding="utf-8")
        subprocess.run([cli, "check"], cwd=root, check=True)
        result = json.loads(subprocess.check_output([cli, "slice", target, "--format", "json"], cwd=root))
        assert result["target"]["target"] == target and result["summary"]["code"] == 1, result
        mapped = json.loads(subprocess.check_output([cli, "map", "--format", "json"], cwd=root))
        row = next(row for row in mapped["rows"] if row["target"] == target)
        assert sum(row["code"].values()) == 1, row


if __name__ == "__main__":
    main()
