# Plugin guide

A menu-driven Q&A for audio effects plugins (EQ, compressor, reverb). Nobody types a question: you pick a **plugin**, a **setting** and a **style**, and get practical guidance built only from your own production notes, presets and tutorials. Every point shows the number of the source it came from.

The `kb/` folder ships with **sample notes written for this demo**. Replace them with your own and the menus change to match.

## How it works

- The menus are built from the files in `kb/`: plugins, their settings, and the styles that have a note for each setting.
- Advice is assembled from those files, never generated, so it stays grounded in your material. If a style has no note yet, the page says so and shows the general guidance.
- Several sources can cover the same setting (a note, a preset sheet, a tutorial). Their points are merged and numbered.

## Add your own notes

One Markdown file per source, per plugin setting. Files are read in name order, which also sets the menu order (`01-...`, `02-...`).

```
---
plugin: EQ
setting: Low cut (high-pass)
kind: note              # note, preset or tutorial
title: Production notes: high-pass filtering
---
## How it works
- What the setting does.
## Starting point
- Values to start from.
## Watch out
- Mistakes and checks.
## Style: Hip-hop
- Values for this style.
```

Every line under a heading is one point. Add as many `## Style: ...` sections as you like. A file that cannot be read is skipped and logged with its name, and the rest still load.

## Run it

```
pip install -r requirements.txt
python server.py          # http://localhost:10000
python -m unittest discover -s tests
```

Settings: `PORT` (default 10000) and `KB_DIR` (default `kb`).

## Deploy on Render (free)

`render.yaml` describes a free web service. In Render choose **New > Blueprint**, point it at this repo, and apply. The free plan sleeps when idle and takes about a minute to wake. The notes live in the repo, so nothing is lost on restart.

## API

- `GET /api/menu` the plugins, settings and styles
- `GET /api/advice?plugin=EQ&setting=Low+cut+(high-pass)&style=Hip-hop` (`style` is optional)
- `GET /healthz`

## License

MIT
