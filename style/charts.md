# Charts

A chart explains one finding and spends the reader's screen on nothing else. `merrow chart render` draws it from a data file and a chart file, in the house look, light and dark. The look is set here and in the profile's `chart` tokens, never in the chart file.

- The title states the finding as a sentence. The subtitle states the measure, the unit and the scale ("log scale").
- Label the data, not a key. A value sits beside its dot, a name beside its row. A key appears only for 2 to 4 series that can't be labelled in place, in one line above the plot, never in a fold.
- Two text colours: ink for what matters, muted for the rest. Colour in text only on a mark's own label, in that colour's text shade.
- Never truncate and never rotate. A long name wraps to a second line.
- No frame, no ticks, no axis line on the value axis. Gridlines along the value axis only, quiet: near 1.5:1 on the canvas.
- A rule heavier than the grid at the value that means something: 1x for a ratio, 0 for a change.
- A log axis once values spread past 10x, ticks at 1-2-5 written as plain numbers.
- One colour doing one job: category 1 for the result, the loss colour for the wrong side of parity, grey for context.
- Sort by the value the title is about, unless the order is natural.
- Text meets 4.5:1 and marks 3:1 on their canvas. Gridlines and the faint range bar are exempt, because their values are written as text.

`merrow chart lint` and every render check what can be measured: a truncated label, text off the canvas, a label on a dot or on another label, a colour under its floor, a linear axis past 10x, ratios across 1 with no parity rule, an SVG over 100 KB, empty alt text, and more rows than a slide holds.

## Kinds

| Kind | For | Its form |
|---|---|---|
| `dot` | a value a row, such as a ratio against a baseline | a dot on a stem from parity, its value beside it. `pick` and `range` put one dot a subject over a faint bar spanning the rest. `split` draws small multiples on one shared axis |
| `dumbbell` | before and after, or ours against theirs | a hollow muted dot, a filled one, a line between, an optional reference tick |
| `heat` | a grid of ratios, such as threads by case | cells coloured from neutral to costly, each cell's text in whichever of ink and white reads better on it |

`page` writes SVGs, light and dark on GitHub's `#0D1117`. `slide` scales type by 1.7 and writes a 16:9 PNG at 2x beside the SVG, at most 12 rows. `video` writes 1920x1080 and 3840x2160 PNGs.

## Tokens

The `chart` group in `src/merrow/profiles/house.tokens.json` and `house-dark.tokens.json` is the SSoT. A matplotlib chart copies these values.

| Token | Light | Dark |
|---|---|---|
| canvas | `#FFFFFF` | `#0D1117` |
| ink | `#000647` | `#E6EDF3` |
| muted | `#6B7280` | `#8B949E` |
| grid | `#D3D3D3` | `#2D333B` |
| range | `#D3E3F0` | `#1E3A52` |
| loss, mark and text | `#C2410C` | `#FF8F5A` |
| category 1 to 4 | `#0072B2` `#009E73` `#CC79A7` `#000000` | `#56B4E9` `#009E73` `#CC79A7` `#0072B2` |
| category text 1 to 4 | `#0072B2` `#007A5A` `#A8507F` `#000000` | `#56B4E9` `#009E73` `#CC79A7` `#4D9DE0` |
| cost scale | `#FCE3D3` to `#C2410C` | `#3D2516` to `#F0883E` |

Type is Inter, embedded in each SVG with only the glyphs it draws: title 17 px at weight 650, labels 13 at 500, values 12.5 at 600, second lines 11.5, ticks 12. A dot is 70 px2, a row 40 px, the plot 440 px wide.
