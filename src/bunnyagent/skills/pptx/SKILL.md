---
name: pptx
description: Build, edit, read and QA PowerPoint decks (.pptx/.potx) - slides, shapes, text, tables, native charts, images, speaker notes, templates, reordering/duplicating slides - and verify by rendering. Use whenever a .pptx file is the input or output; pair with ppt-designer for visual design choices.
---

# PowerPoint Mechanics (.pptx)

This skill covers **how** to build and change decks reliably. For **what they should look like** (palettes, font pairings, layout patterns, visual motifs) load the `ppt-designer` skill and follow it. Scripts and references are relative to the skill directory shown when this skill loads.

| Task | Use |
|---|---|
| Read a deck | `python scripts/pptx_inventory.py deck.pptx` (slide size, layouts, every shape with id, name, position, fonts and text, plus warnings; `--slide N`, `--json`, `--text-limit 2000` for full text); notes and table cells via python-pptx |
| New deck | python-pptx script ([references/python-pptx.md](references/python-pptx.md)) |
| Change text/format in an existing deck | python-pptx run-level replace (keeps formatting) |
| Duplicate / reorder / delete slides | python-pptx XML helpers in the reference |
| Fill a template | inventory, duplicate/delete template slides, then replace text per shape |
| Look at it | `python scripts/render_to_images.py deck.pptx`, then `read` the PNGs (needs LibreOffice) |

python-pptx is normally installed; `pip install python-pptx` if `import pptx` fails. It cannot render, has no native slide duplication, and does not compute autofit. Legacy `.ppt`: convert first with `soffice --headless --convert-to pptx file.ppt`. `.potx` templates: python-pptx rejects them even when renamed - convert with `potx_to_pptx` from the reference.

## Ground rules

- **Plan the deck before building.** List each slide's purpose and its single message; pick the visual system once (via `ppt-designer`). One message per slide; the title states the takeaway ("Churn fell 3 points after onboarding fix"), not a topic label ("Churn").
- **Work on a copy** when editing a user's deck; output `<name>_edited.pptx` unless told otherwise.
- **Know the canvas.** Read the slide size first (the inventory header, or `prs.slide_width` / `prs.slide_height` in EMU, 914400 per inch). 16:9 is usually 13.333 x 7.5 in (PowerPoint "widescreen") or 10 x 5.625 in; 4:3 is 10 x 7.5 in - which is what `Presentation()` creates, so set the size explicitly for a new deck. Every coordinate must sit inside it, with >= 0.5 in margins.
- **Structural changes first, content second.** Add, duplicate, delete and reorder slides before filling text - slide indexes and shape order shift after structural edits. For multi-step work, find shapes by `shape.shape_id` or `shape.name`, not by position in the list.
- **Native over pictures.** Use real text boxes, tables and charts (editable, crisp, accessible). Only diagrams PowerPoint cannot draw (Sankey, network graphs) go in as images.
- **Speaker notes** go in `slide.notes_slide.notes_text_frame`, never in a text box on the slide.
- **Text must fit its box.** If content does not fit: cut words, enlarge the box, or split the slide. Do not shrink body text below ~14 pt (captions ~10 pt) in decks you create; in an existing deck match its sizes.

## Building with python-pptx

Code for text boxes, charts, tables, pictures and notes: [references/python-pptx.md](references/python-pptx.md).
- Build one or two slides, render, check, then continue - mistakes repeat across a deck.
- Positions and sizes with `Inches()` / `Pt()`; colors as `RGBColor.from_string("1E2761")` (hex without `#`).
- Layouts: in the default template `prs.slide_layouts[6]` is Blank (full control); in a user's template check `[l.name for l in prs.slide_layouts]`. Title/content layouts give placeholders (`slide.shapes.title`, `slide.placeholders`) - fill those rather than stacking new text boxes on top of them.
- Slide background: `slide.background.fill.solid()`, then set `slide.background.fill.fore_color.rgb`.
- Multi-paragraph text: `tf.add_paragraph()` per line, `p.level` for indent, several runs in a paragraph for mixed formatting (bold label + normal text). Bullets come from a body placeholder's list style or `a:buChar` XML - never a typed `•`.
- Tables: `slide.shapes.add_table(rows, cols, x, y, w, h).table`, then column widths, header row fill, font sizes, numbers right-aligned.
- Charts: `slide.shapes.add_chart(XL_CHART_TYPE..., x, y, w, h, CategoryChartData)` - native and editable; style series fills, legend, gridlines and label sizes.
- Images: `slide.shapes.add_picture(path, x, y, width=...)` (width or height, not both) plus alt text. For generated art, create it first with `image_generate` and insert the saved file.
- python-pptx has no API for transitions or animations; add them only when asked, as slide XML.

## Editing an existing deck

1. Run the inventory script to map slides, layouts, shapes and fonts.
2. Pick targets from the inventory (slide number, shape id or name, text), then open the deck with python-pptx and select those shapes by id or name.
3. Change text through runs (`set_paragraph_text` in the reference) so the formatting is kept; `text_frame.text = ...` collapses runs. Deck-wide replace: loop over every slide's text frames with the same helper - review every hit, short tokens collide ("18" in "2018").
4. Template slots != your content: if a template has 4 cards and you have 3, remove the 4th card's whole group (shape + text + icon), don't leave it empty.
5. Replacement text longer than the original wraps or overflows. Budget it: keep roughly the original character count for each box (labels/badges stay short phrases); otherwise widen the box if there is free space, or split content across slides. Autofit flags (shrink on overflow) only take effect when PowerPoint opens the file - they cannot be verified by rendering here, so don't rely on them.

## QA - required before reporting done

Your first render almost always has defects. Treat QA as a bug hunt.

1. **Content:** re-open the saved deck with `Presentation(path)` (it fails fast on a broken file) and dump all text, table cells and notes, or run the inventory with a large `--text-limit` - all planned content present, order right, no typos, no leftovers (`lorem`, `xxxx`, `Click to add`, `TODO`, `{{...}}`, `[Insert`).
2. **Geometry:** `python scripts/pptx_inventory.py deck.pptx` flags off-slide shapes, overlapping text boxes, text too close to edges, empty placeholders, pictures without alt text, tiny fonts and boxes likely too small for their text. Fix every warning or confirm it is intentional.
3. **Visual:** `python scripts/render_to_images.py deck.pptx` (LibreOffice -> PDF -> PNG, prints paths), then `read` every PNG.
   - Check: text cut off or overflowing, overlaps, uneven gaps and misaligned columns, margins < 0.5 in, low contrast, a figure split from its unit ("26" / "M" on two lines), titles jumping position between slides of the same type, charts with unreadable labels, leftover placeholder graphics.
   - Without LibreOffice the script says so: rely on the inventory warnings and say in the report that the visual check was skipped.
4. Fix, re-render the changed slides, repeat until a pass finds nothing. Then report the path, slide count, and anything not verified (e.g. fonts that the renderer substituted).

<!-- Adapted from Anthropic claude-code skills/pptx/SKILL.md (Apache-2.0). Modified for BunnyAgent. -->
