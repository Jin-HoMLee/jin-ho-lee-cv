"""Focused stdlib-only source checks; no renderer, overlays, or pytest fixtures.

Run this file directly with python -I -B. These checks do not prove Typst syntax,
font embedding, glyph geometry, pagination, or visual fit.
"""

import ast
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DesignSourceTests(unittest.TestCase):
    def setUp(self):
        self.template = (ROOT / "pdf/templates/cv.typ").read_text()

    def test_active_template_and_existing_frame_are_preserved(self):
        build = ast.parse((ROOT / "pdf/build.py").read_text())
        expected = ast.parse('template = REPO_ROOT / "pdf" / "templates" / "cv.typ"').body[0]
        self.assertTrue(
            any(
                ast.dump(node) == ast.dump(expected)
                for node in ast.walk(build)
                if isinstance(node, ast.Assign)
            )
        )
        for source in (
            'font: "IBM Plex Sans", size: 9pt',
            "margin: (top: 10mm, bottom: 13mm, x: 13mm)",
            "columns: (1.62fr, 1fr)",
            "columns: (14mm, 1fr)",
            "columns: (5pt, 1fr)",
            "text(size: 8.5pt, fill: ink)",
            "heading(level: 1, outlined: true, bookmarked: true)",
            "measure(proof-card-content(proof), width: card-width - 7mm).height + 7mm",
        ):
            self.assertIn(source, self.template)
        # A comment mentioning the dormant file is not an import of it.
        self.assertNotRegex(self.template, r"#import[^\n]*styles\.typ")

    def test_common_tokens_are_target_independent(self):
        for key, value in {
            "attachment": "5pt",
            "title-to-rule": "4pt",
            "rule-width": "0.7pt",
            "rule-to-content": "9pt",
            "supporting-section": "22pt",
            "supporting-group": "8pt",
            "profile-to-metrics": "8pt",
            "bullet": "5pt",
            "entry": "22pt",
            "main-section": "28pt",
        }.items():
            self.assertRegex(self.template, rf"{key}:\s*{re.escape(value)}")
        self.assertNotIn("heading-rule-gap", self.template)
        self.assertNotIn("heading-after-rule", self.template)

    def test_parent_stacks_own_sibling_spacing(self):
        self.assertIn("stack(dir: ttb, spacing: gap, ..items)", self.template)
        self.assertIn("set par(spacing: 0pt)", self.template)
        self.assertIn("set par(leading: 0.72em)", self.template)
        self.assertIn("#set par(leading: 0.52em, justify: false)", self.template)
        self.assertIn("set block(above: 0pt, below: 0pt)", self.template)
        for source in (
            "layout.experience.map(experience-entry)",
            "entry.bullets.map(evidence-bullet)",
            "layout.skills.map(skill-group)",
            "layout.education.map(education-group)",
            "layout.credentials.map(credential-group)",
            "rhythm.supporting-section",
            "rhythm.supporting-group",
            "siblings(entry.bullets.map(evidence-bullet), rhythm.bullet)",
            "siblings(layout.experience.map(experience-entry), rhythm.entry)",
            "), rhythm.main-section))",
        ):
            self.assertIn(source, self.template)
        self.assertEqual(self.template.count("rhythm.main-section"), 1)
        for old in ("below: 7.5pt", "v(1.8pt)", "v(3.2pt)", "v(2.8pt)", "compact-section"):
            self.assertNotIn(old, self.template)
        self.assertNotIn("layout.proof_line", self.template)

    def test_projection_removes_strip_and_attributes_bank_processes(self):
        # The only project module executed is projection.py: future/copy/typing,
        # functions and constants only. No content-loader or PDF orchestrator.
        path = ROOT / "pdf/projection.py"
        tree = ast.parse(path.read_text())
        imports = {
            node.module if isinstance(node, ast.ImportFrom) else alias.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for alias in node.names
        }
        self.assertEqual(imports, {"__future__", "copy", "typing"})
        spec = importlib.util.spec_from_file_location("projection_under_test", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        # One small, synthetic EN bridge input; not a variant/real-content sweep.
        records = []
        for key, refs in (
            ("independent", [["D4"], ["D2"], ["L5"]]),
            ("cintellic", [["C2"], ["C1"], ["C1", "C2"]]),
            ("neuefische", [["D3"], ["D1"]]),
            ("research", [["L1", "L2"], ["L3"], ["L4"]]),
        ):
            records.append(
                {
                    "id": key,
                    "org": {"name": f"Synthetic {key}"},
                    "role": f"Synthetic {key} (qualification retained)",
                    "period": {"start": "2001-01", "end": "2002-01"},
                    "bullets": [{"refs": ref, "en": f"Synthetic {key} {ref}"} for ref in refs],
                }
            )
        groups = {
            "AI/ML & Developer Tools": {
                "Machine Learning": ["TensorFlow", "Keras", "OpenCV", "MLflow", "BigQueryML"],
                "Browser ML Delivery": [],
                "Developer Environments": [],
                "Computational Modelling": [],
            },
            "Bioinformatics": {
                "Genomics": ["NGS", "RNA-Seq", "Splice Analysis"],
                "Bioinformatics Workflows": ["Snakemake"],
                "Immunoinformatics": ["HLA Typing"],
            },
            "Data & Cloud Engineering": {
                "Programming & Data": ["Python (Expert)", "SQL", "dbt"],
                "Cloud & Analytics": ["GCP", "BigQuery"],
            },
        }
        data = {
            "experience": records,
            "projects": {
                key: {"title": f"Synthetic {key}", "summary": "Synthetic summary"}
                for key in ("C1", "L5")
            },
            "project_links": {key: f"https://example.test/{key}" for key in ("C1", "L5")},
            "skills": {
                "categories": [
                    {
                        "name": name,
                        "groups": [
                            {"label": label, "items": items} for label, items in categories.items()
                        ],
                    }
                    for name, categories in groups.items()
                ]
            },
            "profile": {"tagline": "Synthetic profile"},
            "awards": [],
            "education": [],
            "languages": [],
        }
        layout = module.build_one_page_layout(data, target="bridge", lang="en")
        self.assertNotIn("proof_line", layout)
        self.assertEqual(
            layout["metrics"][0],
            {"value": "1,000+", "label": "bank analytical processes → GCP"},
        )
        self.assertEqual(
            [entry["source_ids"] for entry in layout["experience"]],
            [["independent"], ["cintellic", "neuefische"], ["research"]],
        )
        self.assertEqual([len(entry["bullets"]) for entry in layout["experience"]], [2, 2, 2])
        self.assertIn("qualification retained", layout["experience"][2]["role"])
        self.assertEqual(layout["experience"][1]["org"], "Cintellic GmbH · neuefische GmbH")
        self.assertEqual(len(data["experience"][0]["bullets"]), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
