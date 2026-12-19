---
name: merrow-diagrams
description: Draw, render and lint a diagram or a chart with merrow, from a diagram file, hand-written Mermaid, or a data file and a chart file, and record a terminal or web clip. Use when a page, slide or video needs a new or changed Mermaid diagram or data chart, or either fails merrow lint.
---

# Drawing a diagram with merrow

An agent writes a diagram file, never Mermaid styling. merrow turns the file into Mermaid in the profile's look, renders it and lints it. The rules are [diagrams.md](diagrams.md) beside this file, with a template a level in [diagram-templates.md](diagram-templates.md), and lint holds a diagram to them. This page is the loop.

1. Pick the level (L0 to L4) and a pattern. `merrow config get | jq '.patterns | keys'` lists them (jq is assumed installed). A path through several components is `data-path`, and config flowing to a runtime is `gitops-control`. Nothing fits: write the graph yourself.
2. Pick the objects. `merrow config get | jq -r '.objects | keys[]' | grep lambda` searches them, such as `aws.msk` or `aws.lambda`. Every titled icon in a pack listed under `generated_objects` is one once the pack is built, and a reference repo adds its own. `icon.server`, `icon.database`, `icon.queue` and others from a starter pack ship with merrow and draw under house. Under aws, draw a thing outside AWS with `aws.internet`, `aws.external`, `aws.server`, `aws.database` or `aws.office`. A thing only this diagram needs, such as a decision with `shape: diamond`, goes in the file's own `objects:` block, with merrow.yaml's keys. An object brings its `label`, `subtitle`, `class` and `shape`. A thing with no object is a fill or node with a `label` alone, drawn in the profile's plain `part` class.
3. Write the file. `merrow graph schema` prints its JSON Schema. A file takes a pattern, its own `nodes`, `edges` and `groups`, or both: add nodes and edges beside a pattern when it lacks a box you need. `profile: aws` in the file draws it in that profile for validate, write and render, and lint reads it from the Mermaid, so no step needs `--profile`. Pairs, such as six workloads each calling its own service, draw tall and narrow left to right. `direction: TB` puts them in two rows.

   ```yaml
   title: L2 Services -- Log pipeline
   description: Log shippers reach the collector through a Network Load Balancer. The collector produces to Amazon MSK, and the archiver writes Amazon S3.
   pattern: data-path
   fills:
     senders: [{label: Log shippers}]
     intake: [aws.nlb, {label: Collector}]
     bus: [aws.msk]
     loader: [{label: Archiver}]
     store: [aws.s3]
   ```

4. `merrow graph validate file.yaml`. Fix every line it prints and run it again.
5. `merrow graph render file.yaml --out out/ --page` writes `out/file.mmd` and a light and a dark SVG. Its last JSON line has `page`: the Markdown that puts the diagram on a page.
6. `merrow diagram lint out/file.mmd` renders it and measures it against the destination's column, width and height and the profile's node and arrow limits. A diagram for a deck takes `--destination slide` on both commands. Fix a layout finding in the file: split the diagram, move detail down a level, or mark a path optional. Never fix it with styling. A `warn` line is an alignment rule the layout misses, which fails nothing: give the boxes in one rank the same outline and number of label lines to clear A1 and A2.
7. Open both SVGs. Lint can't see contrast or a box that isn't in the code. It sees lines drawn on top of each other only when they read as an arrow the diagram doesn't have (A6).
8. Paste the `page` text into the page and finish its caption: `*Figure N. <title>.* Up: <parent>.` It is the `mermaid` fence, or image lines where the page's renderer can't draw the diagram: a docs page loads no icon pack, so a diagram with icon nodes goes in as its two SVGs, with the diagram file beside them ([diagrams.md](diagrams.md), "Page wrapper").

No Chrome on the host: `merrow diagram lint --no-render` runs the source pass alone. Say "not rendered" when you report it.

Hand-written Mermaid works too. Write the body with its `accTitle` and `accDescr` lines, and name each object as `bus:::aws-msk`, the object id with dots as hyphens, after a shape if you want your own label (`topics[("Raw topics")]:::aws-msk`). `merrow diagram apply page.md` adds the frontmatter and the class block, and fills in a bare object's label. A label you wrote stays. A sequence, ER or class diagram names no object, so apply gives it the frontmatter alone. Never type frontmatter, `classDef` or `style` lines.

A tool that writes Mermaid does the same: the body, its `class a,b ingest` lines and an empty `%% merrow:begin` / `%% merrow:end` pair, then `merrow diagram apply`. Apply exits 0 and prints `changed` or `unchanged` a file. A missing file or profile, an object the profile can't style, or a marker with no partner exits 2 with the reason, and no file is written.

## Charts

A chart is plotted data: a benchmark, a comparison, a trend. The rules are [charts.md](charts.md) beside this file. Keep the data file plain, one row a result, and put what the chart says in a chart file beside it.

1. Write the data as TSV with a header row, unit in brackets or a `unit` column, and `# source: <script>` on top. Keep values as measured. A cell that isn't a number is reported as skipped, never dropped silently.
2. Write the chart file. `merrow chart schema` prints its fields. The title states the finding, and `{wins}`, `{total}`, `{max}` and the rest fill from the data, so it can't go stale:

   ```yaml
   kind: dot
   data: how-fast.tsv
   title: Against these alternatives, grippo takes up to {max:.0f}x fewer instructions
   subtitle: Times fewer instructions, geometric mean of each job's rows. 1x is level.
   conclusion: grippo takes fewer instructions than each alternative, up to {max:.0f}x fewer.
   axis: Fewer instructions than the alternative (log scale)
   filled: {default_choice: "yes"}
   sub: against {baseline}
   legend: {filled: first choice, hollow: another alternative}
   ```

3. `merrow chart render how-fast.yaml --out docs/img --page` writes a light and a dark SVG and prints each drawing's findings and skipped rows, then the `<picture>` block. It exits 1 on a finding: fix the chart file, never the SVG. `--destination slide` or `video` adds PNGs.
4. Open both SVGs. Lint measures overlaps, contrast and the axis, not whether the title is true.

## Clips

A clip is a terminal or web walkthrough as an animated image, for a README, a docs page or a video. Write a clip file, one clip each, and `merrow clip schema` prints its fields.

```yaml
kind: terminal
setup: cd demo
scenes:
  - title: Draw it, light and dark
    steps:
      - run: merrow graph render pipeline.yaml --out out/
  - title: Lint what it drew
    steps:
      - run: merrow diagram lint out/pipeline.mmd
```

A terminal clip types each step at a shell prompt, records it with VHS and waits for the prompt before the next. `wait: <ms>` pauses in place of the prompt, and `cut_after: <ms>` shows a long step's first moments, then jumps to its end. `in: repl` runs a scene in one interpreter session. A `session` runs every scene in a shell opened off screen, such as `ssh lab`. A web clip has a `url` (a path is a file beside the clip file) and `click`, `tap`, `type`, `press` and `wait` steps, recorded in merrow's Chrome and cropped by `crop`. `choose: {label, option}` picks from a dropdown such as an antd Select, `code: {editor, text}` types into an editor with no label such as Ace, and `goto` opens another page. `setup` steps run before the clip starts and are cut from it: sign in there with `fill: {label, env}`, which fills a field from an environment variable and never prints it.

1. `merrow tools ensure --clip` fetches the pinned VHS and checks the host's ffmpeg can write each format. ffmpeg is never bundled.
2. `merrow clip render tour.yaml --out docs/img` writes `tour.webp` and a poster `tour.png`, and prints a JSON line a file. `--format webp,mp4,gif,apng,jxl` picks others, and `--theme` picks a terminal's look: `house`, `solarized-dark`, `solarized-light`, a theme a reference repo adds under `clip.themes`, or any VHS built-in name.
   `end_frame: end.svg` holds an SVG, such as the diagram the clip draws, at the clip's size after the last frame, for `end_seconds` or the config's `clip.end_frame.seconds`, and the poster is then that frame. `--shots` also writes each scene's last frame as `tour-<n>.png`, and a web clip's scenes are its steps.
3. Link the WebP as an image with alt text that says what the clip shows. Keep it under 10 s, and cut a long step with `cut_after`.

Animated WebP is the default: small, and every current browser plays it. MP4 is smaller still but a README can't play it inline. GIF is 256 colours. APNG and JPEG XL come out many times the WebP's size for a terminal, and Edge doesn't decode JPEG XL.

## What goes wrong

- A home-made renderer or apply script. merrow's commands are the tooling.
- A chart drawn by hand in matplotlib or a spreadsheet when `merrow chart` has the kind. Where it doesn't, copy the tokens from charts.md.
- A long chain in one row. The writer stacks a chain past four ranks in stages, so let it. Edges between stages join stage to stage, so the picture no longer says which box hands over. Where that matters, say it in the caption or draw the hand-over as its own L4 diagram. A system boundary whose inside runs past the profile's `stack_after` columns is stacked the same way: the boundary lays out across, its neighbours sit above and below, and their arrows land on the boundary, not the box inside.
- A dropped optional path. Mark the edge `optional: true` and it draws dotted, with its label.
- A node or arrow that isn't in the code. Diagrams come from reading the code, never from imagination.
- An L2 to L4 diagram drawn without its parent. Open the parent first and reuse its ids, labels and objects. A box the parent lacks is a change to the parent in the same PR.
- ASCII art or a `text` block standing in for a diagram. Convert any you find on a page you edit to Mermaid, and never turn Mermaid into text or an image.
- An intro or caption that restates the picture, or names a colour or a dash. Words beside a diagram carry only what the picture can't show: why, the limits, what is optional.
- Hexagons, `graph TD` and `style` lines. Lint fails them.
- A copy of every Availability Zone. Draw the zone once, labelled with its count (`Availability Zones x2`), with one subnet group per tier inside it and one node per tier (`Web servers`, subtitle `Auto Scaling group`). Mermaid can't draw a group that crosses another, so an Auto Scaling group or subnet group that spans zones becomes a subtitle, not a group. Say how many zones in the description.
