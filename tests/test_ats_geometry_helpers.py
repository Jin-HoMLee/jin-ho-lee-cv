"""Pure ATS geometry regressions: no project imports, PDFs, native tools or fixtures.

Load only the named pure definitions from the native guard, not its orchestrator
imports/module fixtures. Locally select this file with --noconftest; normal CI
retains the repository's fixture guards and the complete native ATS suite.
"""

import ast
from copy import deepcopy
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest


def _pure_helpers():
    source = Path(__file__).with_name("test_ats_pdf.py")
    wanted = {
        "_expected_headings",
        "_body_columns",
        "_section_geometry",
        "_geometric_heading_order",
        "_pdf_baseline",
        "_normalized_component_gap",
        "_bbox_rows",
        "_assert_heading_order",
    }
    constants = {"SECTION_LABELS", "GEOMETRY_TOLERANCE_PT"}
    nodes = []
    for node in ast.parse(source.read_text()).body:
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id in constants for target in node.targets
        ):
            nodes.append(node)
    assert {node.name for node in nodes if isinstance(node, ast.FunctionDef)} == wanted
    namespace = {"ET": ET}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec"), namespace)
    return namespace


HELPERS = _pure_helpers()
WIDTH, HEIGHT = 595.276, 841.89


def _lines(project_y=300):
    headings = HELPERS["_expected_headings"]("en", "bridge")
    left, right = HELPERS["_body_columns"](WIDTH)
    ys = [100, project_y, 100, 160, 220, 280, 340, 400]
    result = []
    for index, (heading, y) in enumerate(zip(headings, ys, strict=True)):
        x = left[0] if index < 2 else right[0]
        box = (x, y, x + 4 * len(heading), y + 9.2)
        result.append(([(heading, box)], box))
    return result


def _xml(lines):
    page = ET.Element("page", width=str(WIDTH), height=str(HEIGHT))
    for words, _ in lines:
        line = ET.SubElement(page, "line")
        for text, box in words:
            ET.SubElement(
                line,
                "word",
                dict(zip(("xMin", "yMin", "xMax", "yMax"), map(str, box), strict=True)),
            ).text = text
    return ET.tostring(page, encoding="unicode")


def _spans(gap=28, *, marker=False):
    left = HELPERS["_body_columns"](WIDTH)[0]
    spans = [
        {"text": "EXPERIENCE", "x": left[0], "y": 107, "size": 9.2, "cap_height": 698},
        {"text": "Synthetic evidence", "x": 100, "y": 270, "size": 8.5, "cap_height": None},
        {
            "text": "SELECTED PROJECTS",
            "x": left[0],
            "y": 270 + gap + 698 / 1000 * 9.2,
            "size": 9.2,
            "cap_height": 698,
        },
    ]
    if marker:
        spans[1]["y"] -= 0.349
        spans.insert(1, {"text": "•", "x": 92, "y": 270, "size": 9, "cap_height": None})
    return spans


def _gap(spans):
    return HELPERS["_normalized_component_gap"](
        spans, "EXPERIENCE", "SELECTED PROJECTS", HELPERS["_body_columns"](WIDTH)[0]
    )


def test_pure_native_lines_preserve_same_y_column_ownership():
    lines = _lines()
    box = (380, 300, 420, 309.2)
    lines.append(([("ORCID", box)], box))
    xml = _xml(lines)
    _, _, old_rows = HELPERS["_bbox_rows"](xml)
    assert not any(" ".join(word for word, _ in row) == "SELECTED PROJECTS" for row, _ in old_rows)
    width, height, native = HELPERS["_bbox_rows"](xml, native_lines=True)
    geometry = HELPERS["_section_geometry"]("en", width, height, native)
    assert geometry["SELECTED PROJECTS"][1] == 300
    # Masthead-style grid joining is still available to the contact guard.
    assert any("ORCID" in " ".join(word for word, _ in row) for row, _ in old_rows)


@pytest.mark.parametrize("defect", ["missing", "duplicate", "split"])
def test_pure_native_heading_defects_are_rejected(defect):
    lines = _lines()
    project = lines.pop(1)
    if defect == "duplicate":
        lines.extend([project, deepcopy(project)])
    elif defect == "split":
        x, y, _, _ = project[1]
        for index, word in enumerate(("SELECTED", "PROJECTS")):
            box = (x, y + index * 10, x + 40, y + index * 10 + 9.2)
            lines.append(([(word, box)], box))
    with pytest.raises(AssertionError, match="native heading"):
        HELPERS["_section_geometry"]("en", WIDTH, HEIGHT, lines)


@pytest.mark.parametrize("project_y", [240, 300])
def test_pure_poppler_merge_follows_geometry_not_a_fixed_pair_swap(project_y):
    order = HELPERS["_geometric_heading_order"]("en", WIDTH, HEIGHT, _lines(project_y))
    assert (order.index("SELECTED PROJECTS") < order.index("PUBLICATIONS")) == (project_y < 280)
    HELPERS["_assert_heading_order"]("\n".join(order), order, "synthetic")
    bad = order.copy()
    a, b = bad.index("SELECTED PROJECTS"), bad.index("PUBLICATIONS")
    bad[a], bad[b] = bad[b], bad[a]
    with pytest.raises(AssertionError, match="wrong section order"):
        HELPERS["_assert_heading_order"]("\n".join(bad), order, "synthetic")


def test_pure_reversed_column_and_out_of_bounds_heading_are_rejected():
    for defect in ("sequence", "bounds"):
        lines = _lines()
        words, box = lines[3]
        replacement = (box[0], 230, box[2], 239.2) if defect == "sequence" else (0, *box[1:])
        lines[3] = ([(words[0][0], replacement)], replacement)
        with pytest.raises(AssertionError):
            HELPERS["_geometric_heading_order"]("en", WIDTH, HEIGHT, lines)


@pytest.mark.parametrize("marker", [False, True])
def test_pure_component_gap_uses_independent_cap_height_and_complete_grid(marker):
    assert _gap(_spans(marker=marker)) == pytest.approx(28, abs=0.000001)


@pytest.mark.parametrize("gap", [4, 12, 24, 27.9, 28.1, 33])
def test_pure_incorrect_component_spacing_cannot_pass(gap):
    assert _gap(_spans(gap)) != pytest.approx(28, abs=HELPERS["GEOMETRY_TOLERANCE_PT"])


@pytest.mark.parametrize(
    "defect", ["missing", "duplicate", "split", "metrics", "foreign", "overlap"]
)
def test_pure_bad_source_span_or_missing_metrics_cannot_be_hidden(defect):
    spans = _spans()
    if defect == "missing":
        spans.pop()
    elif defect == "duplicate":
        spans.append(deepcopy(spans[-1]))
    elif defect == "split":
        spans[-1]["text"] = "SELECTED\nPROJECTS"
    elif defect == "metrics":
        spans[-1]["cap_height"] = None
    elif defect == "foreign":
        spans[1]["x"] = 400
    else:
        # Source-owned trailing evidence must not be discarded by a Y cutoff.
        spans[1]["y"] = spans[-1]["y"] + 20
        assert _gap(spans) < 0
        return
    with pytest.raises(AssertionError):
        _gap(spans)


def test_pure_text_baseline_accounts_for_page_transform():
    x, y = HELPERS["_pdf_baseline"]([1, 0, 0, -1, 100, 600], [1, 0, 0, -1, 4, 5], 800)
    assert (x, y) == (104, 205)


@pytest.mark.parametrize(
    "text",
    [
        "EXPERIENCE",
        "EXPERIENCE\nSELECTED\nPROJECTS",
        "EXPERIENCE\nSELECTED PROJECTS\nSELECTED PROJECTS",
    ],
)
def test_pure_whole_unique_heading_stream_remains_required(text):
    with pytest.raises(AssertionError, match="section label"):
        HELPERS["_assert_heading_order"](text, ["EXPERIENCE", "SELECTED PROJECTS"], "synthetic")
