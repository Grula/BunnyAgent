---
name: xlsx
description: Create, edit, analyze and fix Excel workbooks (.xlsx/.xlsm/.csv) with live formulas, number formats, charts, conditional formats and financial-model conventions, then recalculate and check formula errors. Use whenever a spreadsheet is the input or deliverable (budget, model, tracker, CSV to Excel).
---

# Spreadsheets (.xlsx)

Scripts and references below are relative to the skill directory shown when this skill loads.

| Task | Use |
|---|---|
| Look at a workbook | `spreadsheet_read`: `overview` first (sheets, sizes, header row, fills, merged/hidden cells), then `mode="rows"` to page through rows; `formulas=true` shows each formula next to its last calculated value. Without the tool: openpyxl (two loads, see below) or `pandas.read_excel` |
| Analyze a large sheet in code | `spreadsheet_export` (one sheet to CSV, formatting as extra columns), then pandas |
| Build a sheet with formulas & formatting | openpyxl script ([references/openpyxl-recipes.md](references/openpyxl-recipes.md)) |
| Load thousands of rows | pandas `to_excel` through `ExcelWriter(engine="openpyxl")`, then style with openpyxl |
| Edit an existing model | openpyxl `load_workbook(path)` (keeps formulas), change only the target cells, save to a new file |
| Charts, validation, conditional formats, Excel tables | openpyxl (recipes file); charts reference cell ranges and stay live |
| Check formulas | `python scripts/check_formulas.py book.xlsx` (add `--recalc` when LibreOffice is installed) |
| Look at it | `python scripts/render_to_images.py book.xlsx`, then `read` the PNGs (needs LibreOffice) |

Not every agent has `spreadsheet_read` / `spreadsheet_export`; if they are not in your tool list, use openpyxl or pandas. openpyxl and pandas are not preinstalled: `pip install openpyxl pandas` (`check_formulas.py` needs openpyxl too). Old `.xls`: convert first with `soffice --headless --convert-to xlsx file.xls`.

## Requirements for every workbook you deliver

- **Formulas, not pasted results.** Totals, ratios, growth, lookups are formulas (`=SUM(B2:B9)`), so the sheet updates when inputs change. Compute in Python only to *check* the numbers, never to replace the formula. (A static data export or a values-only table the user asked for is the exception.)
- **Zero formula errors.** No `#REF!`, `#DIV/0!`, `#VALUE!`, `#NAME?`, `#N/A` in the delivered file. If you believe an error predates you, prove it by checking the original file's cached value.
- **Inputs are visible and labeled.** Every assumption (rate, price, growth, FX) lives in its own labeled cell and formulas reference it (`=B5*(1+$B$3)`, not `=B5*1.05`). Note the source of hard-coded numbers in an adjacent note or cell comment ("Source: FY2025 10-K, p. 45"; "Provided by user").
- **Follow the request literally.** Exact sheet names, column headers and metric definitions the user specified. Don't redesign what was asked for.
- **Editing someone's workbook: match it.** Its fonts, colors, number formats, layout and formula style override every default here. Write only where the change belongs; never rewrite unrelated formulas or "tidy up" tabs. Save to a new file unless told to edit in place.
- **Readable by default:** header row bold and frozen, sensible column widths, numbers right-aligned with consistent formats, no gridline clutter on presentation sheets, one font family.

## Workflow

1. **Understand the data and the ask.** `spreadsheet_read` the input (or profile it with pandas). Note sheet names, header rows, units, blanks, merged cells, existing formulas.
2. **Plan the layout** before writing cells: which tab holds inputs, calculations, outputs; where totals go; which cells are inputs. Guidance on structure and formula patterns: [references/workbook-design.md](references/workbook-design.md). Financial models: [references/financial-models.md](references/financial-models.md).
3. **Write 2-3 representative formulas first** and check them: re-read the formula text against the cells it should reference, and with LibreOffice installed run `check_formulas.py --recalc --write-back` on a scratch copy and read the computed values. A formula can evaluate cleanly and still point at the wrong row.
4. **Build out** the rest in loops so every row/period gets the same formula pattern.
5. **Format**: number formats, widths, freeze panes, header style, input-cell color.
6. **Verify** (below), fix, re-verify.
7. **Report**: output path, sheets created, key formulas/assumptions, anything unverified.

## Building with openpyxl / pandas

Code for sheets, formats, tables, charts, validation, comments and print setup: [references/openpyxl-recipes.md](references/openpyxl-recipes.md). Key facts:
- Formulas are strings with the leading `=`: `ws["B14"] = "=SUM(B2:B13)"`.
- openpyxl writes formulas **without results**. Excel recalculates on open, but pandas, `data_only=True` readers, `spreadsheet_read`, previewers and email clients show blanks until the file is recalculated (`check_formulas.py --recalc --write-back`, needs LibreOffice).
- `load_workbook(data_only=True)` returns cached values and **drops formulas** - never save that workbook over the original. Reading a model needs two loads: one for formulas, one for values.
- `.xlsm`: `load_workbook(path, keep_vba=True)` or the macros are lost.
- Merged cells: write only the top-left cell.
- Cross-sheet references to names with spaces need quotes: `='Input Data'!B5`.
- openpyxl cannot create pivot tables (it keeps existing ones); build summaries with `SUMIFS` / `COUNTIFS` formulas.
- Functions newer than Excel 2010 must be stored with the `_xlfn.` prefix when written by openpyxl (`_xlfn.TEXTJOIN`, `_xlfn.IFS`, `_xlfn.SWITCH`, `_xlfn.MAXIFS`, `_xlfn.MINIFS`, `_xlfn.CONCAT`), or Excel shows `#NAME?`.
- Avoid dynamic-array functions (`XLOOKUP`, `FILTER`, `SORT`, `UNIQUE`, `SEQUENCE`, `LET`, `LAMBDA`) unless the user is known to use current Excel only: older Excel, LibreOffice and most readers can't evaluate them, and library-written files lack spill metadata. Use `INDEX/MATCH`, `SUMIFS`, `SUMPRODUCT`, and do sorting/filtering/dedup in Python before writing.

## Verify before reporting done

1. **Formula audit:** `python scripts/check_formulas.py out.xlsx` - error cells by type, formulas without cached values, compatibility problems, external links, row-pattern outliers (one hand-edited cell in a copied row), hardcoded numbers inside formulas. With LibreOffice installed add `--recalc` (checks a recalculated copy) and `--write-back` (stores the results in the file). Exit code 1 means error values exist.
2. **Spot-check values:** once the file has calculated values, read formula cells next to their results (`spreadsheet_read(mode="rows", formulas=true)`, or openpyxl `data_only=True`). Recompute 2-3 key numbers independently (pandas or mental math). Check totals equal the sum of their parts, percentages are stored as fractions (0.15 displays as 15%), and signs are right.
3. **Look at it:** `python scripts/render_to_images.py out.xlsx` renders the printed pages to PNG for `read` - check for `####` (column too narrow), truncated headers, charts pointing at the right ranges, leftover placeholders (`TBD`, `xxx`, `{{...}}`). Without LibreOffice the script says so: skip this step and say the visual check was skipped.

Never ship while the audit reports error cells. "No errors" proves formulas evaluate, not that they are right - the spot-checks in step 2 are what catch wrong ranges. Without LibreOffice, formula results cannot be computed here: say in the report that Excel will calculate them on open and that the values were checked only by recomputing key numbers in Python.

## Financial model quick rules (unless the file or user says otherwise)

- Font colors: **blue** = hard-coded inputs, **black** = formulas, **green** = links to other sheets, **red** = links to other files; light-yellow fill for key assumptions.
- Formats: currency `$#,##0;($#,##0);"-"` with units in the header ("Revenue ($000)"); percentages `0.0%`; multiples `0.0x`; years as text or `0` format (never `2,026`).
- Negative numbers in parentheses; zeros as `-`.
- Same formula across every projection period; no lone overrides mid-row (if needed, mark them clearly).
- Guard divisions where the denominator can be zero: `=IF(C8=0,"n.a.",B8/C8)` - not a blanket `IFERROR(...,0)`, which hides real breakage.
- Balance checks (assets = liabilities + equity, cash ties out) as visible check rows that read 0.

Full conventions, scenario selectors, sensitivity tables and checks: [references/financial-models.md](references/financial-models.md).

## CSV / data conversion notes

- Preserve leading zeros and long IDs as text (`dtype=str` in pandas; `@` number format).
- Parse dates into real dates (not text) and apply a date format; keep the source's timezone semantics.
- Large data: put raw data on its own sheet as an Excel table, summaries on a separate sheet referencing it with `SUMIFS` / `COUNTIFS` formulas.
- Writing CSV back out: confirm delimiter, encoding (UTF-8 with BOM if the user opens it in Excel and it has non-ASCII text), and decimal separator.

<!-- Adapted from Anthropic claude-code skills/xlsx/SKILL.md (Apache-2.0). Modified for BunnyAgent. -->
