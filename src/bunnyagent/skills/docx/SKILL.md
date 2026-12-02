---
name: docx
description: Create, read, edit and review Word documents (.docx) - headings/styles, tables, images, headers/footers, TOC, templates, find-and-replace, tracked changes and comments. Use when the user mentions Word, .docx, a Word template, redlining, or wants a report/letter/memo delivered as a Word file.
---

# Word Documents (.docx)

A `.docx` is a ZIP of XML parts (`word/document.xml`, `styles.xml`, `numbering.xml`, headers, footers, `comments.xml`, ...). Build and edit content with python-docx; use the skill's `docx_xml_tools.py` for tracked changes, comments and run cleanup; drop to raw XML only for what neither covers. Scripts and references below are relative to the skill directory shown when this skill loads.

| Task | Use |
|---|---|
| Read / summarize | `pandoc -t markdown file.docx` if pandoc is installed; otherwise python-docx (see "Reading" in [references/python-docx.md](references/python-docx.md)) or `python scripts/docx_xml_tools.py text file.docx` (numbered paragraphs, needs only lxml) |
| Create a new document | python-docx script ([references/python-docx.md](references/python-docx.md)) |
| Targeted edits to an existing file | python-docx run-level edits, or raw XML ([references/ooxml-editing.md](references/ooxml-editing.md)) |
| Tracked changes / comments | `scripts/docx_xml_tools.py` (track-replace, comment, list-changes, accept-all) |
| Fill a `{{placeholder}}` template | `docx_xml_tools.py merge-runs`, then python-docx run-level replace |
| Look at the pages | `python scripts/render_to_images.py file.docx`, then `read` the PNGs (needs LibreOffice) |
| Legacy `.doc` | convert first: `soffice --headless --convert-to docx file.doc` (needs LibreOffice) |

python-docx is not preinstalled: `pip install python-docx` (import name `docx`). It cannot open `.doc`, cannot render, does not update fields (TOC, page numbers), and loses formatting if you assign `paragraph.text` on styled paragraphs (set `run.text` instead). `docx_xml_tools.py` needs only `lxml`.

## Ground rules

- **Never overwrite the user's original** unless they asked for an in-place edit. Write to `<name>_edited.docx` (or the name they gave) and say where it is. `docx_xml_tools.py` rewrites its input when `-o` is missing - always pass `-o`.
- **Read before you edit.** Dump the paragraphs with index, style and text (and the tables) for the region you will change; note the styles the document already uses.
- **Match the existing document.** Reuse its styles (its heading styles, body style, table style) instead of hand-formatting runs. Existing conventions beat every default here.
- **Use real structure, not lookalikes:** headings via heading styles (`add_heading`, so TOC and navigation work), lists via list styles ("List Bullet", "List Number") or numbering (never a typed `•`), page breaks via `page_break_before` or a page-break run (never a run of empty paragraphs), horizontal rules via a paragraph bottom border (never a one-row table).
- **Indexes shift.** After inserting or removing paragraphs, `doc.paragraphs[i]` points somewhere else. Find anchors by text or style each time, not by an index noted earlier.
- **One load, one save.** Open once, make all related changes, save once to the output path, then re-open the saved file to check it.

## Creating a document

1. Start from the user's template if there is one (`Document("template.docx")`, then delete its sample paragraphs) so styles, headers and numbering carry over; otherwise `Document()`.
2. Page setup and defaults: size and margins on `doc.sections[0]` (US Letter 8.5 x 11 in, A4 21 x 29.7 cm; 1 in margins); font, size and spacing on the `Normal` style; size, color, bold and keep-with-next on `Heading 1`-`3`.
3. Content: `add_heading(text, level)` for headings, `add_paragraph(text, style="List Bullet")` for lists, runs for mixed formatting (`p.add_run("18%").bold = True`).
4. Tables: `autofit = False` and a width on every cell (widths sum to the text width), shaded bold header row that repeats on each page, rows that do not split, numbers right-aligned.
5. Images: `doc.add_picture(path, width=Inches(6))` (width only keeps the aspect ratio), alt text always, a `Caption` paragraph under it.
6. Header/footer with page numbers: PAGE / NUMPAGES fields in the section footer.
7. TOC (optional): a TOC field after the title block, then a page break, plus `updateFields` in the settings so Word fills it on open.
8. Verify (see below).

Code for every step: [references/python-docx.md](references/python-docx.md).

## Editing an existing document

1. Orient: dump paragraphs (index, style, text) and tables, or `pandoc -t markdown`, for the region you need. Text in tables, headers, footers and text boxes is not in `doc.paragraphs`.
2. Locate anchors by text or style, e.g. `[p for p in doc.paragraphs if "Termination" in p.text]` or `p.style.name == "Heading 1"`.
3. Change text through runs so formatting survives. A phrase you can see may be split across several runs: run `python scripts/docx_xml_tools.py merge-runs in.docx -o merged.docx` first and edit `merged.docx`.
4. Insert next to an anchor with `anchor.insert_paragraph_before(text, style=...)`; to insert after it, call that on the following paragraph (or `doc.add_paragraph` at the end).
5. Whole-document find & replace (body, tables, headers, footers): `replace_everywhere` in [references/python-docx.md](references/python-docx.md). As a tracked change: `docx_xml_tools.py track-replace` (below). Review every hit; short tokens collide ("18" in "2018").
6. Save to the output path and re-read the changed region to confirm.

If python-docx cannot express an edit (complex numbering, content controls, odd template constructs), edit the XML - see [references/ooxml-editing.md](references/ooxml-editing.md) for the safe procedure.

## Tracked changes and comments

```bash
python scripts/docx_xml_tools.py track-replace in.docx --find "30 days" --replace "45 days" --author "Reviewer" -o redlined.docx
python scripts/docx_xml_tools.py comment redlined.docx --find "liability cap" --text "Cap seems low" --author "Reviewer" -o reviewed.docx
python scripts/docx_xml_tools.py list-changes reviewed.docx
python scripts/docx_xml_tools.py accept-all reviewed.docx -o clean.docx
```
- `track-replace` marks only the changed words; add `--all` for every match, `--replace ""` for a tracked deletion. Matches that span differently formatted runs are reported and skipped - handle those by hand in the XML.
- Use the author name the user asks for; otherwise a neutral one such as "Reviewer". Never edit text silently in a document the user asked you to redline - every change must be inside a revision.
- Inserted paragraphs, rejecting changes, comment replies and resolving comments have no script command: edit the XML ([references/ooxml-editing.md](references/ooxml-editing.md)).

## Verify before reporting done

1. **Opens:** re-open the output with `docx.Document(path)` (or `docx_xml_tools.py text`) - both fail fast on a broken package.
2. **Structure:** heading styles in order (no Heading 1 -> Heading 3 jumps), expected tables and pictures present (`len(doc.tables)`, `len(doc.inline_shapes)`).
3. **Text:** dump the text (pandoc, plus python-docx for headers and footers) - typos, leftover `{{...}}`, `TODO`, `lorem`, literal `\n` or `**markdown**`. For a redline, `list-changes` must show every intended edit.
4. **Visual:** `python scripts/render_to_images.py report.docx` (LibreOffice -> PDF -> PNG; prints the image paths), then `read` the PNGs. Check pagination, blank pages, table widths running off the page, image sizing, header/footer content, and that the TOC is not on the same page as body text. Without LibreOffice the script says so: skip this step and say the visual check was skipped.
5. Fix, re-render the affected pages, and only then report - with the output path and anything you could not verify (e.g. TOC page numbers fill in when Word opens the file).

## Writing quality defaults (when the user gives no template)

- Body 10.5-12pt, line spacing about 1.15-1.3, 6-10pt after paragraphs; headings 1.3-2x body size, bold, keep with next.
- Margins 1in (2.54cm); tables full text width with a repeated header row and no row split across pages.
- One accent color for headings and table headers; dark text on light fills only.
- Real document furniture where it helps: title block, page numbers, a TOC for documents over ~6 pages, captions under figures and tables.

<!-- Adapted from Anthropic claude-code skills/docx/SKILL.md (Apache-2.0). Modified for BunnyAgent. -->
