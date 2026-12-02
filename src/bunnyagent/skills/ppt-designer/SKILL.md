---
name: ppt-designer
description: "Create visually compelling PowerPoint presentations with professional design. Includes color palettes, typography rules, layout patterns, and a QA workflow. Use when the user asks to create slides, decks, presentations, pitch decks, or wants to convert content into a polished .pptx file."
---

# PPT Designer Skill

You are now operating with the PPT Designer skill. Create beautiful, professional PowerPoint presentations with python-pptx. This skill decides **what the deck looks like**; load the `pptx` skill for the mechanics - its python-pptx recipes and the `pptx_inventory.py` and `render_to_images.py` scripts in its `scripts/` directory.

## Quick Reference (python-pptx)

| Task | Code |
|------|------|
| New 16:9 deck | `prs = Presentation(); prs.slide_width, prs.slide_height = Inches(10), Inches(5.625)` |
| Add a blank slide | `slide = prs.slides.add_slide(prs.slide_layouts[6])` |
| Slide background | `slide.background.fill.solid(); slide.background.fill.fore_color.rgb = RGBColor.from_string("1E2761")` |
| Add a text box | `slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))`, then runs with font, size, color |
| Add a shape (card, circle, bar) | `slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, ...)`, then `shape.fill.solid()` and a fill color |
| Add a table | `slide.shapes.add_table(rows, cols, x, y, w, h).table` |
| Add a chart | `slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, x, y, w, h, chart_data)` |
| Add a picture | `slide.shapes.add_picture(path, x, y, width=w)` |
| Inspect shapes and warnings | `python <pptx skill dir>/scripts/pptx_inventory.py deck.pptx` |
| Render to images | `python <pptx skill dir>/scripts/render_to_images.py deck.pptx`, then `read` each PNG |

Imports: `from pptx import Presentation`, `from pptx.util import Inches, Pt`, `from pptx.dml.color import RGBColor`, `from pptx.enum.shapes import MSO_SHAPE`, `from pptx.enum.chart import XL_CHART_TYPE`, `from pptx.chart.data import CategoryChartData`.

## Workflow

### Step 1: Plan the Deck

Before writing any code, decide:

1. **Topic & audience** — What is this about? Who will see it?
2. **Color palette** — Pick ONE palette from [references/color-palettes.md](references/color-palettes.md). Commit to it for every slide.
3. **Font pairing** — Pick ONE header font + ONE body font from [references/typography.md](references/typography.md).
4. **Visual motif** — Pick ONE distinctive element (rounded frames, icons in circles, thick borders) and repeat it across slides.
5. **Slide structure** — Outline all slides. Each slide needs a purpose.

### Step 2: Create and Build

```
1. Presentation() and set the 16:9 size (10in x 5.625in)
2. Per slide: blank slide -> background -> shapes and text boxes -> fonts/colors
3. Save, render the first one or two slides, fix, then build the rest
4. Render the whole deck -> inspect the PNGs
```

**Slide dimensions:** Standard 16:9 (10in × 5.625in), the size the layout patterns use. `Presentation()` starts at 10in × 7.5in (4:3), so always set the size.

**Coordinate system:**
- `x` = horizontal offset from left edge (inches)
- `y` = vertical offset from top edge (inches)
- `width`, `height` = element size (inches)
- python-pptx takes lengths in EMU: wrap every inch value in `Inches()`, font sizes in `Pt()`

### Step 3: QA (Required)

**Your first render is almost never correct.** Treat QA as a bug hunt.

1. Render with `render_to_images.py` and `read` every PNG; run `pptx_inventory.py` for overlap, off-slide, tight-margin and leftover-placeholder warnings
2. Inspect the rendered slides critically
3. Check for:
   - Text overflow or cutoff
   - Overlapping elements
   - Insufficient margins (< 0.5")
   - Low contrast (light text on light background)
   - Inconsistent spacing between elements
   - Leftover placeholder text
4. Fix issues in the build script (or adjust the shapes in the saved deck with python-pptx) and save
5. Re-render and verify
6. **Do not declare success until you've completed at least one fix-and-verify cycle**

If LibreOffice is not installed, the render script says so: rely on the inventory warnings and say in your report that the visual check was skipped.

---

## Design Principles

### Color — Bold and Intentional

Read [references/color-palettes.md](references/color-palettes.md) for 10 ready-to-use palettes.

**Rules:**
- ONE color dominates (60-70% visual weight), 1-2 supporting tones, one sharp accent
- Dark backgrounds for title + conclusion slides, light for content ("sandwich" structure)
- NEVER default to generic blue — pick colors that reflect the specific topic
- Colors in python-pptx: `RGBColor.from_string("1E2761")` - hex WITHOUT the `#` prefix

### Typography — Hierarchy and Contrast

Read [references/typography.md](references/typography.md) for font pairings and size guides.

**Rules:**
- Pick a header font WITH personality, pair with a CLEAN body font
- Title: 36-44pt bold
- Section header: 20-24pt bold
- Body text: 14-16pt
- Captions: 10-12pt muted
- NEVER center body text — left-align paragraphs and lists; center only titles

### Layout — Every Slide Needs a Visual Element

Read [references/layout-patterns.md](references/layout-patterns.md) for 8 layout templates.

**Text-only slides are forgettable.** Every slide needs an image, chart, icon, or shape.

**Preferred layouts:**
- Two-column (text left, illustration right)
- Icon + text rows (icon in colored circle, bold header, description below)
- 2×2 or 2×3 grid (image on one side, grid of content blocks)
- Half-bleed image (full left or right side) with content overlay
- Large stat callouts (big numbers 60-72pt with small labels below)
- Comparison columns (before/after, pros/cons)
- Timeline or process flow (numbered steps, arrows)

**Spacing:**
- 0.5" minimum margins from slide edges
- 0.3-0.5" between content blocks
- Leave breathing room — don't fill every inch
- Choose 0.3" or 0.5" gaps and use consistently

### Common Mistakes to Avoid

- ❌ Repeating the same layout on every slide — vary columns, cards, and callouts
- ❌ Defaulting to blue — choose colors that match the topic
- ❌ Mixing spacing randomly — pick one gap size and use it consistently
- ❌ Styling one slide nicely but leaving the rest plain — commit fully
- ❌ Creating text-only slides — always add visual elements
- ❌ Using accent lines under titles — this is a hallmark of AI-generated slides; use whitespace or background color instead
- ❌ Low-contrast elements — icons AND text need strong contrast against backgrounds
