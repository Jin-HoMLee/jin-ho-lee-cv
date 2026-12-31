"""The one-page CV's external-link contract includes the displayed email address."""

import json
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from pypdf import PdfReader


@pytest.mark.skipif(
    not (shutil.which("typst") and shutil.which("pdftotext")),
    reason="needs typst and pdftotext to inspect the rendered contact row",
)
def test_cv_email_opens_the_displayed_address(tmp_path: Path):
    email = "alex+cv@example.org"
    data = {
        "personal": {
            "name": {"given": "Alex", "family": "Linden"},
            "headline": "Data Analyst",
            "email": email,
            "location": {"city": "Lindenburg", "country": "DE"},
            "links": {
                "website": "https://example.org/",
                "linkedin": "https://example.org/network",
                "github": "https://example.org/code",
            },
        },
        "pdf_layout": {"focus": {"title_lines": ["Data Analyst"], "subtitle": "Transit"}},
    }
    templates = tmp_path / "templates"
    templates.mkdir()
    source = Path(__file__).resolve().parents[1] / "pdf" / "templates" / "cv.typ"
    shutil.copyfile(source, templates / "cv.typ")
    cache = tmp_path / ".cache"
    cache.mkdir()
    (cache / "data.json").write_text(json.dumps(data), encoding="utf-8")

    pdf = tmp_path / "contact.pdf"
    subprocess.run(
        ["typst", "compile", "--jobs", "1", "--root", str(tmp_path), "-", str(pdf)],
        cwd=tmp_path,
        input='#import "templates/cv.typ": public-contact\n#public-contact',
        text=True,
        check=True,
        timeout=30,
    )
    bbox = subprocess.run(
        ["pdftotext", "-bbox", str(pdf), "-"], capture_output=True, check=True, timeout=10
    ).stdout
    words = [node for node in ET.fromstring(bbox).iterfind(".//{*}word") if node.text == email]
    assert len(words) == 1, "Expected one readable email address in the masthead"
    word = words[0]
    page = PdfReader(pdf).pages[0]
    # Poppler measures from the top; PDF annotations use the bottom-left origin.
    x = (float(word.attrib["xMin"]) + float(word.attrib["xMax"])) / 2
    y = float(page.mediabox.height) - (float(word.attrib["yMin"]) + float(word.attrib["yMax"])) / 2
    destinations = set()
    for reference in page.annotations or []:
        annotation = reference.get_object()
        if annotation["/Subtype"] != "/Link":
            continue
        left, bottom, right, top = annotation["/Rect"]
        if left <= x <= right and bottom <= y <= top:
            action = annotation["/A"]
            assert action["/S"] == "/URI"
            destinations.add(action["/URI"])
    assert destinations == {f"mailto:{email}"}
