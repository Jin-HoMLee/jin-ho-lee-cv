"""ATS, one-page, and PDF-navigation guards for every public CV variant.

Poppler and pypdf independently verify the semantic stream, section labels,
target evidence, ordinary text layer, A4 one-page contract, and safe links/bookmarks.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from pypdf import PdfReader

from scripts.export_application import export_application_cv

REPO_ROOT = Path(__file__).resolve().parent.parent
VARIANTS = [(lang, target) for lang in ("en", "de") for target in ("bridge", "comp-bio", "ds-ml")]

SECTION_LABELS = {
    "en": {
        "profile": "PROFILE",
        "skills": "SKILLS",
        "experience": "EXPERIENCE",
        "projects": "SELECTED PROJECTS",
        "education": "EDUCATION",
        "publications": "PUBLICATIONS",
        "selected_publications": "SELECTED PUBLICATIONS",
        "awards": "AWARDS & CERTIFICATIONS",
        "languages": "LANGUAGES",
        "volunteer": "VOLUNTEER",
    },
    "de": {
        "profile": "PROFIL",
        "skills": "KENNTNISSE",
        "experience": "BERUFSERFAHRUNG",
        "projects": "AUSGEWÄHLTE PROJEKTE",
        "education": "AUSBILDUNG",
        "publications": "PUBLIKATIONEN",
        "selected_publications": "AUSGEWÄHLTE PUBLIKATIONEN",
        "awards": "AUSZEICHNUNGEN & ZERTIFIKATE",
        "languages": "SPRACHEN",
        "volunteer": "EHRENAMT",
    },
}

TARGET_KEYWORDS = {
    "bridge": ("GCP", "Python"),
    "comp-bio": ("HLA", "Snakemake", "MHCflurry", "100+"),
    "ds-ml": ("BigQueryML", "Python", "TensorFlow"),
}

# Curated one-page skill groups, all projected from canonical skill items.
SKILL_CATEGORY_LABELS = {
    "en": {
        "bridge": ["AI / ML", "Data & cloud", "Bioinformatics"],
        "comp-bio": ["Genomics", "Bioinformatics Workflows", "Immunoinformatics"],
        "ds-ml": ["Machine Learning", "Engineering", "Browser ML Delivery"],
    },
    "de": {
        "bridge": ["AI / ML", "Daten & Cloud", "Bioinformatik"],
        "comp-bio": ["Genomik", "Bioinformatik-Workflows", "Immunoinformatik"],
        "ds-ml": ["Machine Learning", "Engineering", "ML im Browser"],
    },
}


def _have(tool: str) -> bool:
    return shutil.which(tool) is not None


pytestmark = pytest.mark.skipif(
    not (_have("typst") and _have("pdftotext")),
    reason="needs typst + pdftotext (poppler) to build and inspect PDFs",
)


def _filename(lang: str, target: str) -> str:
    return f"cv-{lang}.pdf" if target == "bridge" else f"cv-{lang}-{target}.pdf"


def _outline_titles(items) -> list[str]:
    titles = []
    for item in items:
        if isinstance(item, list):
            titles.extend(_outline_titles(item))
        else:
            title = getattr(item, "title", None)
            if title:
                titles.append(str(title))
    return titles


def _link_counts(reader: PdfReader) -> tuple[int, int, set[str]]:
    external = internal = 0
    urls: set[str] = set()
    for page in reader.pages:
        for reference in page.get("/Annots", []):
            annotation = reference.get_object()
            if annotation.get("/Subtype") != "/Link":
                continue
            action = annotation.get("/A")
            if action is not None and action.get_object().get("/S") == "/URI":
                external += 1
                urls.add(str(action.get_object()["/URI"]))
            elif annotation.get("/Dest") is not None or (
                action is not None and action.get_object().get("/S") == "/GoTo"
            ):
                internal += 1
    return external, internal, urls


@pytest.fixture(scope="module", params=VARIANTS, ids=lambda pair: f"{pair[0]}-{pair[1]}")
def built_pdf(request):
    lang, target = request.param
    out = REPO_ROOT / "dist" / _filename(lang, target)
    if out.exists():
        out.unlink()
    result = subprocess.run(
        [sys.executable, "-m", "pdf.build", "--lang", lang, "--target", target],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"PDF build failed:\n{result.stderr}"
    assert out.exists(), f"expected {out} to be written"

    poppler = subprocess.run(
        ["pdftotext", str(out), "-"], check=True, capture_output=True, text=True
    ).stdout
    reader = PdfReader(out)
    pypdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return lang, target, out, reader, poppler, pypdf_text


def test_stock_cvs_use_supported_cloud_migration_wording(built_pdf):
    # The approved C2 correction retains integration support, not architecture ownership.
    lang, _, _, _, _, pypdf_text = built_pdf
    expected = {
        "en": "Cloud Migration: Supported integration of more than 1,000 analytical processes into Google Cloud.",
        "de": "Cloud-Migration: Unterstützung bei der Integration von über 1.000 analytischen Prozessen in Google Cloud.",
    }
    old_claim = {
        "en": "Architected the move of 1,000+ analytical processes",
        "de": "Architektur der GCP-Migration",
    }
    text = " ".join(pypdf_text.split())
    assert expected[lang] in text
    assert old_claim[lang] not in text


def _expected_headings(lang: str, target: str) -> list[str]:
    del target
    labels = SECTION_LABELS[lang]
    # Source-order extractors emit the left 62% column, then the right column.
    return [
        labels["experience"],
        labels["projects"],
        labels["profile"],
        labels["skills"],
        labels["education"],
        labels["publications"],
        labels["awards"],
        labels["languages"],
    ]


# CapHeight integer rounding contributes <=0.0046pt at 9.2pt; PDF coordinates
# contribute <0.001pt. This is a representation allowance, not an optical gap.
GEOMETRY_TOLERANCE_PT = 0.02


def _body_columns(page_width: float):
    """The approved frame: 13mm sides, 8mm gutter, and a 1.62:1 body grid."""
    margin, gutter = 13 * 72 / 25.4, 8 * 72 / 25.4
    left_end = margin + (page_width - 2 * margin - gutter) * 1.62 / 2.62
    return (margin, left_end), (left_end + gutter, page_width - margin)


def _section_geometry(lang: str, width: float, height: float, lines):
    headings = _expected_headings(lang, "")
    boxes = {}
    for heading in headings:
        matches = [box for words, box in lines if " ".join(word for word, _ in words) == heading]
        assert len(matches) == 1, f"missing, split, or duplicated native heading {heading!r}"
        boxes[heading] = matches[0]
    for chain, bounds in zip((headings[:2], headings[2:]), _body_columns(width), strict=True):
        for heading in chain:
            x_min, y_min, x_max, y_max = boxes[heading]
            assert abs(x_min - bounds[0]) <= GEOMETRY_TOLERANCE_PT, (heading, boxes[heading])
            assert x_min < x_max <= bounds[1] + GEOMETRY_TOLERANCE_PT
            assert 0 <= y_min < y_max <= height
        assert all(boxes[a][3] < boxes[b][1] for a, b in zip(chain, chain[1:])), (
            f"incoherent column section sequence: {chain}"
        )
    return boxes


def _geometric_heading_order(lang: str, width: float, height: float, lines):
    """Merge coherent semantic columns by independently extracted heading height."""
    boxes = _section_geometry(lang, width, height, lines)
    headings = _expected_headings(lang, "")
    left, right = list(headings[:2]), list(headings[2:])
    result = []
    while left or right:
        # Same-height headings retain the left-to-right page order.
        if not right or (left and boxes[left[0]][1] <= boxes[right[0]][1] + GEOMETRY_TOLERANCE_PT):
            result.append(left.pop(0))
        else:
            result.append(right.pop(0))
    return result


def _expected_poppler_headings(lang: str, pdf: Path) -> list[str]:
    width, height, lines = _bbox_lines(pdf, native_lines=True)
    return _geometric_heading_order(lang, width, height, lines)


def _pdf_baseline(cm, tm, page_height: float):
    """Transform a text baseline to the unrotated page's top-left coordinates."""
    assert abs(cm[1]) < 0.0001 and abs(cm[2]) < 0.0001
    assert abs(abs(cm[0]) - 1) < 0.0001 and abs(abs(cm[3]) - 1) < 0.0001
    x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
    y = page_height - (tm[4] * cm[1] + tm[5] * cm[3] + cm[5])
    return x, y


def _normalized_component_gap(spans, experience: str, projects: str, left_bounds):
    """Measure cap-frame top minus the complete preceding entry's baseline bottom.

    The zero-margin components use cap-height top edges and baseline bottom edges.
    Include the marker/date grid, not only evidence text: a one-line 9pt marker
    can extend below its 8.5pt text. Source-order bounds also expose overlapping
    trailing content instead of silently dropping it by a Y-coordinate filter.
    """
    indices = {}
    for label in (experience, projects):
        matches = [i for i, span in enumerate(spans) if span["text"] == label]
        assert len(matches) == 1, f"missing, split, or duplicated source heading {label!r}"
        indices[label] = matches[0]
    start, end = indices[experience], indices[projects]
    assert start < end, "Projects precedes Experience in the source stream"
    heading = spans[end]
    assert heading["cap_height"] is not None, "missing independent heading CapHeight"
    assert 0 < heading["cap_height"] < 1000
    preceding = spans[start + 1 : end]
    assert preceding, "empty Experience section"
    assert all(
        left_bounds[0] - GEOMETRY_TOLERANCE_PT
        <= span["x"]
        <= left_bounds[1] + GEOMETRY_TOLERANCE_PT
        for span in preceding
    ), "another column interrupts the source Experience section"
    top = heading["y"] - heading["cap_height"] / 1000 * heading["size"]
    return top - max(span["y"] for span in preceding)


def _experience_projects_component_gap(reader, lang: str):
    page = reader.pages[0]
    labels = SECTION_LABELS[lang]
    spans = []

    def collect(text, cm, tm, font, font_size):
        text = text.strip()
        if not text:
            return
        cap_height = None
        if text == labels["projects"]:
            assert font is not None, "heading has no font metrics"
            descendants = font.get("/DescendantFonts")
            face = descendants[0].get_object() if descendants else font
            descriptor = face["/FontDescriptor"].get_object()
            cap_height = float(descriptor["/CapHeight"])
        x, y = _pdf_baseline(cm, tm, float(page.mediabox.height))
        spans.append(
            {"text": text, "x": x, "y": y, "size": float(font_size), "cap_height": cap_height}
        )

    page.extract_text(visitor_text=collect)
    return _normalized_component_gap(
        spans,
        labels["experience"],
        labels["projects"],
        _body_columns(float(page.mediabox.width))[0],
    )


def _assert_heading_order(text: str, headings: list[str], extractor: str) -> None:
    # Match complete, standalone section lines: the clickable contents line also
    # mentions several section names and must never mask a shuffled body stream.
    lines = [line.strip() for line in text.splitlines()]
    positions = []
    for heading in headings:
        matches = [index for index, line in enumerate(lines) if line == heading]
        assert len(matches) == 1, (
            f"{extractor}: missing, split, or duplicated section label {heading!r}: {matches}"
        )
        positions.append(matches[0])
    assert positions == sorted(positions), f"{extractor}: wrong section order: {positions}"


def _proof_card_geometries(pdf: Path) -> list[tuple[float, float, float]]:
    """Read the two pale-blue project-card rounded rectangles from the page stream."""
    stream = PdfReader(pdf).pages[0].get_contents().get_data().decode("latin1")
    stream = " ".join(stream.split())
    geometries = []
    for marker in re.finditer("0.92941177 0.9490196 0.9607843 scn", stream):
        # Typst 0.14 and 0.15 place the fill command differently in the stream;
        # the rounded rectangle's first tall `l` segment is stable in both.
        path = stream[marker.end() : marker.end() + 800]
        segments = [(float(x), float(y)) for x, y in re.findall(r"([\d.]+) ([\d.]+) l", path)]
        tall = next(((x, y) for x, y in segments if y > 10), None)
        assert tall, "unrecognised project-card geometry"
        width, height = tall
        geometries.append((0.0, 0.0, width, height))
    return geometries


def test_project_cards_are_equal_height_and_naturally_padded(built_pdf):
    """Both backgrounds use the taller card's measured content, not a fixed spacer."""
    lang, target, pdf, _, _, _ = built_pdf
    cards = _proof_card_geometries(pdf)
    assert len(cards) == 2, f"{lang}/{target}: expected two project cards, got {cards}"
    assert cards[0][2] == pytest.approx(cards[1][2], abs=0.01)
    assert cards[0][3] == pytest.approx(cards[1][3], abs=0.01)
    if (lang, target) == ("en", "comp-bio"):
        # The released renderer used a gratuitous 56mm fixed card height.
        assert cards[0][3] < 56 * 72 / 25.4


def test_stock_project_descriptions_fill_both_cards_evenly(built_pdf):
    """The bilingual stock review asks for similar text fill, not just equal backgrounds."""
    lang, target, pdf, _, _, _ = built_pdf
    width, height, lines = _bbox_lines(pdf, native_lines=True)
    heading = _section_geometry(lang, width, height, lines)[SECTION_LABELS[lang]["projects"]]
    left, right = _body_columns(width)[0]
    middle = (left + right) / 2
    counts = [0, 0]
    for _, (x, y, _, bottom) in lines:
        # Only the description uses 7.8 pt here; exclude titles, source links and footer.
        if y > heading[3] and x < right and abs(bottom - y - 7.8) < GEOMETRY_TOLERANCE_PT:
            counts[int(x > middle)] += 1
    assert min(counts) > 0 and abs(counts[0] - counts[1]) <= 1, (lang, target, counts)


def test_experience_and_projects_have_a_consistent_boundary_gap(built_pdf):
    """S owns one 28pt component gap, not a fixed glyph-to-glyph distance."""
    lang, _, pdf, reader, _, _ = built_pdf
    width, height, lines = _bbox_lines(pdf, native_lines=True)
    _section_geometry(lang, width, height, lines)
    gap = _experience_projects_component_gap(reader, lang)
    assert gap == pytest.approx(28, abs=GEOMETRY_TOLERANCE_PT), (
        f"unexpected Experience/projects component gap: {gap:.5f}pt"
    )


def test_all_variants_are_one_page_flat_text_in_one_order(built_pdf):
    lang, target, pdf, reader, poppler, pypdf_text = built_pdf
    headings = _expected_headings(lang, target)

    assert len(reader.pages) == 1, f"{lang}/{target} grew to {len(reader.pages)} pages"
    assert reader.pages[0].mediabox.width == pytest.approx(595.276, abs=0.1)
    assert reader.pages[0].mediabox.height == pytest.approx(841.89, abs=0.1)
    for extractor, text in (("poppler", poppler), ("pypdf", pypdf_text)):
        assert len(text) > 800, f"{extractor}: PDF appears image-only or incomplete"
        assert "Jin-Ho Lee" in text
        assert "jinho.michael.lee@gmail.com" in text
        expected_order = (
            _expected_poppler_headings(lang, pdf) if extractor == "poppler" else headings
        )
        _assert_heading_order(text, expected_order, extractor)
        for keyword in TARGET_KEYWORDS[target]:
            assert keyword in text, f"{extractor}: missing target keyword {keyword!r}"

        expected_titles = {
            "bridge": "Data Scientist · Bioinformatician",
            "ds-ml": "Data Scientist · ML/AI Engineer",
            "comp-bio": "Computational Biologist · Bioinformatician",
        }
        title = expected_titles[target]
        lines = [line.strip() for line in text.splitlines()]
        role_marker = lines.index("ROLE / TARGET")
        role_title = next(line for line in lines[role_marker + 1 :] if line)
        assert role_title == title, (
            f"{extractor}: {lang}/{target} role-first title is not exact: {role_title!r}"
        )

        labels = SECTION_LABELS[lang]
        skill_region = text.split(labels["skills"], 1)[1].split(labels["education"], 1)[0]
        category_labels = SKILL_CATEGORY_LABELS[lang][target]
        # The German DS/ML wording request retains the English heading verbatim.
        if target == "ds-ml":
            assert skill_region.count("Machine Learning") == 1, extractor
            assert "Maschinelles Lernen" not in skill_region, extractor
        positions = [skill_region.index(label) for label in category_labels]
        if not (target == "ds-ml" and extractor == "poppler"):
            assert positions == sorted(positions), (
                f"{extractor}: wrong compact skills reading order: {positions}"
            )

        removed_languages = (
            ("French", "Italian") if lang == "en" else ("Französisch", "Italienisch")
        )
        assert all(language not in text for language in removed_languages)

    if lang == "en":
        assert "Jülich" in poppler and "Jülich" in pypdf_text
    else:
        assert any(ch in poppler for ch in "äöüßÄÖÜ")
        assert any(ch in pypdf_text for ch in "äöüßÄÖÜ")


def test_all_variants_build_deterministically(built_pdf):
    lang, target, out, _, _, _ = built_pdf
    first = out.read_bytes()
    result = subprocess.run(
        [sys.executable, "-m", "pdf.build", "--lang", lang, "--target", target],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"repeat PDF build failed:\n{result.stderr}"
    assert out.read_bytes() == first, f"{lang}/{target} PDF bytes are not deterministic"


def _page_text(pdf: Path, page: int) -> list[str]:
    """Non-empty, stripped lines of a single PDF page via Poppler."""
    text = subprocess.run(
        ["pdftotext", "-f", str(page), "-l", str(page), "-layout", str(pdf), "-"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [line.strip() for line in text.splitlines() if line.strip()]


def _bbox_lines(pdf: Path, *, native_lines: bool = False):
    html = subprocess.run(
        ["pdftotext", "-f", "1", "-l", "1", "-bbox-layout", str(pdf), "-"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return _bbox_rows(html, native_lines=native_lines)


def _bbox_rows(html: str, *, native_lines: bool = False):
    """Preserve native body lines; only masthead contacts need same-Y grid joining."""
    root = ET.fromstring(html)
    page = next(element for element in root.iter() if element.tag.endswith("page"))

    def words_in(element):
        return [
            (
                word.text or "",
                tuple(float(word.attrib[key]) for key in ("xMin", "yMin", "xMax", "yMax")),
            )
            for word in element.iter()
            if word.tag.endswith("word")
        ]

    rows: list[list[tuple[str, tuple[float, ...]]]] = []
    if native_lines:
        rows = [words_in(line) for line in page.iter() if line.tag.endswith("line")]
    else:
        # Retain the established contact-grid reconstruction unchanged.
        for word, box in sorted(words_in(page), key=lambda item: (item[1][1], item[1][0])):
            row = next(
                (candidate for candidate in rows if abs(candidate[0][1][1] - box[1]) < 0.2),
                None,
            )
            if row is None:
                rows.append([(word, box)])
            else:
                row.append((word, box))
    lines = []
    for row in rows:
        if not row:
            continue
        row.sort(key=lambda item: item[1][0])
        boxes = [box for _, box in row]
        lines.append(
            (
                row,
                (
                    min(b[0] for b in boxes),
                    min(b[1] for b in boxes),
                    max(b[2] for b in boxes),
                    max(b[3] for b in boxes),
                ),
            )
        )
    return float(page.attrib["width"]), float(page.attrib["height"]), lines


def _assert_separate_complete_aligned_contact_rows(pdf: Path) -> None:
    page_width, page_height, lines = _bbox_lines(pdf)
    expected = [
        ["Email", "jinho.michael.lee@gmail.com"],
        ["Based", "Mannheim,", "GER"],
        ["Web", "jinholee.is-a.dev"],
        ["LinkedIn", "·", "GitHub"],
    ]
    contact = []
    for words in expected:
        matches = [
            (line_words, box)
            for line_words, box in lines
            if [word for word, _ in line_words] == words
        ]
        assert len(matches) == 1, f"contact row is wrapped, merged, clipped, or missing: {words}"
        contact.append(matches[0])

    boxes = [box for _, box in contact]
    assert all(0 <= x_min < x_max <= page_width for x_min, _, x_max, _ in boxes)
    assert all(0 <= y_min < y_max <= page_height for _, y_min, _, y_max in boxes)
    assert all(boxes[index][3] < boxes[index + 1][1] for index in range(len(boxes) - 1)), (
        f"contact rows overlap or are not vertically separated: {boxes}"
    )

    # The three primary masthead rows have a deliberate breathing gap; the
    # social-links row retains the tighter legacy separation below them.
    primary_gaps = [boxes[index + 1][1] - boxes[index][3] for index in range(2)]
    assert all(gap >= 0.5 for gap in primary_gaps), primary_gaps
    # The three labeled rows share one label rail and one value rail. This catches
    # visually ragged fallback layouts even when extraction still finds all words.
    labeled_rows = contact[:3]
    label_x = [row[0][1][0] for row, _ in labeled_rows]
    value_x = [row[1][1][0] for row, _ in labeled_rows]
    assert max(label_x) - min(label_x) < 0.2, label_x
    assert max(value_x) - min(value_x) < 0.2, value_x


def test_all_variants_have_separate_complete_aligned_contact_rows(built_pdf):
    """Contact fields stay readable instead of wrapping into adjacent grid cells."""
    _, _, pdf, _, _, _ = built_pdf
    _assert_separate_complete_aligned_contact_rows(pdf)


def test_all_variants_have_outline_and_navigation_links(built_pdf):
    lang, target, _, reader, poppler, _ = built_pdf
    headings = _expected_headings(lang, target)
    assert reader.metadata.title == "Jin-Ho Lee — CV"
    assert reader.metadata.author == "Jin-Ho Lee"
    outline = [title.strip() for title in _outline_titles(reader.outline)]

    for heading in headings:
        assert heading in outline, f"missing bookmark {heading!r}; got {outline}"

    external, internal, urls = _link_counts(reader)
    assert external >= 8, "expected contact, project, and publication web links"
    assert internal == 0, "the approved one-page design has no visible contents strip"
    assert "https://orcid.org/0009-0001-8784-1771" in urls
    assert any(url.startswith("https://scholar.google.com/citations?") for url in urls)
    prefix = "https://jinholee.is-a.dev/de" if lang == "de" else "https://jinholee.is-a.dev"
    assert f"{prefix}/#publications" in urls
    if target == "comp-bio":
        assert {f"{prefix}/projects/{pid}/" for pid in ("L5", "L2", "L1")} <= urls
    assert "ORCID" in poppler and "Google Scholar" in poppler


def test_all_variants_embed_ibm_plex_sans(built_pdf):
    _, _, _, reader, _, _ = built_pdf
    fonts = reader.pages[0]["/Resources"]["/Font"].get_object()
    base_fonts = {str(reference.get_object().get("/BaseFont", "")) for reference in fonts.values()}
    assert base_fonts
    assert all("IBMPlexSans" in name for name in base_fonts), base_fonts


def test_main_evidence_uses_readable_type(built_pdf):
    lang, _, _, reader, _, _ = built_pdf
    anchor = "Cloud Migration:" if lang == "en" else "Cloud-Migration:"
    sizes: list[float] = []

    def collect(text, _cm, _tm, _font, font_size):
        if anchor in text:
            sizes.append(float(font_size))

    reader.pages[0].extract_text(visitor_text=collect)
    assert sizes, f"main evidence anchor {anchor!r} was not extractable"
    assert min(sizes) >= 8.5, f"main evidence fell below the 8.5pt readability floor: {sizes}"


def _text_ink_geometry(reader):
    """Actual font boxes and baselines, not nominal stack-gap declarations."""
    page = reader.pages[0]
    spans = []

    def collect(text, cm, tm, font, font_size):
        text = text.strip()
        if not text:
            return
        assert font is not None, "text has no independent font metrics"
        descendants = font.get("/DescendantFonts")
        face = descendants[0].get_object() if descendants else font
        descriptor = face["/FontDescriptor"].get_object()
        x, baseline = _pdf_baseline(cm, tm, float(page.mediabox.height))
        size = float(font_size)
        spans.append(
            {
                "text": text,
                "size": size,
                "baseline": baseline,
                "box": (
                    x,
                    baseline - float(descriptor["/Ascent"]) / 1000 * size,
                    baseline - float(descriptor["/Descent"]) / 1000 * size,
                ),
            }
        )

    page.extract_text(visitor_text=collect)
    return spans


def test_body_attachments_and_line_advance_are_readable(built_pdf):
    """A frame gap must leave visible air; Typst leading is not CSS line-height."""
    lang, _, _, reader, _, _ = built_pdf
    spans = _text_ink_geometry(reader)
    experience = next(
        i for i, span in enumerate(spans) if span["text"] == SECTION_LABELS[lang]["experience"]
    )
    projects = next(
        i for i, span in enumerate(spans) if span["text"] == SECTION_LABELS[lang]["projects"]
    )
    section = spans[experience + 1 : projects]
    role = next(span for span in section if span["size"] == 9.5)
    org_index = next(i for i, span in enumerate(section) if span["size"] == 7.8)
    org = section[org_index]
    marker = next(i for i in range(org_index + 1, len(section)) if section[i]["text"] == "•")
    next_marker = next(i for i in range(marker + 1, len(section)) if section[i]["text"] == "•")
    evidence = [span for span in section[marker + 1 : next_marker] if span["size"] == 8.5]
    assert evidence
    attachment = evidence[0]["box"][1] - org["box"][2]
    assert attachment >= 2, f"organization and first evidence are stacked: {attachment:.3f}pt"
    heading_clearance = role["box"][1] - spans[experience]["box"][2]
    assert heading_clearance >= 9, (
        f"heading and section body are cramped: {heading_clearance:.3f}pt"
    )
    baselines = sorted({round(span["baseline"], 4) for span in evidence})
    assert len(baselines) >= 2, (
        "expected the stock evidence paragraph to exercise multiline leading"
    )
    advances = [b - a for a, b in zip(baselines, baselines[1:])]
    assert min(advances) >= 8.5 * 1.35, f"evidence lines are too tightly led: {advances}"


def test_body_does_not_leave_a_quarter_page_before_footer(built_pdf):
    """Reject the reported quarter-page void, without stretching content to fill."""
    lang, _, _, reader, _, _ = built_pdf
    spans = _text_ink_geometry(reader)
    start = next(
        i for i, span in enumerate(spans) if span["text"] == SECTION_LABELS[lang]["experience"]
    )
    footer = next(i for i, span in enumerate(spans) if span["text"].startswith("JIN-HO LEE"))
    assert start < footer
    body_bottom = max(span["box"][2] for span in spans[start:footer])
    clearance = spans[footer]["box"][1] - body_bottom
    assert 12 <= clearance <= float(reader.pages[0].mediabox.height) * 0.20, (
        f"body/footer clearance is disproportionate or overlapping: {clearance:.2f}pt"
    )


def _image_xobjects(resources) -> list[str]:
    images: list[str] = []
    for name, reference in resources.get("/XObject", {}).items():
        xobject = reference.get_object()
        if xobject.get("/Subtype") == "/Image":
            images.append(str(name))
        nested = xobject.get("/Resources")
        if nested is not None:
            images.extend(_image_xobjects(nested.get_object()))
    return images


def test_stock_variants_are_photo_free(built_pdf):
    _, _, _, reader, _, _ = built_pdf
    images = _image_xobjects(reader.pages[0]["/Resources"].get_object())
    assert images == [], f"stock CV unexpectedly embeds raster image(s): {images}"


def test_all_variants_avoid_fragile_pdf_interactivity(built_pdf):
    _, _, _, reader, _, _ = built_pdf
    root = reader.trailer["/Root"]

    assert "/AcroForm" not in root
    assert "/OCProperties" not in root
    assert "/OpenAction" not in root
    assert "/AA" not in root
    names = root.get("/Names")
    assert names is None or "/JavaScript" not in names.get_object()
    forbidden_annotations = {"/RichMedia", "/Screen", "/Widget", "/Movie", "/Sound"}
    for page in reader.pages:
        assert "/AA" not in page
        for reference in page.get("/Annots", []):
            annotation = reference.get_object()
            assert annotation.get("/Subtype") not in forbidden_annotations
            action = annotation.get("/A")
            assert action is None or action.get_object().get("/S") != "/JavaScript"


# --- tailored exports (per-package tailoring.yaml) ------------------------------

# The DAiNA package's captain-approved tailoring wording: a longer comp-bio
# tagline plus one appended Mentoring bullet on the research entry. Without the
# tailored compaction the appended bullet is the stray first line of page two.
_TAILORED_TAGLINE = {
    "en": (
        "Computational biology / bioinformatics: hands-on NGS workflows on real-patient "
        "WES/NGS data (HLA typing, patient-specific cancer-target screening) and predicted "
        "splice-derived MHC-I neoepitope candidates."
    ),
    "de": (
        "Computational Biology / Bioinformatik: praktische NGS-Workflows mit realen "
        "Patient:innen-WES/NGS-Daten (HLA-Typisierung, patientenspezifisches "
        "Krebstarget-Screening) und vorhergesagte splice-abgeleitete "
        "MHC-I-Neoepitop-Kandidaten."
    ),
}

_TAILORED_BULLET = {
    "en": (
        "Mentoring: Co-selected two DAAD scholarship interns (CV and motivation-letter "
        "screening, interviews) with the supervisor."
    ),
    "de": (
        "Mentoring: Mitauswahl von zwei DAAD-geförderten Praktikumsplätzen (Sichtung von "
        "Lebenslauf und Motivationsschreiben, Interviews) gemeinsam mit dem Betreuer."
    ),
}


def _write_tailored_package(apps: Path, slug: str, lang: str) -> None:
    """Minimal applications/ package whose tailoring.yaml matches the DAiNA shape."""
    pkg = apps / slug
    pkg.mkdir(parents=True)
    (pkg / "application.yaml").write_text(f"language: {lang}\n", encoding="utf-8")
    (pkg / "cv-tailoring.md").write_text("variant: comp-bio\n", encoding="utf-8")
    (pkg / "tailoring.yaml").write_text(
        "profile:\n"
        "  comp-bio:\n"
        "    tagline:\n"
        f'      en: "{_TAILORED_TAGLINE["en"]}"\n'
        f'      de: "{_TAILORED_TAGLINE["de"]}"\n'
        "experience:\n"
        "  research:\n"
        "    append:\n"
        f'      - en: "{_TAILORED_BULLET["en"]}"\n'
        f'        de: "{_TAILORED_BULLET["de"]}"\n'
        "        refs: [L4]\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("lang", ["en", "de"])
def test_tailored_export_stays_one_page_and_keeps_extra_evidence(lang: str, tmp_path: Path):
    """Tailored wording remains visible without breaking the one-page contract."""
    apps = tmp_path / "applications"
    _write_tailored_package(apps, "daina-2026", lang)

    manifest = export_application_cv("daina-2026", apps_dir=apps)
    assert manifest["cv"]["variant"] == "comp-bio"
    assert manifest["cv"]["tailoring"]["applied"], "tailoring must be applied"
    pdf = apps / "daina-2026" / manifest["cv"]["pdf_path"]

    labels = SECTION_LABELS[lang]
    page1 = "\n".join(_page_text(pdf, 1))

    assert len(PdfReader(pdf).pages) == 1
    _assert_separate_complete_aligned_contact_rows(pdf)
    assert labels["experience"] in page1
    assert labels["projects"] in page1
    assert "Splice" in page1 and "HLA" in page1
    source_text = " ".join((PdfReader(pdf).pages[0].extract_text() or "").split()).replace(
        "- ", "-"
    )
    if lang == "en":
        assert "2015 prototype" in source_text
        assert "three HLA typing tools" in source_text
        assert "RNA-Seq data" in source_text
        assert "B.Sc. thesis project" not in source_text
    else:
        assert "Prototyp von 2015" in source_text
        assert "drei HLA-Typisierungsprogramme" in source_text
        assert "RNA-Seq-Daten" in source_text
        assert "B.Sc.-Thesisprojekt" not in source_text
    assert "DAAD" in page1, "appended bullet must remain visible"


def test_stock_cvs_omit_publication_status_labels(built_pdf):
    _, _, _, _, poppler, pypdf_text = built_pdf
    for text in (poppler, pypdf_text):
        assert "unpublished" not in text.lower()
        assert "unveröffentlicht" not in text.lower()


@pytest.mark.parametrize("lang", ["en", "de"])
def test_required_edits_reach_both_extractors(lang, tmp_path):
    """Tailoring intent: check the final text, not just the pre-compile projection."""
    package = tmp_path / "atlas"
    package.mkdir()
    (package / "application.yaml").write_text(f"language: {lang}\n", encoding="utf-8")
    (package / "cv-tailoring.md").write_text("variant: comp-bio\n", encoding="utf-8")
    (package / "tailoring.yaml").write_text(
        """profile:
  comp-bio:
    tagline: {en: Atlas mapping, de: Atlasprüfung, pdf: required}
experience:
  research:
    append:
      - {en: Survey review, de: Kartenabgleich, refs: [L4], pdf: required}
      - {en: HiddenDelta, de: HiddenDelta, refs: [L1], pdf: excluded}
      - {en: WebDelta, de: WebDelta, refs: [L2], pdf: web-only}
""",
        encoding="utf-8",
    )
    manifest = export_application_cv("atlas", apps_dir=tmp_path)
    assert len(manifest["cv"]["tailoring"]["applied"]) == 2
    pdf = package / manifest["cv"]["pdf_path"]
    poppler = subprocess.run(
        ["pdftotext", str(pdf), "-"], check=True, capture_output=True, text=True
    ).stdout
    reader = PdfReader(pdf)
    assert len(reader.pages) == 1
    expected = (
        ("Atlas mapping", "Survey review") if lang == "en" else ("Atlasprüfung", "Kartenabgleich")
    )
    for text in (poppler, reader.pages[0].extract_text()):
        assert all(phrase in " ".join(text.split()) for phrase in expected)
        assert "HiddenDelta" not in text and "WebDelta" not in text
