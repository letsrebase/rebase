"""A letter's text, compiled and typeset: the engine's Markdown, pandoc, the markers, Typst.

The texts print a field the data leave empty as a clean blank line, so the same file is both the
template and the printable form (the hub's rule). The line carries no label: the field's name is
laid out to size it and never drawn, and the names of the fields left blank are `RenderedLetter.
blank`, which the app shows beside the document. The engine fails on a path it cannot resolve, so
`compile_text` first gives every field the text reads that the scope leaves empty a sentinel made
of letters and digits, which pandoc passes through untouched; after pandoc each sentinel becomes
`#field("label");`. A proposal still to be decided, `[[text]]`, becomes a highlighted
`#proposal[...]` and is refused once the text is final.

`signature_blanks` compiles the same source and asks `typst query` for every `<signature-blank>`
the template left behind: the page and the box, in points from the page's top-left corner, of each
blank the signing site fills (the freelancer's signature and the date of signing). It moved here
with the renderer (collaborators design § 1, «Signature blanks»); sending for signature is a later
card.

The page is the invoice's: the letter includes `header-invoice.typ.template`, filled through
`invoices.pdf.build_invoice_header` from the issuing legal entity, so a contract opens on the same
emitter block, in the same Inter, with the same footer as the proforma of the same legal entity.
The query is handed the same fonts and the same header as the compile, or the boxes it reports
would not be where the PDF draws them.
"""

import json
import shutil
import subprocess
import tempfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pigrocrm.core.collaborators.letters import (
    blank_label,
    check_front_matter,
    split_front_matter,
)
from pigrocrm.core.config import Settings
from pigrocrm.core.errors import ValidationFailed
from pigrocrm.core.invoices.pdf import build_invoice_header, emitter_lines
from pigrocrm.core.render.diagnostics import translate_typst_failure
from pigrocrm.core.render.pdf import (
    ASSETS_DIR,
    FONTS_DIR,
    MAX_DIAGNOSTIC_BYTES,
    MAX_INTERMEDIATE_BYTES,
    MAX_PDF_BYTES,
    PDF_CREATION_TIMESTAMP,
    RENDER_SLOTS,
    RENDER_TIMEOUT_SECONDS,
    defeat_typst_autotypography,
    read_bounded,
    run_tool,
    tool_environment,
)
from pigrocrm.core.templates.ast import EachNode, IfNode, Node, VariableNode
from pigrocrm.core.templates.escaping import escape_for
from pigrocrm.core.templates.parser import parse_template
from pigrocrm.core.templates.renderer import render_template
from pigrocrm.core.templates.scope import LEGAL_ENTITY_KEYS, english_keys

ENTITY = "letter"
LETTER_TEMPLATE = ASSETS_DIR / "letter.typ.template"
SIGNATURE_LABEL = "signature-blank"
# `pandoc` reads the front matter, the pipe tables of the signatures and the smart quotes of the
# text; raw attributes are not read here: nothing in a letter is typeset by hand.
PANDOC_FROM = "markdown+smart+pipe_tables"
SENTINEL = "PGBLANK{number:04d}X"
# A proposal still to be decided is `[[text]]` in the template's own prose. The markers are turned
# into tokens of letters before the engine fills in any value, so a value that happens to contain
# `[[` is escaped text and never one (the tokens survive pandoc like the blank sentinels do).
_PROPOSAL_OPEN = "PGPROPOSALOPENX"
_PROPOSAL_CLOSE = "PGPROPOSALCLOSEX"


@dataclass(frozen=True)
class RenderedLetter:
    """A typeset letter: the Markdown the engine compiled, the PDF, the fields printed as blank
    lines, the text's `version` and whether it is still a draft (the BOZZA watermark is on)."""

    markdown: str
    pdf: bytes
    blank: list[str]
    version: str
    draft: bool


@dataclass(frozen=True)
class SignatureBlank:
    """One blank the signing site fills, as Typst placed it: `name` is the field's label
    (`firma professionista`, `data firma`), `page` counts from 1, the rest are points."""

    name: str
    page: int
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class Compiled:
    """The engine's output before pandoc: the Markdown, and the label of each sentinel."""

    markdown: str
    labels: dict[str, str]
    front: dict[str, str]


def _variable_paths(nodes: tuple[Node, ...]) -> Iterator[tuple[str, ...]]:
    """Every `{{path}}` a text prints. A path an `{{#if}}` only tests is not one of them: asking
    whether a clause applies must not make it print a blank."""
    for node in nodes:
        if isinstance(node, VariableNode):
            yield node.path
        elif isinstance(node, IfNode):
            yield from _variable_paths(node.then)
            yield from _variable_paths(node.otherwise)
        elif isinstance(node, EachNode):
            yield from _variable_paths(node.body)


def _value_at(scope: Mapping[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = scope
    for part in path:
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
    return current


def _set_at(scope: dict[str, Any], path: tuple[str, ...], value: str) -> None:
    current = scope
    for part in path[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    current[path[-1]] = value


def _yaml_safe(value: Any) -> Any:
    """A scope value for a double-quoted YAML string in the front matter: escaped for Markdown
    first, since pandoc reads a metadata string as Markdown, then for YAML's own backslash and
    quote."""
    if isinstance(value, Mapping):
        return {key: _yaml_safe(item) for key, item in value.items()}
    if isinstance(value, str):
        return escape_for("markdown", value).replace("\\", "\\\\").replace('"', '\\"')
    return value


def compile_text(body: str, scope: Mapping[str, Any]) -> Compiled:
    """The text's Markdown with `scope` filled in. A field the scope leaves empty (or does not
    have) prints as a sentinel, which `typeset` turns into a blank line.

    The front matter is YAML, where the engine's Markdown escaping would be an error (a backslash
    in a double-quoted string), so its fields are escaped for YAML and the rest of the text for
    Markdown.

    Every field the text prints gets its sentinel, in either branch of an `{{#if}}`; only the ones
    the render kept are blanks, so a field of a clause the text leaves out (a retainer's monthly
    fee in an agreement paid letter by letter) is neither listed as blank nor taken for one pandoc
    lost. A clause is chosen by a flag and never by the value it prints, since the sentinel makes
    an empty value read as true."""
    body = body.replace("[[", _PROPOSAL_OPEN).replace("]]", _PROPOSAL_CLOSE)
    nodes = parse_template(body)
    filled: dict[str, Any] = {
        key: dict(value) if isinstance(value, Mapping) else value for key, value in scope.items()
    }
    labels: dict[str, str] = {}
    for path in _variable_paths(nodes):
        value = _value_at(filled, path)
        if value is None or (isinstance(value, str) and not value.strip()):
            sentinel = SENTINEL.format(number=len(labels))
            labels[sentinel] = blank_label(path)
            _set_at(filled, path, sentinel)
    head, rest = split_front_matter(body)
    markdown = render_template(head, _yaml_safe(filled), context="plain") + render_template(
        rest, filled
    )
    printed = {sentinel: label for sentinel, label in labels.items() if sentinel in markdown}
    return Compiled(markdown, printed, check_front_matter(markdown))


def _typst_string(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + escaped.replace("\r", "").replace("\n", "\\n").replace("\t", " ") + '"'


def _count_proposals(typst: str) -> tuple[int, int]:
    return typst.count(_PROPOSAL_OPEN), typst.count(_PROPOSAL_CLOSE)


def letter_header(issuer: str, emitter: Mapping[str, Any] | None = None) -> str:
    """The invoice's page and emitter block for a letter: `issuer` is the name it prints and
    `emitter` the issuing legal entity as the letter's scope holds it (`emittente`, the names
    `LegalEntityService.as_template_values` gives it), from which the lines under the name are
    written exactly as an invoice writes them. Without `emitter` the block is the name alone.

    The regime is the legal entity's own `tax_regime`, since a letter has no fiscal snapshot;
    the logo is not drawn, since a letter's compile carries no media."""
    party = english_keys(emitter or {}, LEGAL_ENTITY_KEYS)
    lines = emitter_lines(party, regime=str(party.get("tax_regime") or ""))
    return build_invoice_header({"emittente": {**lines, "ragione_sociale": issuer}})


def _typst_source(
    compiled: Compiled,
    issuer: str,
    workdir: Path,
    settings: Settings,
    *,
    emitter: Mapping[str, Any] | None,
) -> tuple[Path, list[str]]:
    """pandoc's Typst with every blank filled and every proposal marked: the path, and the
    fields left blank."""
    front = compiled.front
    draft = front["status"] == "draft"
    source = workdir / "source.md"
    source.write_text(compiled.markdown, encoding="utf-8")
    header = workdir / "header.typ"
    header.write_text(letter_header(issuer, emitter), encoding="utf-8")
    intermediate = workdir / "letter.typ"
    with RENDER_SLOTS:
        pandoc = run_tool(
            [
                settings.pandoc_binary,
                "--sandbox",
                f"--from={PANDOC_FROM}",
                "--to=typst",
                "--standalone",
                "--template",
                str(LETTER_TEMPLATE),
                # The invoice's palette, emitter block, margins and footer, filled for the issuer.
                "--include-in-header",
                str(header),
                # The articles are `##`, under a title that comes from the front matter.
                "--shift-heading-level-by=-1",
                "--wrap=preserve",
                "-V",
                f"draft={'true' if draft else 'false'}",
                "-o",
                str(intermediate),
                str(source),
            ],
            workdir,
            "pandoc",
        )
    if pandoc.returncode != 0:
        raise ValidationFailed(
            ENTITY,
            "body_markdown",
            "il Markdown della lettera non e' convertibile",
            expected="Markdown valido",
        )
    typst = defeat_typst_autotypography(
        read_bounded(intermediate, MAX_INTERMEDIATE_BYTES).decode("utf-8")
    )
    # The markers rely on pandoc leaving a run of letters and digits alone and on how its Typst
    # writer escapes brackets, which a release could change: count them on either side of pandoc
    # rather than trust it, since a lost blank or an unmarked proposal prints without an error.
    lost = [sentinel for sentinel in compiled.labels if sentinel not in typst]
    if lost:
        raise ValidationFailed(
            ENTITY,
            "body_markdown",
            f"pandoc ha perso {len(lost)} campi della lettera",
            expected="i campi della lettera attraversano pandoc intatti",
        )
    blank: list[str] = []
    for sentinel, label in compiled.labels.items():
        typst = typst.replace(sentinel, f"#field({_typst_string(label)});")
        blank.append(label)
    opened, closed = _count_proposals(typst)
    if opened != closed:
        raise ValidationFailed(
            ENTITY,
            "body_markdown",
            f"il testo ha {opened} `[[` contro {closed} `]]`",
            expected="proposte chiuse",
        )
    if opened and not draft:
        raise ValidationFailed(
            ENTITY,
            "status",
            f"il testo non e' piu' una bozza e porta ancora {opened} proposte",
            expected="nessuna proposta in un testo final",
        )
    typst = typst.replace(_PROPOSAL_OPEN, "#proposal[").replace(_PROPOSAL_CLOSE, "];")
    intermediate.write_text(typst, encoding="utf-8")
    return intermediate, blank


def typeset(
    compiled: Compiled,
    issuer: str,
    settings: Settings,
    *,
    temp_root: Path | None = None,
    emitter: Mapping[str, Any] | None = None,
) -> RenderedLetter:
    """The PDF of a compiled letter. `emitter` is the issuing legal entity for the block at the
    top of the first page (`letter_header`). The copy that leaves for signature is typeset the same
    way: no blank draws its label, so the signature and the date never sit on one."""
    workdir = Path(tempfile.mkdtemp(prefix="pigrocrm-letter-", dir=temp_root))
    try:
        intermediate, blank = _typst_source(compiled, issuer, workdir, settings, emitter=emitter)
        output = workdir / "letter.pdf"
        with RENDER_SLOTS:
            result = run_tool(
                [
                    settings.typst_binary,
                    "compile",
                    "--root",
                    str(workdir),
                    "--creation-timestamp",
                    PDF_CREATION_TIMESTAMP,
                    "--font-path",
                    str(FONTS_DIR),
                    str(intermediate),
                    str(output),
                ],
                workdir,
                "typst",
            )
        if result.returncode != 0 or not output.is_file():
            stderr = result.stderr.decode("utf-8", "replace")
            for spelling in {str(workdir), str(workdir.resolve())}:
                stderr = stderr.replace(spelling, "")
            raise ValidationFailed(
                ENTITY,
                "body_markdown",
                translate_typst_failure(stderr, intermediate.read_text(encoding="utf-8")),
                expected="un testo che Typst sa comporre",
            )
        front = compiled.front
        return RenderedLetter(
            markdown=compiled.markdown,
            pdf=read_bounded(output, MAX_PDF_BYTES),
            blank=blank,
            version=front["version"],
            draft=front["status"] == "draft",
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def signature_blanks(
    compiled: Compiled,
    issuer: str,
    settings: Settings,
    *,
    temp_root: Path | None = None,
    emitter: Mapping[str, Any] | None = None,
) -> list[SignatureBlank]:
    """Where the blanks the signing site fills sit on the page: the same source as `typeset`,
    queried instead of compiled. `emitter` must be the one `typeset` was given: the block at
    the top of the first page moves everything under it."""
    workdir = Path(tempfile.mkdtemp(prefix="pigrocrm-letter-", dir=temp_root))
    try:
        intermediate, _blank = _typst_source(compiled, issuer, workdir, settings, emitter=emitter)
        try:
            queried = subprocess.run(
                [
                    settings.typst_binary,
                    "query",
                    "--root",
                    str(workdir),
                    "--font-path",
                    str(FONTS_DIR),
                    "--field",
                    "value",
                    "--format",
                    "json",
                    str(intermediate),
                    f"<{SIGNATURE_LABEL}>",
                ],
                cwd=workdir,
                capture_output=True,
                check=False,
                timeout=RENDER_TIMEOUT_SECONDS,
                env=tool_environment(workdir),
            )
        except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
            raise ValidationFailed(
                ENTITY,
                "render",
                "la ricerca delle firme nella lettera non e' riuscita",
                expected="typst installato e un testo che compone",
            ) from exc
        if queried.returncode != 0:
            raise ValidationFailed(
                ENTITY,
                "render",
                "la ricerca delle firme nella lettera e' fallita: "
                + queried.stderr[:MAX_DIAGNOSTIC_BYTES].decode("utf-8", "replace").strip(),
                expected="un testo che Typst sa comporre",
            )
        try:
            return [
                SignatureBlank(
                    name=str(value["name"]),
                    page=int(value["page"]),
                    x=float(value["x"]),
                    y=float(value["y"]),
                    width=float(value["width"]),
                    height=float(value["height"]),
                )
                for value in json.loads(queried.stdout)
            ]
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise ValidationFailed(
                ENTITY,
                "render",
                "Typst ha risposto con blanks che la lettera non sa leggere",
                expected="nome, pagina e riquadro di ogni firma",
            ) from exc
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


__all__ = [
    "Compiled",
    "RenderedLetter",
    "SignatureBlank",
    "compile_text",
    "letter_header",
    "signature_blanks",
    "typeset",
]
