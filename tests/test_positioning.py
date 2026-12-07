"""Regression assertions for the Phase 8a positioning copy.

These guard the "Bioinformatics · Data Science" repositioning: the tagline and
profile body must lead with the data-science + cancer-genomics differentiator,
and the cloud-migration work must be demoted to the second profile paragraph.
"""

from __future__ import annotations

from scripts.content_loader import load_content


def test_en_tagline_leads_with_data_science(content_dir):
    profile = load_content(content_dir, lang="en")["profile"]
    assert profile["tagline"].startswith("Data Scientist")
    assert "bioinformatics roots" in profile["tagline"]
    assert "GCP" in profile["tagline"]
    # The visible profile is role-first; target-specific biological detail lives in comp-bio.
    assert "cancer-genomics" not in profile["tagline"]
    assert "Bioinformatics Engineer specializing" not in profile["tagline"]


def test_en_profile_body_is_two_paragraphs_led_by_differentiator(content_dir):
    paragraphs = load_content(content_dir, lang="en")["profile"]["paragraphs"]
    assert len(paragraphs) == 2
    # cloud-migration work is demoted out of the opening paragraph
    assert "Google Cloud" not in paragraphs[0]
    assert "Google Cloud" in paragraphs[1]


def test_de_tagline_leads_with_data_science(content_dir):
    profile = load_content(content_dir, lang="de")["profile"]
    assert profile["tagline"].startswith("Data Scientist")
    assert "Bioinformatik" in profile["tagline"]
    assert "Krebsgenomik" not in profile["tagline"]


def test_de_profile_body_is_two_paragraphs_led_by_differentiator(content_dir):
    paragraphs = load_content(content_dir, lang="de")["profile"]["paragraphs"]
    assert len(paragraphs) == 2
    assert "Google Cloud" not in paragraphs[0]
    assert "Google Cloud" in paragraphs[1]


def test_headline_leads_with_the_role_sought(content_dir):
    headline = load_content(content_dir)["personal"]["headline"]
    assert headline["en"] == "Data Scientist · ML/AI Engineer"
    assert headline["de"] == "Data Scientist · ML/AI Engineer"
