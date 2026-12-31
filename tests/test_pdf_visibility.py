"""Tailoring contract: each required edit must reach its own PDF display field."""

from __future__ import annotations

import json
import shutil

import pytest
from ruamel.yaml import YAML

from pdf import build
from scripts import export_application as export
from scripts.content_loader import load_content


@pytest.fixture
def copies(tmp_path, monkeypatch):
    stock = shutil.copytree(build.REPO_ROOT / "content", tmp_path / "content")
    tailored = shutil.copytree(stock, tmp_path / "secret-copy")
    monkeypatch.setattr(build, "REPO_ROOT", tmp_path)
    return stock, tailored


def change(path, edit):
    yaml = YAML(typ="safe")
    data = yaml.load(path)
    edit(data)
    yaml.dump(data, path)


def args(tree, *fields, lang="en", target="comp-bio"):
    argv = ["--content-dir", str(tree), "--lang", lang, "--target", target, "--tailored"]
    for field in fields:
        argv.extend(["--expect-pdf-edit", field])
    return argv


def test_lead_loss_stops_before_cache_or_typst(copies, monkeypatch, capsys):
    stock, tree = copies
    cache = stock.parent / "pdf/.cache/data.json"
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b"prior")
    (stock.parent / ".typstversion").write_text("0.14.2")
    change(
        tree / "profile.en.yaml",
        lambda d: d["variants"]["comp-bio"].update(lead_paragraph="SecretDelta"),
    )
    monkeypatch.setattr(build.subprocess, "run", lambda *a, **k: pytest.fail("started Typst"))
    monkeypatch.setattr(build.Path, "write_text", lambda *a, **k: pytest.fail("cache written"))
    assert build.main(args(tree, "profile.lead_paragraph")) == 2
    assert cache.read_bytes() == b"prior"
    assert capsys.readouterr().err == "PDF edit: profile not-displayed; check profile.tagline.\n"


@pytest.mark.parametrize("lang", ["en", "de"])
@pytest.mark.parametrize("target", ["bridge", "ds-ml", "comp-bio"])
def test_each_display_contribution(copies, lang, target):
    stock, tree = copies
    wording = "Atlas mapping" if lang == "en" else "Atlasprüfung"

    def selected(d):
        return d if target == "bridge" else d["variants"][target]

    change(tree / f"profile.{lang}.yaml", lambda d: selected(d).update(tagline=wording))
    change(tree / "personal.yaml", lambda d: selected(d)["headline"].update({lang: wording}))

    def edit_bullets(data):
        for entry in data:
            if entry["id"] == "cintellic":
                for bullet in entry["bullets"]:
                    if bullet["refs"] in (["C2"], ["C1", "C2"]):
                        bullet[lang] = wording

    change(tree / "experience.yaml", edit_bullets)
    before = load_content(stock, lang=lang, target=target, web_projection=True)

    def prepare(*fields):
        return build._prepare_data_from_args(
            build._parse_args(args(tree, *fields, lang=lang, target=target))
        )

    good = ("profile.tagline", "personal.headline", "experience.cintellic.C2")
    data = prepare(*good)
    assert data["pdf_layout"]["profile"] == wording
    assert data["personal"]["headline"] == wording
    assert data == build.prepare_data(tree, private_path=None, lang=lang, target=target)
    assert load_content(stock, lang=lang, target=target, web_projection=True) == before
    for hidden in ("profile.lead_paragraph", "experience.cintellic.C1+C2"):
        with pytest.raises(build.VisibilityError):
            prepare(*good, hidden)


@pytest.mark.parametrize(
    "lang,marker", [("en", " Maintains a public"), ("de", " Pflegt eine öffentliche")]
)
def test_trimmed_edits(copies, lang, marker):
    stock, tree = copies
    for directory, suffix in [(stock, "old"), (tree, "new")]:
        change(
            directory / f"profile.{lang}.yaml",
            lambda d, suffix=suffix: d.update(tagline="Atlas" + marker + suffix),
        )
    parsed = build._parse_args(args(tree, "profile.tagline", lang=lang, target="bridge"))
    with pytest.raises(build.VisibilityError):
        build._prepare_data_from_args(parsed)
    change(tree / f"profile.{lang}.yaml", lambda d: d.update(tagline="Delta" + marker + "new"))
    with pytest.raises(build.VisibilityError):
        build._prepare_data_from_args(parsed)


@pytest.mark.parametrize(
    "field",
    [
        "profile.tagline",
        "personal.headline",
        "projects.L2.short_description",
        "secret-key",
        "experience.secret-entry.C2",
    ],
)
def test_overridden_wrong_language_unused_and_unknown(copies, field, capsys):
    _, tree = copies
    change(tree / "profile.en.yaml", lambda d: d.update(tagline="SecretDelta"))
    change(
        tree / "personal.yaml",
        lambda d: d["variants"]["comp-bio"]["headline"].update(de="SecretDelta"),
    )
    change(tree / "projects/L2.en.yaml", lambda d: d.update(short_description="SecretDelta"))
    assert build.main(args(tree, field)) == 2
    output = capsys.readouterr()
    assert not output.out and "PDF edit:" in output.err and "secret" not in output.err.lower()


def test_joint_project_and_missing_baseline(copies, capsys):
    stock, tree = copies
    change(tree / "projects/L1.en.yaml", lambda d: d.update(summary="Atlas mapping"))
    argv = args(tree, "projects.L1.summary")
    proofs = build._prepare_data_from_args(build._parse_args(argv))["pdf_layout"]["proofs"]
    (joint,) = [proof for proof in proofs if set(proof["source_ids"]) == {"L1", "L2"}]
    assert joint["text"].endswith("Atlas mapping")
    assert build.main(args(tree, "projects.L1.summary", "projects.L2.summary")) == 2
    (stock / "personal.yaml").unlink()
    assert build.main(argv) == 2
    assert "baseline-unavailable" in capsys.readouterr().err


def test_export_checks_requested_values(copies, capsys, monkeypatch):
    stock, _ = copies
    package = stock.parent / "packages/atlas"
    package.mkdir(parents=True)
    (package / "application.yaml").write_text("language: en\n")
    (package / "tailoring.yaml").write_text(
        "projects:\n  L1:\n    outcome: {en: SecretDelta, de: Atlas, pdf: required}\n"
    )
    monkeypatch.setattr(build.subprocess, "run", lambda *a, **k: pytest.fail("started Typst"))
    with pytest.raises(RuntimeError, match="pdf.build exited"):
        export.export_application_cv("atlas", apps_dir=package.parent)
    assert "SecretDelta" not in capsys.readouterr().err
    assert not (package / "attachment-manifest.yaml").exists()


def test_explicit_intent_is_bound_to_original_wording(copies, capsys):
    _, tree = copies
    change(
        tree / "profile.en.yaml", lambda d: d["variants"]["comp-bio"].update(tagline="Other change")
    )
    requested = build.PdfEdit("profile.tagline", "SecretDelta")
    assert build.main(args(tree), expected_edits=[requested]) == 2
    assert capsys.readouterr().err == "PDF edit: profile.tagline requested-text-mismatch\n"


def test_export_exclusions_and_required_append(copies, capsys):
    stock, _ = copies
    edits = {
        "profile": {"comp-bio": {"tagline": {"en": "Atlas", "de": "Karte", "pdf": "required"}}},
        "projects": {"L1": {"outcome": {"en": "Web only", "de": "Nur online", "pdf": "web-only"}}},
        "experience": {
            "research": {
                "append": [{"refs": ["L4"], "en": "Survey", "de": "Erhebung", "pdf": "required"}]
            },
            "independent": {
                "append": [{"refs": ["D4"], "en": "Hidden", "de": "Ausgelassen", "pdf": "excluded"}]
            },
        },
    }
    tree, applied = export.apply_overrides(stock, edits)
    try:
        assert [item["kind"] for item in applied] == ["profile_tagline", "experience_bullet"]
        parsed = build._parse_args(args(tree, lang="de"))

        def prepare():
            return build._prepare_data_from_args(
                parsed, expected_edits=export._pdf_intent(edits, "de", "comp-bio")
            )

        layout = prepare()["pdf_layout"]
        assert layout["profile"] == "Karte"
        bullets = [text for row in layout["experience"] for text in row["bullets"]]
        assert "Erhebung" in bullets and "Ausgelassen" not in bullets
        assert not capsys.readouterr().err
        edits["experience"]["independent"]["append"][0]["pdf"] = "required"
        with pytest.raises(build.VisibilityError):
            prepare()
    finally:
        shutil.rmtree(tree.parent)


@pytest.mark.parametrize("intent", ["excluded", "web-only"])
def test_omissions_leave_stock_copy_and_audit_unchanged(copies, intent):
    stock, _ = copies
    wording = {"en": "HiddenDelta", "de": "Ausgelassen", "pdf": intent}
    tree, applied = export.apply_overrides(
        stock,
        {
            "profile": {"bridge": {"tagline": wording}},
            "projects": {"L1": {"outcome": wording}},
            "experience": {"research": {"append": [dict(wording, refs=["L1"])]}},
        },
    )
    try:
        for path in (
            "profile.en.yaml",
            "profile.de.yaml",
            "projects/L1.en.yaml",
            "projects/L1.de.yaml",
            "experience.yaml",
        ):
            assert (tree / path).read_bytes() == (stock / path).read_bytes()
        assert applied == []
    finally:
        shutil.rmtree(tree.parent)


def test_required_headline_rejects_language_fallback(copies):
    _, tree = copies
    change(tree / "personal.yaml", lambda d: d.update(headline={"en": "Atlas mapping"}))
    with pytest.raises(build.VisibilityError, match="personal.headline missing-language"):
        build._prepare_data_from_args(
            build._parse_args(args(tree, "personal.headline", target="bridge", lang="de"))
        )


@pytest.mark.parametrize(
    "target,other,ref", [("ds-ml", "cintellic", "C1"), ("bridge", "neuefische", "D1")]
)
def test_displayed_bullets_can_exchange_wording(copies, target, other, ref):
    _, tree = copies

    def exchange(entries):
        by_source = {
            (entry["id"], tuple(b["refs"])): b for entry in entries for b in entry["bullets"]
        }
        left, right = by_source["cintellic", ("C2",)], by_source[other, (ref,)]
        left["en"], right["en"] = right["en"], left["en"]

    change(tree / "experience.yaml", exchange)
    parsed = build._parse_args(
        args(tree, "experience.cintellic.C2", f"experience.{other}.{ref}", target=target)
    )
    result = build._prepare_data_from_args(parsed)
    assert result == build.prepare_data(tree, lang="en", target=target, private_path=None)


def test_invalid_intent_hint(copies, monkeypatch, capsys):
    stock, _ = copies
    package = stock.parent / "packages/atlas"
    package.mkdir(parents=True)
    monkeypatch.setenv("APPLICATIONS_DIR", str(package.parent))
    (package / "application.yaml").write_text("language: en\n")
    (package / "tailoring.yaml").write_text(
        "profile:\n  bridge:\n    tagline: {en: Atlas, de: Karte, pdf: SecretDelta}\n"
    )
    assert export.main(["atlas"]) == 1
    assert (
        capsys.readouterr().err
        == "PDF edit: profile.tagline invalid-intent; use required, web-only or excluded.\n"
    )


def test_legacy_warning_includes_explicit_case_not_directory(copies, monkeypatch, capsys):
    stock, tree = copies
    case = stock.parent / "case.json"
    case.write_text(
        json.dumps(
            {
                "case": "atlas",
                "subtitle": "Karte",
                "cintellic_bullets": [
                    {"source_refs": refs, "text": "Atlas"}
                    for refs in [["C1"], ["C2"], ["C1", "C2"]]
                ],
            }
        )
    )

    def stop_before_compile(**kwargs):
        raise StopIteration

    monkeypatch.setattr(build, "_check_typst_version", stop_before_compile)
    for options, warning in [
        ([], False),
        (["--content-dir", str(tree)], False),
        (args(tree), True),
        (
            [
                "--lang",
                "de",
                "--target",
                "ds-ml",
                "--exclusive-case-input",
                str(case),
                "--expected-case-id",
                "atlas",
            ],
            True,
        ),
    ]:
        with pytest.raises(StopIteration):
            build.main(options)
        assert ("visibility unverified" in capsys.readouterr().err) == warning
