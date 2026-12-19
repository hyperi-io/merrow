# merrow

Automate matching diagrams and charts, using your own style or the icon sets and standards the industry publishes.

merrow is a command-line tool that turns a small YAML file into Mermaid in your house style. `merrow diagram apply` restyles `.mmd` files you wrote in place. `merrow chart` draws charts from a TSV, YAML or JSON data file in the same style. By default each diagram renders to a light and a dark SVG.

merrow ships a small starter set of IBM Carbon icons. It builds the full Carbon set, less IBM's logos, and other [published icon sets](docs/icon-sources.md), such as AWS and Kubernetes, into packs from their free downloads. The [AWS profile](docs/examples/aws-web-app/) draws with AWS's group borders and icon sizes.

![merrow renders a diagram and checks its layout](https://raw.githubusercontent.com/hyperi-io/merrow/main/docs/img/merrow-demo.gif)

The full-size clip is on [hyperi.io](https://hyperi.io/open-source/merrow/).

## Quick start

On Linux and macOS the installer sets up merrow, the Mermaid bundle and the browser it renders with. It downloads uv first if you don't have it, and adds merrow to your shell's PATH. Debian and Ubuntu may ask for sudo to install the browser's libraries. For an existing uv, Windows or an install with no browser, see the [installation guide](docs/install.md).

```bash
git clone https://github.com/hyperi-io/merrow
./merrow/install.sh
```

If your shell can't find `merrow`, open a new terminal.

Save this diagram as `demo.yaml`:

```yaml
title: L2 Services -- Log pipeline
description: Shippers send logs to a collector, which writes them to a store.
nodes:
  - {id: shippers, label: Log shippers}
  - {id: collector, object: icon.server, label: Collector}
  - {id: store, object: icon.database, label: Log store}
edges:
  - {source: shippers, target: collector, label: logs}
  - {source: collector, target: store}
```

```bash
merrow graph render demo.yaml --out out
```

```text
{"diagram": "demo", "theme": "light", "svg": "out/demo-light.svg", "browser": "chromium-headless-shell"}
{"diagram": "demo", "theme": "dark", "svg": "out/demo-dark.svg", "browser": "chromium-headless-shell"}
```

Open `out/demo-light.svg` to see the diagram. Its Mermaid is in `out/demo.mmd`, and `merrow diagram lint out/demo.mmd` checks it against the diagram standard.

## What it does

- Shared objects such as `aws.s3` give a service the same label and icon in every diagram. You can add your own in a reference repo (see [Configuration](#configuration)).
- merrow builds a publisher's icon pack the first time a diagram needs it, from any source in its config. The [icon sources](docs/icon-sources.md) page gives each publisher's licence verdict.
- The bundled starter set (`icon.server`, `icon.database` and more) draws offline, with no download.
- [`merrow diagram lint`](style/diagrams.md) checks the source and measures the rendered layout: size, crossed lines, skip arrows, alignment and labels.
- The [Python readers](src/merrow/read/) bring Visio, PowerPoint, draw.io, Excalidraw, Graphviz, Structurizr and PDF drawings into your house style.
- An opt-in [agent skill](src/merrow/skill/SKILL.md) runs the same loop for Claude Code: `merrow skill install`.

## Configuration

Settings come in layers: merrow's defaults, then the reference repos you list, then `settings.yaml` in the working directory, then `~/.config/merrow/settings.yaml`, then `MERROW_*` environment variables. Your user file wins over the working directory's, so set `MERROW_REFERENCES='["<path>"]'` to point one run at another reference repo. A reference repo is where your company's objects, profiles and brand live, so merrow itself stays neutral. Ours is `hyperi-merrow`.

The settings you'll most likely change:

| Setting | What it does |
| --- | --- |
| `references` | Your reference repos, org first, then personal |
| `profile` | The look: `house`, `aws` or a reference repo's |
| `destination` | Where it's published: `page`, `slide` or your own |
| `font` | One font stack for every profile |
| `packs_dir`, `cache_dir` | Built icon packs and downloads, outside the repo by default |

A destination sets the width and height limits and which themes render. Set `font` to `[Arial, Helvetica, sans-serif]` for diagrams bound for PowerPoint and Visio. `merrow config get` prints every setting with all the layers merged.

## Documentation

- [docs/examples/](docs/examples/) -- worked examples: the diagram file, its Mermaid and its SVGs.
- [docs/architecture.md](docs/architecture.md) -- how the pieces fit, with diagrams.
- [style/diagrams.md](style/diagrams.md) -- the diagram standard lint holds you to, and [style/diagram-templates.md](style/diagram-templates.md) to start from.
- [src/merrow/skill/SKILL.md](src/merrow/skill/SKILL.md) -- the agent loop. `merrow skill install` puts it where Claude Code loads skills.
- [docs/icon-sources.md](docs/icon-sources.md) and [docs/source-register.yaml](docs/source-register.yaml) -- icon publishers and their terms. merrow keeps built packs out of your repo, and that page says which ones a licence lets you commit.

## Getting help

Open an issue: <https://github.com/hyperi-io/merrow/issues>

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) first. Start with its Context section.

## Licence

Apache-2.0. See [LICENSE](LICENSE).

Why Merrow? Because Lee, SQUIRREL!
