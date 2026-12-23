# Installing merrow

Other ways to install merrow than the [Quick start](../README.md#quick-start) script. That script fetches uv when you don't have it, for Linux (glibc) and macOS on x86_64 and arm64. Anywhere else, install uv yourself and follow the next section.

## With your own uv

On Debian and Ubuntu, the browser needs `libatomic1` and its system libraries first, which asks for sudo:

```bash
sudo apt-get update && sudo apt-get install -y libatomic1
uv tool install --python 3.15 'merrow[all]'
merrow tools ensure --install-deps
```

Elsewhere, leave out the first line and `--install-deps`. If the shell can't find `merrow`, run `uv tool update-shell` and open a new terminal. `merrow tools ensure` fetches the pinned Mermaid bundle and the headless browser merrow renders with. `--python 3.15` makes uv fetch that Python if you don't have it. Without the flag the install fails, or picks an old merrow. On a Linux without apt, install Chromium's system libraries with your package manager if rendering fails.

Windows is best effort. CI runs an install check there that doesn't block a merge. Install [uv](https://docs.astral.sh/uv/), then run the second and third commands without `--install-deps`.

## Without a browser

Plain `merrow` is the core. It writes Mermaid, applies a profile and checks a diagram's source, with no browser and no pack builds:

```bash
uv tool install --python 3.15 merrow
merrow graph write demo.yaml --out out
merrow diagram lint --no-render out/demo.mmd
```

`demo.yaml` is the diagram from the Quick start. The extras add the rest:

| Extra | Adds |
| --- | --- |
| `merrow[render]` | Rendering to SVG and the layout checks |
| `merrow[packs]` | Icon pack builds and the file readers |
| `merrow[all]` | Both |
