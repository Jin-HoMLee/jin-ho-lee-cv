"""Verify declared edits against the native template's text inputs, not the cache."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from uuid import uuid4

from pdf.projection import build_one_page_layout


class VisibilityError(ValueError):
    """Only fixed categories may reach the caller; source text and ids are private."""


@dataclass(frozen=True)
class PdfEdit:
    field: str
    expected: str | None = None
    appended: bool = False


def _text(value: str) -> str:
    return " ".join(value.split())


def _changed(edit, old, new, category):
    if edit.expected is not None and new != edit.expected:
        raise VisibilityError(f"{category} requested-text-mismatch")
    if not _text(new) or _text(old) == _text(new):
        raise VisibilityError(f"{category} unchanged")


def _bullets(data, entry_id, refs):
    (entry,) = [e for e in data["experience"] if e["id"] == entry_id]
    return [b for b in entry["bullets"] if sorted(b["refs"] or []) == refs]


def _display(layout):
    # The L3 summary can be an experience bullet, and L2/L1 share a proof.
    # Preserve the destination and multiplicity even for repeated wording.
    return Counter(
        (kind, tuple(row["source_ids"]), text)
        for kind in ("proofs", "experience")
        for row in layout[kind]
        for text in ([row["text"]] if kind == "proofs" else row["bullets"])
    )


def _check_evidence(edit, stock, data, *, lang, target, case_input):
    kind, record, key = edit.field.split(".")
    category = "experience bullet" if kind == "experience" else "project summary"
    probe = deepcopy(data)
    marker = uuid4().hex
    if kind == "projects" and key == "summary":
        new = data["projects"][record][key]
        _changed(edit, stock["projects"][record][key], new, category)
        probe["projects"][record][key] = marker
    elif kind == "experience":
        refs = sorted(key.split("+")) if key else []
        before = _bullets(stock, record, refs)
        after = _bullets(probe, record, refs)
        if edit.appended:
            # Appends can legitimately reuse the refs of an existing bullet.
            if len(after) <= len(before) or any(b[lang] == edit.expected for b in before):
                raise VisibilityError("experience unchanged")
            after = [b for b in after if b[lang] == edit.expected]
        elif len(before) > 1:
            raise VisibilityError("experience ambiguous")
        (bullet,) = after
        new = bullet[lang]
        _changed(edit, "" if edit.appended or not before else before[0][lang], new, category)
        bullet[lang] = marker
    else:
        raise VisibilityError("unmapped; check project summary or experience references.")

    # Replay only the layout with this contribution marked. The real output must
    # differ from the probe by exactly that contribution in the same display row.
    marked = _display(build_one_page_layout(probe, lang=lang, target=target, **case_input))
    actual = _display(data["pdf_layout"])
    baseline = _display(stock["pdf_layout"])
    hits = [slot for slot in marked if marker in slot[2]]
    if not hits:
        raise VisibilityError(f"{category} not-displayed")
    for slot in hits:
        kind, sources, text = slot
        rendered = (kind, sources, text.replace(marker, new))
        # Only a combined proof needs a whole-text check: two summary edits
        # could cancel at their boundary. Bullet identity is its entry and refs,
        # not how often its wording occurs elsewhere in that row.
        if kind == "proofs" and actual[rendered] <= baseline[rendered]:
            raise VisibilityError("project summary unchanged")
        marked[rendered] += marked.pop(slot)
    if marked != actual:
        raise VisibilityError(f"{category} clipped")


def verify_edits(edits, stock, data, *, lang, target, case_input):
    for edit in edits:
        if edit.field == "personal.headline":
            _changed(
                edit,
                stock["personal"]["headline"],
                data["personal"]["headline"],
                "personal.headline",
            )
        elif edit.field == "profile.tagline":
            old = stock["pdf_layout"]["profile"]
            shown = data["pdf_layout"]["profile"]
            _changed(edit, old, shown, "profile.tagline")
            requested = data["profile"]["tagline"]
            if not requested.startswith(shown) or (
                requested != shown
                and requested[len(shown) :] != stock["profile"]["tagline"][len(old) :]
            ):
                raise VisibilityError("profile clipped; check profile.tagline.")
        elif edit.field.startswith("profile."):
            raise VisibilityError("profile not-displayed; check profile.tagline.")
        else:
            _check_evidence(edit, stock, data, lang=lang, target=target, case_input=case_input)
