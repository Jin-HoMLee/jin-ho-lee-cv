"""The cover-letter PDF puts the resolved greeting between the subject and body."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from pypdf import PdfReader

TEMPLATES = Path(__file__).resolve().parents[1] / "pdf" / "templates"


@pytest.mark.skipif(shutil.which("typst") is None, reason="needs typst to compile the PDF")
@pytest.mark.parametrize(
    ("lang", "recipient", "subject", "salutation", "body", "closing"),
    [
        (
            "en",
            {"name": "Dr. Robin Field", "company": "Example Transit Lab"},
            "Application for the data analyst role",
            "Dear Dr. Robin Field,",
            "I would like to help your team improve its timetable data.",
            "Sincerely,",
        ),
        (
            "de",
            None,
            "Bewerbung als Datenanalystin",
            "Sehr geehrte Damen und Herren,",
            "ich möchte Ihr Team bei der Analyse von Fahrplandaten unterstützen.",
            "Mit freundlichen Grüßen",
        ),
    ],
    ids=["named-en", "generic-de"],
)
def test_cover_letter_pdf_places_resolved_salutation_before_body(
    tmp_path, lang, recipient, subject, salutation, body, closing
):
    """The cover-letter skill promises a greeting in the rendered business letter."""
    templates = tmp_path / "templates"
    templates.mkdir()
    for name in ("cover-letter.typ", "attachment.typ"):
        shutil.copyfile(TEMPLATES / name, templates / name)
    cache = tmp_path / ".cache"
    cache.mkdir()
    (cache / "letter.json").write_text(
        json.dumps(
            {
                "personal": {
                    "name": {"given": "Alex", "family": "Linden"},
                    "monogram": "AL",
                    "headline": "Data Analyst" if lang == "en" else "Datenanalystin",
                    "email": "alex.linden@example.org",
                    "links": {},
                },
                "letter": {
                    "date_display": "June 3, 2026" if lang == "en" else "3. Juni 2026",
                    "include_phone": False,
                    "recipient": recipient,
                    "subject": subject,
                    "salutation": salutation,
                    "body_blocks": [
                        {"type": "paragraph", "spans": [{"text": body, "bold": False}]}
                    ],
                    "closing": closing,
                    "signer_name": "Alex Linden",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    pdf = tmp_path / f"letter-{lang}.pdf"
    compile_result = subprocess.run(
        [
            "typst",
            "compile",
            "--root",
            str(tmp_path),
            "--input",
            f"lang={lang}",
            str(templates / "cover-letter.typ"),
            str(pdf),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert compile_result.returncode == 0, compile_result.stderr
    lines = [
        " ".join(line.split())
        for page in PdfReader(pdf).pages
        for line in page.extract_text(extraction_mode="layout").splitlines()
        if line.strip()
    ]
    start = lines.index(subject)
    assert lines[start : start + 3] == [subject, salutation, body]
