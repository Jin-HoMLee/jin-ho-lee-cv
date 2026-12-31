"""PDF build orchestrator: load content → resolve langs → serialize JSON → compile Typst."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from pdf.projection import build_one_page_layout, project_pdf_content
from pdf.visibility import PdfEdit, VisibilityError, verify_edits
from scripts.content_loader import TARGETS, load_content
from scripts.langstring import resolve_langstrings
from scripts.publications import format_publication_summary, publication_mode

REPO_ROOT = Path(__file__).resolve().parent.parent


def _private_yaml_path() -> Path:
    """Path to the private overlay. `CV_PRIVATE_YAML` overrides the default so
    tests can point at a temp file instead of the real content.private/."""
    override = os.environ.get("CV_PRIVATE_YAML")
    return Path(override) if override else REPO_ROOT / "content.private" / "private.yaml"


def _forward_native_stream(fd: int, data: bytes | None) -> None:
    """Forward original child bytes to the enclosing producer's retained sink."""
    remaining = memoryview(data or b"")
    while remaining:
        written = os.write(fd, remaining)
        if written <= 0:
            raise OSError("native stream forwarding stopped")
        remaining = remaining[written:]


def _check_typst_version(
    *,
    retain_child_streams: bool = False,
    version_file: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float = 15.0,
) -> None:
    """Warn on mismatch; explicit case builds also retain binary diagnostics.

    Warnings do not prevent compilation. A failed or mismatched check must not
    be treated by the caller as verified native-tool acceptance.
    """
    pinned_file = version_file if version_file is not None else REPO_ROOT / ".typstversion"
    if not pinned_file.exists():
        return
    pinned = pinned_file.read_text().strip()

    if retain_child_streams:
        try:
            result = subprocess.run(
                ["typst", "--version"], capture_output=True, check=False, timeout=timeout, env=env
            )
        except subprocess.TimeoutExpired as exc:
            _forward_native_stream(1, exc.stdout)
            _forward_native_stream(2, exc.stderr)
            print("warning: typst version check timed out; continuing unverified.", file=sys.stderr)
            return
        except OSError as exc:
            print(
                f"warning: typst version check could not start ({type(exc).__name__}); "
                "continuing unverified.",
                file=sys.stderr,
            )
            return
        _forward_native_stream(1, result.stdout)
        _forward_native_stream(2, result.stderr)
        if result.returncode != 0:
            print(
                f"warning: typst version check exited {result.returncode}; continuing unverified.",
                file=sys.stderr,
            )
            return
        tokens = (result.stdout or b"").decode("utf-8", errors="replace").split()
    else:
        # Keep the ordinary stock check's invocation and warning/continue policy.
        try:
            result = subprocess.run(
                ["typst", "--version"], capture_output=True, text=True, check=False
            )
        except FileNotFoundError:
            return  # the compile call will surface a missing Typst executable
        if result.returncode != 0:
            return
        tokens = result.stdout.split()

    if len(tokens) < 2:
        if retain_child_streams:
            print(
                "warning: typst version response is unusable; continuing unverified.",
                file=sys.stderr,
            )
        return
    installed = tokens[1]
    if installed != pinned:
        print(
            f"warning: typst version mismatch (pinned: {pinned}, installed: {installed}). "
            "Build may differ from canonical.",
            file=sys.stderr,
        )


def _to_serializable(obj: Any) -> Any:
    """Recursively convert dataclasses and tuples to JSON-safe structures."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {k: _to_serializable(v) for k, v in dataclasses.asdict(obj).items()}
    if isinstance(obj, tuple):
        return [_to_serializable(item) for item in obj]
    if isinstance(obj, list):
        return [_to_serializable(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _to_serializable(v) for k, v in obj.items()}
    return obj


def _pdf_filename(lang: str, target: str) -> str:
    """Output filename; bridge is unsuffixed so existing links don't break."""
    return f"cv-{lang}.pdf" if target == "bridge" else f"cv-{lang}-{target}.pdf"


def prepare_data(
    content_dir: Path,
    *,
    private_path: Path | None,
    lang: str,
    target: str = "bridge",
    require_headline_language: bool = False,
    exclusive_case: bool = False,
    exclusive_subtitle: str | None = None,
    exclusive_cintellic_bullets: dict[tuple[str, ...], str] | None = None,
) -> dict[str, Any]:
    """Load content and return the concise, target-aware application-PDF view.

    Canonical source records remain untouched. The PDF reuses the concise Skills
    projection used by the web, then selects relevant experience and secondary
    detail. Computational Biology renders three representative publications plus
    derived totals; the other targets render only the derived aggregate.
    """
    raw = load_content(
        content_dir,
        private_path=private_path,
        lang=lang,
        target=target,
        web_projection=True,
    )
    if require_headline_language and (
        not isinstance(raw["personal"].get("headline"), dict)
        or lang not in raw["personal"]["headline"]
    ):
        raise VisibilityError("personal.headline missing-language")
    raw = project_pdf_content(raw, target=target, lang=lang)
    all_publications = raw["publications"]
    resolved = resolve_langstrings(raw, lang=lang)
    sections = resolved["labels"]["sections"]
    pub_labels = resolved["labels"]["publications"]

    mode = "selected" if target == "comp-bio" else publication_mode(target)
    resolved["publications_mode"] = mode
    resolved["publications_heading"] = (
        pub_labels["selected_heading"] if mode == "selected" else sections["publications"]
    )
    summary_template = (
        pub_labels["selected_summary"] if mode == "selected" else pub_labels["pdf_summary"]
    )
    resolved["publications_summary"] = format_publication_summary(
        summary_template, all_publications
    )
    resolved["publications_pointer"] = pub_labels["full_list_pointer"]

    if mode == "selected":
        resolved["publications"] = resolved.pop("selected_publications")
    else:
        resolved.pop("selected_publications", None)
        resolved["publications"] = []

    links = resolved["personal"]["links"]
    website = links["website"].rstrip("/")
    web_path = "/de/#publications" if lang == "de" else "/#publications"
    link_labels = pub_labels["link_labels"]
    resolved["publication_links"] = [
        {"label": link_labels["orcid"], "url": links["orcid"]},
        {"label": link_labels["google_scholar"], "url": links["googlescholar"]},
        {"label": link_labels["web_cv"], "url": website + web_path},
    ]
    resolved["pdf_layout"] = build_one_page_layout(
        resolved,
        target=target,
        lang=lang,
        exclusive_case=exclusive_case,
        exclusive_subtitle=exclusive_subtitle,
        exclusive_cintellic_bullets=exclusive_cintellic_bullets,
    )
    return _to_serializable(resolved)


class CaseInputError(ValueError):
    """An explicitly selected external case input is invalid; never use stock fallback."""


_CASE_CINTELLIC_REF_SETS = {("C1",), ("C2",), ("C1", "C2")}


def _load_exclusive_case_input(
    path: str, *, target: str, lang: str, expected_case_id: str
) -> dict[str, Any]:
    if target != "ds-ml" or lang != "de":
        raise CaseInputError("case input is supported only for German ds-ml")
    if not isinstance(expected_case_id, str) or not expected_case_id.strip():
        raise CaseInputError("an independent non-empty expected case identifier is required")
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise CaseInputError("case input must be readable UTF-8 JSON") from None
    if not isinstance(payload, dict) or set(payload) != {"case", "subtitle", "cintellic_bullets"}:
        raise CaseInputError("case input has invalid root fields")
    if payload["case"] != expected_case_id:
        raise CaseInputError("case input does not match the independent expected identifier")
    subtitle = payload["subtitle"]
    if not isinstance(subtitle, str) or not subtitle.strip():
        raise CaseInputError("case subtitle must be non-empty text")
    items = payload["cintellic_bullets"]
    if not isinstance(items, list):
        raise CaseInputError("case bullets must be a list")
    bullets: dict[tuple[str, ...], str] = {}
    for item in items:
        if not isinstance(item, dict) or set(item) != {"source_refs", "text"}:
            raise CaseInputError("case bullet has invalid fields")
        refs, text = item["source_refs"], item["text"]
        if (
            not isinstance(refs, list)
            or not refs
            or not all(isinstance(ref, str) for ref in refs)
            or len(refs) != len(set(refs))
            or not isinstance(text, str)
            or not text.strip()
        ):
            raise CaseInputError(
                "case bullet must have unique source references and non-empty text"
            )
        key = tuple(sorted(refs))
        if key not in _CASE_CINTELLIC_REF_SETS or key in bullets:
            raise CaseInputError("case bullet reference set is unknown or repeated")
        bullets[key] = text
    if set(bullets) != _CASE_CINTELLIC_REF_SETS:
        raise CaseInputError("case input must supply each of the three reference sets exactly once")
    return {
        "exclusive_case": True,
        "exclusive_subtitle": subtitle,
        "exclusive_cintellic_bullets": bullets,
    }


def _prepare_data_from_args(
    args: argparse.Namespace,
    *,
    content_dir: Path | None = None,
    private_path: Path | None = None,
    expected_edits: list[PdfEdit] | None = None,
) -> dict[str, Any]:
    has_case = args.exclusive_case_input is not None
    if has_case != (args.expected_case_id is not None):
        raise CaseInputError(
            "case input and independent expected case identifier are required together"
        )
    case_input = (
        _load_exclusive_case_input(
            args.exclusive_case_input,
            target=args.target,
            lang=args.lang,
            expected_case_id=args.expected_case_id,
        )
        if has_case
        else {}
    )
    content_dir = content_dir or (
        Path(args.content_dir) if args.content_dir else REPO_ROOT / "content"
    )
    if private_path is None and args.private:
        private_path = _private_yaml_path()
    options = dict(private_path=private_path, lang=args.lang, target=args.target, **case_input)
    if not args.expect_pdf_edit and not expected_edits:
        return prepare_data(content_dir, **options)

    if args.lang not in ("en", "de"):
        raise VisibilityError("unsupported language")
    edits = [PdfEdit(field) for field in args.expect_pdf_edit] + (expected_edits or [])
    options["require_headline_language"] = any(edit.field == "personal.headline" for edit in edits)
    try:
        stock = prepare_data(REPO_ROOT / "content", **options)
    except Exception:
        raise VisibilityError("baseline-unavailable") from None
    try:
        data = prepare_data(content_dir, **options)
        verify_edits(edits, stock, data, lang=args.lang, target=args.target, case_input=case_input)
    except VisibilityError:
        raise
    except Exception:
        raise VisibilityError("unmappable") from None
    return data


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    class BuildParser(argparse.ArgumentParser):
        def error(self, message):
            # argparse normally repeats untrusted field selectors and their values.
            super().error("invalid build options")

    p = BuildParser(
        prog="pdf.build",
        description="Render the CV PDF via Typst.",
    )
    p.add_argument("--lang", default="en", help="Language code (default: en)")
    p.add_argument(
        "--target",
        default="bridge",
        choices=list(TARGETS),
        help="Positioning target (default: bridge)",
    )
    p.add_argument(
        "--content-dir",
        default=None,
        help=(
            "Override the content tree to load (e.g. a per-position tailoring "
            "temp copy). Defaults to the repository content/."
        ),
    )
    p.add_argument(
        "--expect-pdf-edit",
        action="append",
        default=[],
        metavar="FIELD",
        help="Require this source field in the PDF (repeatable; no wording).",
    )
    p.add_argument(
        "--tailored",
        action="store_true",
        help=(
            "Mark this build as a per-position tailored export (content from a "
            "tailoring temp copy). Tightens the comp-bio layout one step further "
            "so appended tailor bullets keep the complete Experience section on "
            "page one. Default: off (general variants are unaffected)."
        ),
    )
    p.add_argument(
        "--exclusive-case-input",
        default=None,
        help="External case JSON for a German ds-ml projection; requires --expected-case-id.",
    )
    p.add_argument(
        "--expected-case-id",
        default=None,
        help="Independent accepted case identifier; required iff --exclusive-case-input is supplied.",
    )
    p.add_argument(
        "--private",
        action="store_true",
        help="Merge content.private/private.yaml; PDF lands in dist-private/",
    )
    p.add_argument(
        "--photo",
        action="store_true",
        help="Include assets/photo.jpg in the header. Default: no photo.",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None, *, expected_edits: list[PdfEdit] | None = None) -> int:
    args = _parse_args(argv)

    content_dir = Path(args.content_dir) if args.content_dir else REPO_ROOT / "content"
    private_path = _private_yaml_path() if args.private else None

    if args.private and not private_path.exists():
        print(
            "--private was given but the overlay does not exist. "
            "Refusing to silently produce a public build.",
            file=sys.stderr,
        )
        return 2

    try:
        data = _prepare_data_from_args(
            args, content_dir=content_dir, private_path=private_path, expected_edits=expected_edits
        )
    except VisibilityError as exc:
        print(f"PDF edit: {exc}", file=sys.stderr)
        return 2
    except CaseInputError as exc:
        print(f"invalid case input: {exc}", file=sys.stderr)
        return 2

    if (
        (args.tailored or args.exclusive_case_input is not None)
        and not args.expect_pdf_edit
        and expected_edits is None
    ):
        print("warning: PDF edit visibility unverified.", file=sys.stderr)
    _check_typst_version(retain_child_streams=args.exclusive_case_input is not None)
    cache_dir = REPO_ROOT / "pdf" / ".cache"
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "data.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
            errors="strict",
            newline="\n",
        )
    except (OSError, UnicodeError):
        print("CV cache write failed", file=sys.stderr)
        return 2

    out_dir = REPO_ROOT / ("dist-private" if args.private else "dist")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / _pdf_filename(args.lang, args.target)

    template = REPO_ROOT / "pdf" / "templates" / "cv.typ"

    if args.photo:
        photo_path = REPO_ROOT / "assets" / "photo.jpg"
        if not photo_path.exists():
            print(
                f"--photo was given but {photo_path} does not exist.",
                file=sys.stderr,
            )
            return 2
        photo_input = "has-photo=1"
    else:
        photo_input = "has-photo=0"

    result = subprocess.run(
        [
            "typst",
            "compile",
            "--root",
            str(REPO_ROOT),
            "--input",
            photo_input,
            "--input",
            f"lang={args.lang}",
            "--input",
            f"target={args.target}",
            "--input",
            f"tailored={'1' if args.tailored else '0'}",
            str(template),
            str(out_path),
        ],
        check=False,
        env={**os.environ, "SOURCE_DATE_EPOCH": os.environ.get("SOURCE_DATE_EPOCH", "0")},
    )
    if result.returncode != 0:
        print(f"typst compile failed (exit {result.returncode})", file=sys.stderr)
        return result.returncode

    print(f"Wrote {out_path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
