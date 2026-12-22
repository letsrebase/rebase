---
name: google-docs
description: >-
  Use when writing a Google Doc for rebase: a proposal for a client or a partner, a brief, notes for a meeting, a summary to share, an offer (the priced proposal to a client), a contract or any other document Rebase S.r.l. issues, anything that lands in rebase's Drive. The template, the Markdown-to-Doc pipeline, the figures, the Drive folders, the preview before handing it over, the signed copy, and who it may be shared with. Triggers on «Google Doc», «documento», «proposta da mostrare», «prepara un doc», «template», «offerta», «preventivo», «fattura», «contratto», «firma il PDF», and on a request to turn an analysis or a conversation into something to show.
---

# Google Docs for rebase

A rebase document is written as Markdown and rendered through the branded template in
`tooling/google-docs/` (its README says what each file does), then imported into
rebase's Drive. Nobody starts from a blank Doc and nobody restyles one by hand: the
title, the headings, the tables, the logo in the header and the footer all come from
`reference.docx`, which is built from `shared/brand`.

## Where it lives

- **Account:** the author's own `@letsrebase.com` account, through the Google Workspace
  MCP server signed in to it. Never a personal Google account, never a client's.
- **Folders:** `Documenti/` (folder id `1QWUVDiJVe53z11nuF4zr0RFrJ-MZuSuF`) in the shared
  drive `rebase`, which the company owns and the founders manage, sorted by kind first
  and counterpart second (decided 2026-11-27). `Template/` holds only the template Doc
  («Template documento rebase») and `Interno/` what only the team reads.
  `Offerte e contratti/<counterpart>/`, `Fatture/<counterpart>/` and
  `Altri documenti/<counterpart>/` (proposals, briefs, partnership documents) hold what
  that counterpart may read. Create a counterpart's folder with its first document of
  that kind.
- **By hand:** a person opens the template, «File > Crea una copia» into the right
  folder, and writes with the template's own styles (Titolo, Sottotitolo, Intestazione
  1-3, Testo normale). They never paste over the header or the footer.

## Writing the Markdown

- **The language is the reader's.** A document a client or a partner reads is in their
  language, Italian by default; an internal one follows the team. The voice is the one
  of `docs/design/positioning.md`: plain, first person plural, no selling words.
- **Nothing the reader could not verify.** A capability, a delay, a number of people or
  a client's name goes in only if code, the CRM, the hub or a founder confirmed it in
  this session. A promise («entro 48 ore») is written as what we propose, not as a fact
  about the past. Rates, margins and contract terms of another client never go in.
- **Internal and external are two documents in two places.** What only the team may read
  (what not to concede, the other side's weak points, our own numbers) is a separate Doc
  in `Documenti/Interno/`, titled «<counterpart> · Note interne (non condividere)»,
  never a section of the shared one and never in the counterpart's folder.
- **Shape:** the YAML block sets `title`, `subtitle` and `date`; `#` is a section, `##` a
  part of it, `###` only when needed. Open with «In breve» (three or four lines that are
  enough alone). Tables are pipe tables with a header row; the dashes of the separator
  row set the column widths (`|-|------------|----------|` makes the first column
  narrow), since `render.py` runs pandoc with `--columns=1`.
- **Figures:** an HTML fragment drawn with `var(--color-...)` and Outfit, rendered with
  `figure.py` at the width it will be read at (960 CSS pixels fills a page and keeps the
  text legible), then embedded as `![caption](figure.png){width=100%}`. Look at the PNG
  before using it. No palette hex values of your own, no stock pictures; a picture inside
  a fragment needs an absolute `file://` URI.

## Rendering and importing

```bash
python3 tooling/google-docs/figure.py flow.html flow.png --size 960x470
uv run tooling/google-docs/render.py doc.md          # writes doc.docx beside it
```

Work in a scratch directory on real disk (`~/.cache/tmp/<topic>/`), not in the
repository: a document is not committed. Then import with `import_to_google_doc` on
your account's Google Workspace server: `file_name` (the Doc's title), the file as
`base64_content` with `base64_sha256` set to the SHA-256 of the file's bytes, not of
the base64 text (the server refuses that one as altered, observed 2026-11-27),
`source_format: "docx"`, and the right folder as `folder_id`. The server may not run
on the machine you work on, and then a `file_path` reads the server's own disk and fails
with «Path does not exist» (observed 2026-11-16).

## Checking it before anyone sees it

1. `get_doc_content` on the new Doc and search it for every claim you were told to
   drop: what you fixed in the Markdown is not proof the Doc has it.
2. `export_doc_to_pdf` into the same folder, download it with
   `get_drive_file_download_url`, look at each page (`pdftoppm -r 70 -png`), then move
   the PDF to the bin (`update_drive_file` with `trashed: true`). `pdffonts` should list
   Outfit: anything else means a run lost its style.
3. A change means rendering again, importing the new Doc and moving the old one to the
   bin. `update_drive_file` could replace the content in place, but only from a path or
   a URL the server can reach, which a file on your own machine usually is not.

## Sharing

The shared drive's members are the team. Showing a document to a client or a
partner, sharing it with them or exporting it for them is theirs to decide: say the
Doc is ready and where, never share it outside the team yourself. Sharing outside the
team is one Doc at a time, never a folder, so an internal note cannot go along with
it. Test shares go to the team's own addresses only.

## Rebase S.r.l.'s own documents

An offer, an invoice, a contract or any other document the company issues follows the
folders above, in the shared drive only, and is shared with nobody beyond its members
(decided 2026-11-27; the shared drive since 2026-12-18, `docs/design/DECISIONS.md`).

- **Two copies, nothing else.** The editable Google Doc in the counterpart's folder, and
  the signed PDF in its `Firmati/` subfolder. An unsigned PDF export is a working file:
  it goes to the bin once the signed one exists.
- **An offer, never a quote.** What rebase proposes to a client with a price is an
  "Offerta", in the title, the file name and every message about it, never a
  "Preventivo" (decided 2026-12-09). A third party's own wording stays theirs: a grant
  call that asks for a "preventivo" gets one under that name.
- **Names.** `Offerta n. <N>-<year> · <counterpart> · <subject>`, the same shape for
  `Contratto` and the other kinds, and ` · firmato` before `.pdf` on the signed copy
  (`sign.py` writes that name). Numbers run per kind and per calendar year; the next
  offer is the highest number among the year's `Offerta n.` documents rebase issued,
  plus one, read before the `-` or the `/`. The one `Preventivo n.` rebase issued under
  the old name, MEVIA's `Preventivo n. 1/2026`, counts too, so 2026 stays one series; a
  quote rebase received from a supplier (`... · ricevuto ...`) does not. `import_to_google_doc`
  cuts a `file_name` at its last period as if it were an extension («Rossi S.r.l. · ...»
  became «Rossi S.r.l», observed 2026-11-27): pass the name with `.docx` at the end,
  which is the period it cuts (observed 2026-12-09), or rename the Doc with
  `update_drive_file` right after the import.
- **Who signs.** Each director represents the company alone for ordinary acts; the
  statute in the company's visura lists the extraordinary ones that need both directors,
  among them assigning or exclusively licensing intellectual property. A document that
  assigns code or other rights is signed by both, or moves that assignment into a later
  contract that both sign.

### Applying a signature

`tooling/google-docs/sign.py` lays a person's signature on the `Firma:` line of a
rendered PDF, kept under the line of text above it; leave an empty paragraph (`&nbsp;`
between blank lines) above `Firma:` in the Markdown so it has room. `sign.py` searches
`Firma:` case-sensitively on the last page that carries it and refuses that page when
it appears twice, so rebase's line is the only `Firma:` there and the counterpart signs
on a line labelled with a lowercase f ("Timbro e firma:"; "Timbro e Firma:" would
collide).

The signature image is personal: it lives only at
`~/.config/rebase/signatures/<firstname-lastname>.png` on the machine that signs, mode
600, never in the repository, in Drive or on the board. It is applied only when its owner
asks for that specific document in the session; a general "firma le offerte" is not
that request, and nobody's signature is applied for somebody else.

```bash
# once per person: a blank PDF signed in macOS Preview, or a photo on white paper
uv run tooling/google-docs/sign.py prepare firma.pdf ~/.config/rebase/signatures/<firstname-lastname>.png
# per document, on the PDF exported from the final Doc
uv run tooling/google-docs/sign.py sign "<name>.pdf" --signature ~/.config/rebase/signatures/<firstname-lastname>.png
```

Look at the signed page before uploading it (`pdftoppm -r 100 -f N -l N` on the page
`sign.py` reports), then
upload the signed PDF to `Firmati/` with `create_drive_file` (`base64_content`,
`content_mime_type: "application/pdf"`, `base64_sha256` of the bytes) and move the
unsigned export to the bin. A signature image is not a qualified electronic signature:
where a counterpart or a call asks for one (PAdES, a digital certificate), this is not it.

## When the brand changes

Run `uv run tooling/google-docs/build_reference.py`, render `template.md`, import it as
the new template, move the old one to the bin, and check a page as above. Documents
already written keep their styles; they are not re-rendered.
