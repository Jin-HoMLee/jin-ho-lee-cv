"""Synthetic source-function checks, NOT real imports/content/preparation/PDF proof.

Only selected functions from the current source are compiled in stdlib/stub
namespaces. No project module, content loader, pytest fixture, or native child is
invoked. Private application identifiers and wording never belong in this file.
"""

import argparse
import ast
import copy
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest


def _selected(tree, names, namespace):
    namespace.setdefault("__name__", "selected_source_functions")
    nodes = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names
    ]
    if {node.name for node in nodes} != set(names):
        raise AssertionError("selected source functions are missing")
    if any(
        isinstance(node, (ast.Import, ast.ImportFrom)) for item in nodes for node in ast.walk(item)
    ):
        raise AssertionError("selected functions must not import modules")
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)
    module = ast.fix_missing_locations(ast.Module(body=[future, *nodes], type_ignores=[]))
    exec(compile(module, "<selected-current-source>", "exec"), namespace)
    return namespace


class _MemoryPath:
    contents = {}

    def __init__(self, value):
        self.value = str(value)

    def read_text(self, *, encoding):
        if encoding != "utf-8" or self.value not in self.contents:
            raise AssertionError("unexpected source-function input read")
        return self.contents[self.value]


class _FixedWidthArgumentParser(argparse.ArgumentParser):
    """Counterfactual formatter: no host width discovery; not a v1 diagnosis."""

    def __init__(self, *args, **kwargs):
        kwargs["formatter_class"] = lambda prog: argparse.HelpFormatter(prog, width=80)
        super().__init__(*args, **kwargs)


class _Pin:
    def exists(self):
        return True

    def read_text(self):
        return "0.14.2\n"


class _Timeout(Exception):
    def __init__(self, stdout, stderr):
        self.stdout = stdout
        self.stderr = stderr


class CaseSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Keep the real parser while avoiding host locale-catalog discovery.
        cls.original_gettext = staticmethod(argparse._)
        argparse._ = lambda text: text
        trees = globals().get("SOURCE_TREES")
        if trees is None:
            root = Path(__file__).resolve().parents[1]
            trees = {}
            for name in ("build", "projection"):
                with (root / "pdf" / f"{name}.py").open("rb") as stream:
                    data = stream.read(65537)
                if len(data) > 65536:
                    raise AssertionError("source exceeds the focused check bound")
                trees[name] = ast.parse(data.decode("utf-8"))
        cls.trees = trees
        cls.payload = {
            "case": "synthetic-case",
            "subtitle": " synthetic complete subtitle ",
            "cintellic_bullets": [
                {"source_refs": ["C1"], "text": " synthetic case C1 "},
                {"source_refs": ["C2"], "text": " synthetic case C2 "},
                {"source_refs": ["C1", "C2"], "text": " synthetic case joint "},
            ],
        }
        encoded = json.dumps(cls.payload)
        writer = globals().get("FIXTURE_WRITER")
        cls.case_path = writer("synthetic-case.json", encoded) if writer else "synthetic-case.json"
        _MemoryPath.contents = {cls.case_path: encoded}

    @classmethod
    def tearDownClass(cls):
        argparse._ = cls.original_gettext

    def setUp(self):
        self.prepared = []

        def prepare_stub(content_dir, **kwargs):
            self.prepared.append((content_dir, kwargs))
            return kwargs

        self.build = _selected(
            self.trees["build"],
            {
                "CaseInputError",
                "_load_exclusive_case_input",
                "_prepare_data_from_args",
                "_parse_args",
                "_forward_native_stream",
                "_check_typst_version",
            },
            {
                "argparse": SimpleNamespace(
                    ArgumentParser=_FixedWidthArgumentParser, Namespace=argparse.Namespace
                ),
                "json": json,
                "Path": _MemoryPath,
                "TARGETS": ("bridge", "comp-bio", "ds-ml"),
                "_CASE_CINTELLIC_REF_SETS": {("C1",), ("C2",), ("C1", "C2")},
                "prepare_data": prepare_stub,
            },
        )

    def _args(self, *extra):
        return self.build["_parse_args"](
            [
                "--lang",
                "de",
                "--target",
                "ds-ml",
                "--content-dir",
                "synthetic-content",
                *extra,
            ]
        )

    def _load(self, path=None, **overrides):
        options = {"target": "ds-ml", "lang": "de", "expected_case_id": "synthetic-case"}
        options.update(overrides)
        return self.build["_load_exclusive_case_input"](path or self.case_path, **options)

    def test_cli_and_independent_binding(self):
        args = self._args(
            "--exclusive-case-input", self.case_path, "--expected-case-id", "synthetic-case"
        )
        self.assertEqual(args.exclusive_case_input, self.case_path)
        self.assertEqual(args.expected_case_id, "synthetic-case")
        defaults = self.build["_prepare_data_from_args"](
            self._args(), content_dir="synthetic-content"
        )
        self.assertNotIn("exclusive_case", defaults)
        self.assertEqual(defaults["target"], "ds-ml")

    def test_valid_case_verbatim_forwarding(self):
        args = self._args(
            "--exclusive-case-input", self.case_path, "--expected-case-id", "synthetic-case"
        )
        result = self.build["_prepare_data_from_args"](args, content_dir="synthetic-content")
        self.assertTrue(result["exclusive_case"])
        self.assertEqual(result["exclusive_subtitle"], self.payload["subtitle"])
        self.assertEqual(
            result["exclusive_cintellic_bullets"],
            {
                tuple(item["source_refs"]): item["text"]
                for item in self.payload["cintellic_bullets"]
            },
        )
        self.assertEqual(len(self.prepared), 1)
        self.assertIsNone(result["private_path"])

    def test_invalid_contracts(self):
        extra = copy.deepcopy(self.payload)
        extra["unexpected"] = True
        missing = copy.deepcopy(self.payload)
        missing["cintellic_bullets"].pop()
        duplicate = copy.deepcopy(self.payload)
        duplicate["cintellic_bullets"].append(copy.deepcopy(duplicate["cintellic_bullets"][0]))
        _MemoryPath.contents.update(
            {
                "memory-extra": json.dumps(extra),
                "memory-missing": json.dumps(missing),
                "memory-duplicate": json.dumps(duplicate),
            }
        )
        # Eight invalid-input subcases plus four stream warning/error scenarios
        # below stay within the admitted twelve invalid/error scenarios.
        cases = [
            lambda: self.build["_prepare_data_from_args"](
                self._args("--exclusive-case-input", self.case_path),
                content_dir="synthetic-content",
            ),
            lambda: self.build["_prepare_data_from_args"](
                self._args("--expected-case-id", "synthetic-case"),
                content_dir="synthetic-content",
            ),
            lambda: self._load(expected_case_id="other-synthetic-case"),
            lambda: self._load(lang="en"),
            lambda: self._load(target="bridge"),
            lambda: self._load("memory-extra"),
            lambda: self._load("memory-missing"),
            lambda: self._load("memory-duplicate"),
        ]
        self.assertEqual(len(cases), 8)
        for index, operation in enumerate(cases):
            with self.subTest(index=index), self.assertRaises(self.build["CaseInputError"]):
                operation()
        self.assertEqual(self.prepared, [])

    def test_stock_two_case_three_and_component_semantics(self):
        skills = {
            "ml": {"label": "Synthetic ML", "items": ["TensorFlow"]},
            "programming": {"items": ["Python (Expert)", "SQL", "dbt"]},
            "cloud": {"items": ["GCP", "BigQuery"]},
            "dev": {"items": ["Docker"]},
            "browser": {"label": "Synthetic browser", "items": ["Synthetic capability"]},
        }
        projection = _selected(
            self.trees["projection"],
            {
                "_localized",
                "_entry_by_id",
                "_bullet_by_refs",
                "_project",
                "_proof",
                "_pick",
                "build_one_page_layout",
            },
            {"copy": copy, "_skill_sources": lambda _data, _lang: skills},
        )
        records = []
        for key, refs in (
            ("independent", [["D4"], ["D2"], ["L5"]]),
            ("cintellic", [["C1"], ["C2"], ["C1", "C2"]]),
            ("neuefische", [["D1"], ["D3"]]),
            ("research", [["L1", "L2"], ["L3"], ["L4"]]),
        ):
            records.append(
                {
                    "id": key,
                    "org": {"name": "Synthetic organization"},
                    "role": "Synthetic role (qualification retained)",
                    "period": {"start": "2001-01", "end": "2002-01"},
                    "bullets": [{"refs": ref, "de": "synthetic " + "/".join(ref)} for ref in refs],
                }
            )
        data = {
            "experience": records,
            "projects": {
                key: {"title": "Synthetic " + key, "summary": "Synthetic summary"}
                for key in ("C1", "D1")
            },
            "project_links": {key: "https://example.invalid/" + key for key in ("C1", "D1")},
            "profile": {"tagline": "Synthetic profile"},
            "awards": [],
            "education": [],
            "languages": [],
        }
        before = copy.deepcopy(data)
        layout = projection["build_one_page_layout"]
        stock = layout(data, target="ds-ml", lang="de")
        case = layout(data, target="ds-ml", lang="de", **self._load())
        self.assertEqual(len(stock["experience"][1]["bullets"]), 2)
        self.assertEqual(
            case["experience"][1]["bullets"],
            [item["text"] for item in self.payload["cintellic_bullets"]],
        )
        self.assertEqual(stock["experience"][0]["bullets"], ["synthetic D4", "synthetic D2"])
        self.assertEqual(case["experience"][0]["bullets"], ["synthetic D2"])
        self.assertEqual(case["experience"][2]["bullets"], stock["experience"][2]["bullets"])
        self.assertIn("synthetic D1", case["experience"][2]["bullets"])
        self.assertEqual(case["focus"]["subtitle"], self.payload["subtitle"])
        self.assertEqual(case["experience"][3], stock["experience"][3])
        self.assertEqual(data, before)

    def test_shared_preparation_structure(self):
        functions = {
            node.name: node
            for node in self.trees["build"].body
            if isinstance(node, ast.FunctionDef)
        }

        def calls(node):
            return [child for child in ast.walk(node) if isinstance(child, ast.Call)]

        main_names = [ast.unparse(call.func) for call in calls(functions["main"])]
        self.assertIn("_prepare_data_from_args", main_names)
        self.assertNotIn("prepare_data", main_names)
        shared = calls(functions["_prepare_data_from_args"])
        loader = next(
            call for call in shared if ast.unparse(call.func) == "_load_exclusive_case_input"
        )
        expectation = next(kw.value for kw in loader.keywords if kw.arg == "expected_case_id")
        self.assertEqual(ast.unparse(expectation), "args.expected_case_id")
        self.assertIn("prepare_data", [ast.unparse(call.func) for call in shared])
        projected = next(
            call
            for call in calls(functions["prepare_data"])
            if ast.unparse(call.func) == "build_one_page_layout"
        )
        forwarded = {kw.arg: ast.unparse(kw.value) for kw in projected.keywords}
        for name in ("exclusive_case", "exclusive_subtitle", "exclusive_cintellic_bullets"):
            self.assertEqual(forwarded[name], name)
        # This is structural evidence, NOT an imported real-content main run.

    def test_binary_streams_and_stock_policy(self):
        scenarios = [
            (SimpleNamespace(returncode=0, stdout=b"typst 0.14.2\n\xff", stderr=b"raw\x00"), ""),
            (SimpleNamespace(returncode=0, stdout=b"typst 0.15.1\n", stderr=b""), "mismatch"),
            (
                SimpleNamespace(returncode=2, stdout=b"partial\x00", stderr=b"failure\xff"),
                "exited 2",
            ),
            (_Timeout(b"partial\xff", b"timeout\x00"), "timed out"),
            (OSError("synthetic startup failure"), "could not start"),
        ]
        for outcome, diagnostic in scenarios:
            writes, commands = [], []

            def write(fd, data):
                chunk = bytes(data[:2])
                writes.append((fd, chunk))
                return len(chunk)

            def run(argv, **kwargs):
                commands.append((argv, kwargs))
                if isinstance(outcome, BaseException):
                    raise outcome
                return outcome

            diagnostics = io.StringIO()
            self.build.update(
                {
                    "os": SimpleNamespace(write=write),
                    "sys": SimpleNamespace(stderr=diagnostics),
                    "subprocess": SimpleNamespace(run=run, TimeoutExpired=_Timeout),
                }
            )
            self.build["_check_typst_version"](retain_child_streams=True, version_file=_Pin())
            self.assertEqual(
                commands,
                [
                    (
                        ["typst", "--version"],
                        {"capture_output": True, "check": False, "timeout": 15.0, "env": None},
                    )
                ],
            )
            if hasattr(outcome, "stdout"):
                for fd, name in ((1, "stdout"), (2, "stderr")):
                    self.assertEqual(
                        b"".join(chunk for sink, chunk in writes if sink == fd),
                        getattr(outcome, name),
                    )
            else:
                self.assertEqual(writes, [])
            if diagnostic:
                self.assertIn(diagnostic, diagnostics.getvalue())
            else:
                self.assertEqual(diagnostics.getvalue(), "")
        commands = []

        def stock_run(argv, **kwargs):
            commands.append((argv, kwargs))
            return SimpleNamespace(returncode=0, stdout="typst 0.14.2\n")

        self.build["subprocess"] = SimpleNamespace(run=stock_run, TimeoutExpired=_Timeout)
        self.build["_check_typst_version"](version_file=_Pin())
        self.assertEqual(
            commands,
            [(["typst", "--version"], {"capture_output": True, "text": True, "check": False})],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
