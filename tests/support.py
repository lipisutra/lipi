"""support.py — каркас тестов lipi.

Разворачивает проекты во временном каталоге, вызывает чекер напрямую
или в отдельном процессе, разбирает JSON, поддерживает init/collect/doctor и
git-репозитории с коммитами по датам. Импортируется всеми модулями
tests/test_*.py.

Запуск: python3 -m unittest discover -s tests   (в корне lipi)
"""
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
LIPI = HERE.parent
SRC = LIPI / "src" / "lipi"
if str(SRC.parent) not in sys.path:
    sys.path.insert(0, str(SRC.parent))
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"',
                    (SRC / "__init__.py").read_text(encoding="utf-8")).group(1)
CHECK = SRC / "check.py"
INIT = SRC / "init.py"
DOCTOR = SRC / "doctor.py"
MIGRATE = SRC / "migrate.py"
CLI = SRC / "cli.py"
PY = [sys.executable, "-B"]
TAG = "@" + "trace"          # по частям, чтобы чекер не принял за метку

# Пути файлов lipi в проекте (ADR-009). CHECK_REL — тестовый скрипт,
# имитирующий локальную копию чекера (ADR-010).
LIPI_DIR = ".agents/lipi"
CHECK_REL = LIPI_DIR + "/check.py"
LOCK_REL = LIPI_DIR + "/lipi.lock"
BASE_REL = LIPI_DIR + "/baseline.json"
# необязательный файл lipi: задание CI GitHub Actions (ADR-009)
CI_REL = ".github/workflows/lipi.yml"

TYPE_DIRS = {"pln": "plan", "iss": "issue", "dsc": "discussion", "adr": "adr", "aud": "audit"}


def localized(english, russian):
    from lipi.i18n import current_language
    return russian if current_language() == "ru" else english


def language_env(profile, language):
    """Isolate a CLI call's personal settings from the test runner's."""
    w(profile / ".config/lipi/config.json", json.dumps({"language": language}))
    return child_environment({"HOME": str(profile), "USERPROFILE": str(profile)})


def freeze_workflow_clock(stamp, utc_offset=0):
    """Фиксирует момент и местную зону без изменения часового пояса процесса."""
    instant = datetime.fromisoformat(stamp)
    local_zone = timezone(timedelta(hours=utc_offset))

    def now(zone=None):
        return instant.astimezone(zone if zone is not None else local_zone)

    return patch("lipi.checker.workflow_layout.datetime", **{"now.side_effect": now})


def timing_enabled():
    """Use the full workloads and enforce the CLI budget on the same runner."""
    return os.environ.get("LIPI_TEST_TIMING") == "1"


@contextmanager
def time_budget(test, label):
    """Enforce the two-second CLI budget on the selected CI runner."""
    if not timing_enabled():
        yield
        return
    started = time.monotonic()
    yield
    elapsed = time.monotonic() - started
    print(f"\n{label}: {elapsed:.3f}s")
    # A slow command must not skip the remaining measurements or response checks.
    test.addCleanup(test.assertLess, elapsed, 2.0, label)


def child_environment(overrides=None):
    """A test invokes a local command unless it explicitly sets CI."""
    child_env = os.environ.copy()
    child_env.pop("CI", None)
    if overrides is not None:
        child_env.update(overrides)
    return child_env


def run(cmd, cwd=None, env=None):
    """Compare CLI text with LF. Use read_bytes or subprocess for byte contracts."""
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, env=child_environment(env))
    return p.returncode, p.stdout.decode("utf-8", "replace").replace("\r\n", "\n")


def check(root, *args, env=None):
    """Чекер установленного lipi по проекту root: (код возврата, вывод).

    Проект кода lipi не содержит (ADR-010): запускается чекер пакета с
    --root, как это делает команда lipi check.
    """
    return run(PY + [str(CHECK), "--root", str(root)] + list(args),
               cwd=str(root), env=env)


def check_direct(root, *args):
    """Run the checker in this process. Use check() for CLI or environment tests."""
    from lipi.checker import runner

    root = Path(root).resolve()
    argv = ["--root", str(root), *args]
    output = io.StringIO()
    previous = Path.cwd()
    with patch.dict(os.environ), patch.object(sys, "argv", [str(CHECK), *argv]), \
            redirect_stdout(output), redirect_stderr(output):
        os.environ.pop("CI", None)
        os.chdir(root)
        try:
            code = runner.main(argv)
        except SystemExit as exit_:
            code = exit_.code
        finally:
            os.chdir(previous)
    return code, output.getvalue().replace("\r\n", "\n")


def check_json(root, *args, run_check=check):
    """check с --format json: (код возврата, объект или None).

    Формат подставляется сам; явный --format в args (например, после new)
    не дублируется.
    """
    if "--format" not in args:
        args = ("--format", "json") + args
    code, out = run_check(root, *args)
    try:
        return code, json.loads(out)
    except ValueError:
        return code, None


def check_json_direct(root, *args):
    return check_json(root, *args, run_check=check_direct)


def slice_response(root, target, *, depth=1, role=None, full=False):
    """Successful slice as JSON data. Use the CLI for arguments, exit codes and text."""
    from lipi.checker.config import load_config, validate_config
    from lipi.checker.model import Project
    from lipi.i18n import use_language
    from lipi.slice_output import select_response
    from lipi.slice_query import build_slice

    # Fixtures can change the config, files or connected repositories between calls.
    root = Path(root).resolve()
    with use_language("en"):
        cfg = load_config(root, None)
        errors = validate_config(root, cfg)
        if errors:
            raise AssertionError(errors)
        response, code = build_slice(Project(root, cfg), target, depth=depth, role=role)
        if code != 0:
            raise AssertionError((code, response))
        selected = select_response(response, cfg["slice_budget"], full=full)
        # Keep the serialization check and the same value types as a CLI caller.
        return json.loads(json.dumps(selected, ensure_ascii=False))


def init(root, *args):
    return run(PY + [str(INIT), str(root)] + list(args))


def doctor(cwd, *args):
    """lipi doctor в каталоге cwd: (код возврата, вывод)."""
    return run(PY + [str(DOCTOR)] + list(args), cwd=str(cwd))


def cli(cwd, *args):
    return run(PY + [str(CLI)] + list(args), cwd=str(cwd))


def w(path, text):
    wb(path, text.encode("utf-8"))


def wb(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def sub(path, old, new):
    path = Path(path)
    t = path.read_bytes().decode("utf-8")
    assert old in t, "%s: нет «%s»" % (path, old)
    w(path, t.replace(old, new))


def found(out, code):
    """Есть ли в выводе чекера строка с кодом проверки («[ошибка D1]»)."""
    return " %s]" % code in out


def doc(root, prefix, num="001"):
    """Путь рабочего документа с номером (первый подходящий)."""
    return next((root / "workflow" / TYPE_DIRS[prefix]).rglob("%s-%s-*" % (prefix, num)))


def header_set(root, prefix, fields, num="001"):
    """Заменяет или добавляет строки «- Ключ: значение» в шапке документа.

    Новые ключи вставляются после имеющихся строк шапки, чтобы
    Page.header() видел их вместе с прежними полями.
    """
    p = doc(root, prefix, num)
    lines = p.read_text(encoding="utf-8").split("\n")
    done = set()
    out = []
    for s in lines:
        m = s.strip().startswith("- ") and ": " in s
        key = s.strip()[2:].split(":", 1)[0].strip() if m else None
        if key in fields:
            out.append("- %s: %s" % (key, fields[key]))
            done.add(key)
            continue
        out.append(s)
    missing = [k for k in fields if k not in done]
    if missing:
        start = next((i for i, line in enumerate(out) if line.startswith("- ") and ": " in line), 2)
        pos = start
        while pos < len(out) and out[pos].startswith("- ") and ": " in out[pos]:
            pos += 1
        out[pos:pos] = ["- %s: %s" % (k, fields[k]) for k in missing]
    w(p, "\n".join(out))


def header_del(root, prefix, key, num="001"):
    p = doc(root, prefix, num)
    lines = [s for s in p.read_text(encoding="utf-8").split("\n")
             if not (s.strip().startswith("- ") and ": " in s
                     and s.strip()[2:].split(":", 1)[0].strip() == key)]
    w(p, "\n".join(lines))


def reindex(root):
    return check(root, "--write-index")


def set_lock_version(root, version):
    """Версия в lock-файле проекта; отпечатки файлов не меняются."""
    path = Path(root) / LOCK_REL
    data = json.loads(path.read_text(encoding="utf-8"))
    data["lipi"] = version
    w(path, json.dumps(data, sort_keys=True, indent=2) + "\n")


def set_config(root, **fields):
    cfg_path = root / "lipi.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg.update(fields)
    w(cfg_path, json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")


def git(root, *args, env=None):
    return run(["git", "-C", str(root)] + list(args), env=env)


def git_init(root, name="tester"):
    git(root, "init", "-q")
    git(root, "config", "user.name", name)
    git(root, "config", "user.email", name + "@example.com")


def commit(root, msg="commit", date="2026-01-01T10:00:00"):
    """Коммит с заданным временем автора и коммитера (для --staged/--diff и blame)."""
    env = dict(os.environ)
    env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    git(root, "add", "-A")
    return git(root, "commit", "-q", "-m", msg, env=env)


def seed(root, *, run_check=check):
    """Небольшой правильный проект: страница с якорем, метка, план, замечание."""
    w(root / "docs" / "guide.md", "# Скидки\n\n## Наибольшая <a id=\"max-discount\"></a>\n\nТекст.\n")
    sub(root / "docs" / "README.md", "| --- | --- |", "| --- | --- |\n| Скидки | [Скидки](guide.md#max-discount) |")
    w(root / "src" / "order.py", "# %s docs/guide.md#max-discount\ndef discount(o):\n    return max(o)\n" % TAG)
    assert run_check(root, "new", "pln", "Первый план")[0] == 0
    assert run_check(root, "new", "iss", "Первое замечание", "bug")[0] == 0
    # замечание «открыто»: раздел «Что наблюдается» обязателен (W8)
    sub(doc(root, "iss"), "## Observation", "## Observation\n\nТекст.\n")


def lipi_copy(dst):
    """Копия без истории Git и артефактов сборки. Работы могут ссылаться на любой тест."""
    shutil.copytree(LIPI, dst, ignore=shutil.ignore_patterns(
        ".git", "__pycache__", "*.pyc", "build", "dist", "*.egg-info"))


class Case(unittest.TestCase):
    """Тест с «правильным» проектом lipi во временном каталоге.

    setUpClass разворачивает каркас и, если seed_project, наполняет его;
    каждый тест получает копию через self.project().
    """
    base_args = ()
    seed_project = True
    seed_check = staticmethod(check)
    _counter = itertools.count()

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="lipi-test-"))
        cls.base = cls.tmp / "base"
        cls.base.mkdir()
        code, out = init(cls.base, *cls.base_args)
        if code != 0:
            raise AssertionError("init не прошёл: %s" % out)
        if cls.seed_project:
            seed(cls.base, run_check=cls.seed_check)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def project(self, name="case"):
        root = self.tmp / ("%s-%d" % (name, next(type(self)._counter)))
        shutil.copytree(self.base, root)
        return root


class DirectCheckCase(Case):
    """Create the seed documents with the same in-process checker as the tests."""
    seed_check = staticmethod(check_direct)


class CollectCase(DirectCheckCase):
    """Изолированные источники и копия collect.py с пустым каталогом работ."""

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(dir=self.tmp))
        self.vc = self.work / "lipicopy"
        shutil.copytree(SRC, self.vc / "src/lipi",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        w(self.vc / "lipi.json", '{"workflow": "workflow"}\n')
        (self.vc / "workflow").mkdir()

    def project(self, name="пример-проекта"):
        # Имя каталога входит в отпечаток источника, суффикс Case здесь не нужен.
        return shutil.copytree(self.base, self.work / name)

    def collect(self, *projects):
        script = self.vc / "src/lipi/collect.py"
        # Назначение определяется по пути скрипта, запуск идёт вне обоих проектов.
        return run(PY + [str(script)] + [str(p) for p in projects], cwd=self.work)
