"""CV cache contract: preserve bilingual text across host encodings and line endings."""

import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
import warnings

import pytest

from pdf import build


def _build(root, lang, data):
    with (
        patch.object(build, "REPO_ROOT", root),
        patch.object(build, "_check_typst_version"),
        patch.object(build, "_prepare_data_from_args", return_value=data),
        patch.object(build.subprocess, "run") as compile_pdf,
        warnings.catch_warnings(),
    ):
        compile_pdf.return_value.returncode = 0
        warnings.simplefilter("error", EncodingWarning)
        status = build.main(["--lang", lang])
        if status:
            compile_pdf.assert_not_called()
        return status


def _check_values(raw, expected):
    assert json.loads(raw.decode("utf-8", errors="strict")) == expected


@pytest.mark.parametrize(
    ("lang", "name", "headline"),
    [("en", "Zoë Weiß", "— “Data” → Leeds"), ("de", "Éva Müller", "– „Größe“ → Köln")],
)
@pytest.mark.parametrize("line_break", ["\n", "\r\n"])
def test_cache_bytes(tmp_path, lang, name, headline, line_break):
    data = {"personal": {"name": name, "headline": line_break + headline}}
    assert _build(tmp_path, lang, data) == 0
    raw = (tmp_path / "pdf/.cache/data.json").read_bytes()
    escaped = r"\r\n" if line_break == "\r\n" else r"\n"
    expected = (
        '{\n  "personal": {\n'
        f'    "name": "{name}",\n'
        f'    "headline": "{escaped}{headline}"\n'
        "  }\n}"
    )
    assert raw == expected.encode("utf-8")
    _check_values(raw, data)
    _check_values(raw.replace(b"\n", b"\r\n"), data)
    with pytest.raises(UnicodeDecodeError):
        _check_values(raw.replace(name.encode(), b"\xff"), data)
    with pytest.raises(AssertionError):
        _check_values(raw.replace(name.encode(), b"Other"), data)


def test_cache_does_not_depend_on_default_encoding(tmp_path):
    # Python only enables EncodingWarning at startup, even on UTF-8 hosts.
    subprocess.run(
        [
            sys.executable,
            "-X",
            "warn_default_encoding",
            "-c",
            "import runpy, sys; from pathlib import Path; "
            "build = runpy.run_path(sys.argv[1])['_build']; "
            "sys.exit(build(Path(sys.argv[2]), 'en', {'name': 'Zoë Weiß'}))",
            __file__,
            str(tmp_path),
        ],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )


@pytest.mark.parametrize("failure", ["directory", "file", "encoding"])
def test_cache_failure_stops_before_compile(tmp_path, capsys, failure):
    cache = tmp_path / "pdf/.cache"
    if failure == "directory":
        cache.parent.touch()
    elif failure == "file":
        (cache / "data.json").mkdir(parents=True)
    name = "sentinel" + ("\ud800" if failure == "encoding" else "")
    assert _build(tmp_path, "de", {"personal": {"name": name}}) == 2
    assert capsys.readouterr() == ("", "CV cache write failed\n")
