"""Status, provenance, and version selection for decisions reached through covers."""

import json
import tempfile
import unittest
from pathlib import Path

from tests import support


DOC = "docs/api.md"
TARGET = DOC + "#request"
REFERENCE = "docs/reference.md"


def step(path, line, target, *, repo=None, target_repo=None):
    item = {"path": path, "line": line, "target": target}
    if target_repo:
        item.update(repo=repo, target_repo=target_repo)
    return item


class CoversStatus(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="lipi-slice-covers-status-")
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name).resolve()
        self.root = self.tmp / "project"
        self.env = {language: support.language_env(self.tmp / language, language)
                    for language in ("en", "ru")}
        self.write("lipi.json", '{"decisions": "decisions", "codes": {"A4": "off"}}\n')

    def write(self, path, body, *, root=None):
        support.w((root or self.root) / path, body)

    def page(self, path, heading, body, *, root=None):
        self.write(path, f'# Guide\n\n## Section <a id="{heading}"></a>\n\n{body}\n', root=root)

    def decision(self, number, status="accepted", *, refines=None, body="The rule applies.", root=None):
        path = f"decisions/adr-{number:03d}-rule.md"
        header = f"# Rule {number}\n\n- Status: {status}\n"
        if refines is not None:
            header += f"- Refines: [ADR-{refines:03d}](adr-{refines:03d}-rule.md)\n"
        self.write(path, header + '\n## Decision <a id="example"></a>\n\n' + body + "\n", root=root)
        return path

    def connect(self):
        core = self.tmp / "core"
        self.write("lipi.json", '{"workflow": null, "decisions": "decisions"}\n', root=core)
        support.set_config(self.root, repos={"core": {"path": "../core", "read": ["docs", "decisions"]}})
        support.git_init(core)
        return core

    def output(self, language, *args):
        code, output = support.run(support.PY + [str(support.CLI), *args], cwd=self.root,
                                   env=self.env[language])
        self.assertEqual(code, 0, output)
        return output

    def response(self, *args):
        argv = ("slice", *args, "--format", "json")
        english = self.output("en", *argv)
        self.assertEqual(self.output("ru", *argv), english)
        result = json.loads(english)
        self.assertEqual(result["schema"], 1)
        return result

    @staticmethod
    def items(result, kind):
        return next((block["items"] for block in result["blocks"] if block["kind"] == kind), [])

    # @trace docs/ru/slice-covers.md#status,docs/ru/slice-covers.md#output
    def test_status_is_taken_from_the_decision_and_ends_inactive_refinement_branches(self):
        core = self.connect()
        base = self.decision(1, root=core) + "#example"
        retired = self.decision(10, "superseded", root=core) + "#example"
        for number, status, parent in (
            (2, "accepted", 1), (3, "rejected", 1), (4, "proposed", 1),
            (5, "unknown", 1), (6, "accepted", 2), (7, "accepted", 3),
            (8, "accepted", 4), (9, "accepted", 5),
        ):
            self.decision(number, status, refines=parent, root=core)
        self.page(DOC, "request", f"<!-- covers: core::{base} -->\n<!-- covers: core::{retired} -->")
        base_step = step(DOC, 5, base, target_repo="core")
        retired_step = step(DOC, 6, retired, target_repo="core")

        for setting in ("warning", "error", "off"):
            with self.subTest(t3=setting):
                support.set_config(self.root, codes={"A4": "off", "T3": setting})
                response = self.response(TARGET, "--only", "obey,signals")
                obey = self.items(response, "obey")
                self.assertEqual([(item["target"], item["relation"], item.get("covers_decision"))
                                  for item in obey], [("ADR-001", "mark", None),
                                                     ("ADR-002", "link", "ADR-001"),
                                                     ("ADR-006", "link", "ADR-001")])
                self.assertTrue(all(item["repo"] == "core" and item["status"] == "accepted"
                                    and item["covers"] == [base_step] for item in obey))
                rows = self.items(response, "signals")
                signals = {item["target"]: item for item in rows}
                self.assertEqual(len(rows), len(signals), rows)
                self.assertEqual(set(signals), {"ADR-004"} if setting == "off"
                                 else {"ADR-003", "ADR-004", "ADR-010"})
                proposed = signals["ADR-004"]
                self.assertEqual((proposed["code"], proposed["level"], proposed["target_repo"],
                                  proposed["covers"], proposed["covers_decision"]),
                                 (None, "info", "core", [base_step], "ADR-001"))
                if setting == "off":
                    continue
                refinement, direct = signals["ADR-003"], signals["ADR-010"]
                for item in (refinement, direct):
                    self.assertEqual((item["code"], item["level"], item["target_repo"]),
                                     ("T3", setting, "core"))
                self.assertEqual((refinement["repo"], refinement["covers"], refinement["covers_decision"]),
                                 ("core", [base_step], "ADR-001"))
                self.assertNotIn("path", refinement)
                self.assertNotIn("line", refinement)
                self.assertEqual((direct["repo"], direct["path"], direct["line"], direct["covers"]),
                                 (None, DOC, 6, [retired_step]))

        support.set_config(self.root, codes={"A4": "off"})
        for language, refinements in (("en", "through refinements"), ("ru", "через уточнения")):
            output = self.output(language, "slice", TARGET, "--only", "obey,signals")
            explanation = f"(covers {DOC}:5 → core::{base}, {refinements} core::ADR-001)"
            for label in ("! T3  core::ADR-003 ", "· core::ADR-004 ", "core::ADR-002 ", "core::ADR-006 "):
                row, = [line.strip() for line in output.splitlines() if line.strip().startswith(label)]
                self.assertTrue(row.endswith(explanation), row)
            self.assertIn(f"! T3  {DOC}:6 — core::ADR-010 ", output)

    # @trace docs/ru/slice-covers.md#output,docs/ru/codes.md#t3
    def test_t3_is_deduplicated_by_the_final_cover_location(self):
        core = self.connect()
        self.decision(1, "rejected", root=core)
        self.page(REFERENCE, "contract", "<!-- covers: ADR-001 -->", root=core)
        address = REFERENCE + "#contract"
        self.page(DOC, "request", f"<!-- covers: core::ADR-001 -->\n<!-- covers: core::ADR-001 -->\n"
                  f"<!-- covers: core::{address} -->\n<!-- covers: core::{address} -->")
        self.write("docs/README.md", "# Documentation\n\n[Request](api.md#request)\n")

        code, checked = support.check_json(self.root)
        self.assertEqual(code, 0, checked)
        self.assertEqual([(item["file"], item["line"]) for item in checked["warnings"] if item["code"] == "T3"],
                         [(DOC, 5), (DOC, 6)])

        response = self.response(TARGET, "--only", "signals")
        signals = self.items(response, "signals")
        self.assertEqual(response["summary"]["warnings"], 3)
        self.assertEqual([(item["code"], item["repo"], item["path"], item["line"],
                           item["target_repo"], item["target"]) for item in signals], [
            ("T3", None, DOC, 5, "core", "ADR-001"),
            ("T3", None, DOC, 6, "core", "ADR-001"),
            ("T3", "core", REFERENCE, 5, "core", "ADR-001"),
        ])
        self.assertEqual(signals[2]["covers"], [step(DOC, 7, address, target_repo="core"),
                                               step(REFERENCE, 5, "ADR-001", repo="core", target_repo="core")])
        for language, line_label in (("en", "line"), ("ru", "строка")):
            output = self.output(language, "slice", TARGET, "--only", "signals")
            self.assertEqual(output.count("! T3"), len(signals))
            self.assertIn(f"(covers {DOC}:7 → core::{address}, {line_label} 5)", output)

    # @trace docs/ru/slice-covers.md#status,docs/ru/slice-covers.md#output
    def test_work_goals_keep_every_via_and_prefer_direct_and_then_shorter_paths(self):
        second = "docs/beta.md#request"
        self.decision(1)
        self.decision(2, refines=1, body=f"[Request](../{second})")
        self.decision(3, refines=2)
        self.page(DOC, "request", f"<!-- covers: ADR-001 -->\n"
                  f"<!-- covers: {REFERENCE}#contract, {REFERENCE}#alternate -->\n"
                  f"<!-- covers: {REFERENCE}#a -->")
        self.page("docs/beta.md", "request", f"<!-- covers: ADR-001, {REFERENCE}#a -->")
        self.page(REFERENCE, "contract", '<!-- covers: ADR-002 -->\n\n'
                  '## Alternate <a id="alternate"></a>\n\n<!-- covers: ADR-002 -->\n\n'
                  '## Earlier <a id="a"></a>\n\n<!-- covers: ADR-002 -->')
        self.write("workflow/issue/iss-001-guide.md", "# Update request\n\n- Status: open\n\n"
                   f"[Second](../../{second})\n[First](../../{TARGET})\n")

        base_path = [step(DOC, 5, "ADR-001")]
        alternate_path = [step(DOC, 6, REFERENCE + "#alternate"), step(REFERENCE, 9, "ADR-002")]
        section = self.response(TARGET, "--only", "obey")
        second_decision, = [item for item in self.items(section, "obey") if item["target"] == "ADR-002"]
        self.assertEqual((second_decision["relation"], second_decision["covers"]), ("mark", alternate_path))
        self.assertNotIn("covers_decision", second_decision)

        work = self.response("ISS-001", "--only", "obey")
        obey = self.items(work, "obey")
        self.assertEqual([(item["target"], item["relation"], item["covers"], item.get("covers_decision"))
                          for item in obey], [("ADR-001", "mark", base_path, None),
                                             ("ADR-002", "link", alternate_path, None),
                                             ("ADR-003", "link", base_path, "ADR-001")])
        self.assertEqual([item["via"] for item in obey], [[TARGET, second]] * 3)
        self.assertEqual(work["summary"]["decisions"], 3)

    # @trace docs/ru/slice-diff.md#selection,docs/ru/slice-covers.md#paths
    def test_code_only_staging_uses_both_steps_from_the_index(self):
        self.decision(1)
        self.decision(2)
        self.page(DOC, "request", f"<!-- covers: {REFERENCE}#contract -->")
        self.page(REFERENCE, "contract", "Keep the original contract.\n<!-- covers: ADR-001 -->")
        self.page("docs/live.md", "current", "<!-- covers: ADR-002 -->")
        self.write("src/client.py", "def request():\n    return 0\n")
        support.git_init(self.root)
        code, output = support.commit(self.root, "Initial contract")
        self.assertEqual(code, 0, output)
        self.write("src/client.py", f"# {support.TAG} {TARGET}\ndef request():\n    return 0\n")
        code, output = support.git(self.root, "add", "src/client.py")
        self.assertEqual(code, 0, output)
        self.page(DOC, "request", "Editor wording.\n\n<!-- covers: docs/live.md#current -->")
        support.sub(self.root / REFERENCE, ' <a id="contract"></a>', "")

        for args, number, path in (
            (("--staged",), "ADR-001", [step(DOC, 5, REFERENCE + "#contract"),
                                       step(REFERENCE, 6, "ADR-001")]),
            (("--diff", "HEAD"), "ADR-002", [step(DOC, 7, "docs/live.md#current"),
                                            step("docs/live.md", 5, "ADR-002")]),
        ):
            with self.subTest(args=args):
                result = self.response(*args, "--only", "obey")
                decision, = self.items(result, "obey")
                self.assertEqual((decision["target"], decision["relation"], decision["covers"]),
                                 (number, "mark", path))
                for language, line_label in (("en", "line"), ("ru", "строка")):
                    output = self.output(language, "slice", *args, "--only", "obey")
                    first, last = path
                    self.assertIn(f"(covers {DOC}:{first['line']} → {first['target']}, "
                                  f"{line_label} {last['line']})", output)

    # @trace docs/ru/slice-diff.md#selection
    def test_indexed_second_step_survives_removal_of_its_directory_in_the_editor(self):
        self.decision(1)
        support.set_config(self.root, description="system")
        self.page(DOC, "request", "<!-- covers: system/rule.md#contract -->")
        self.page("system/rule.md", "contract", "<!-- covers: ADR-001 -->")
        support.git_init(self.root)
        code, output = support.commit(self.root)
        self.assertEqual(code, 0, output)
        self.write("src/action.py", f"# {support.TAG} {TARGET}\nrun()\n")
        code, output = support.git(self.root, "add", "src/action.py")
        self.assertEqual(code, 0, output)
        (self.root / "system/rule.md").unlink()
        (self.root / "system").rmdir()
        decision, = self.items(self.response("--staged"), "obey")
        self.assertEqual(decision["covers"], [
            step(DOC, 5, "system/rule.md#contract"), step("system/rule.md", 5, "ADR-001")])
        self.assertEqual(self.items(self.response("--diff", "HEAD"), "obey"), [])

    # @trace docs/ru/slice.md#budget,docs/ru/slice-covers.md#output
    def test_budget_counts_unique_decisions_and_text_shows_the_same_rows(self):
        for number in range(1, 4):
            self.decision(number)
        self.page(REFERENCE, "contract", "<!-- covers: ADR-001 -->")
        self.page(DOC, "request", f"<!-- covers: {REFERENCE}#contract, ADR-001 -->\n"
                  "<!-- covers: ADR-001, ADR-002, ADR-003 -->")
        support.set_config(self.root, slice_budget=2)

        args = (TARGET, "--only", "obey")
        response = self.response(*args)
        obey, = response["blocks"]
        self.assertEqual((obey["kind"], obey["omitted"], response["summary"]["decisions"]), ("obey", 1, 3))
        self.assertTrue(response["incomplete"])
        self.assertEqual([(item["target"], item["covers"]) for item in obey["items"]],
                         [("ADR-001", [step(DOC, 5, "ADR-001")]), ("ADR-002", [step(DOC, 6, "ADR-002")])])
        for language, summary, omitted in (("en", "3 decisions", "showing 2 of 3"),
                                           ("ru", "3 решения", "показано 2 из 3")):
            output = self.output(language, "slice", *args)
            rows = [line.strip() for line in output.splitlines() if line.startswith("  ADR-")]
            self.assertEqual([row.split()[0] for row in rows], [item["target"] for item in obey["items"]])
            for row, item in zip(rows, obey["items"]):
                source, = item["covers"]
                self.assertTrue(row.endswith(f"(covers {DOC}:{source['line']} → {item['target']})"), row)
            self.assertIn(summary, output)
            self.assertIn(omitted, output)
