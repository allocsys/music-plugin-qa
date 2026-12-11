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

## Charts

A note can add the numbers to draw under `## Chart` (general) or `## Chart: <style>`. The page draws them as inline SVG from simple models, so they show the shape of a setting, not a measurement of any plugin. A note without chart lines simply has no chart.

```
## Chart: Pop
- bell freq=275 gain=-2 q=1.4
```

Shapes: `highpass freq slope`, `bell freq gain q`, `shelf freq gain` (these three can share one chart), `comp ratio reduction`, `envelope attack release` (ms), `reverb predelay` (ms) `time` (s).

## Upload notes from the browser

Set `ADMIN_KEY` and open `/admin`. Paste a note or pick a `.md` file, give it a file name, and press **Check only** to validate or **Save note**. The menus on the main page update straight away. An uploaded note with the same file name as a built-in one replaces it; removing the upload brings the built-in one back.

- With `DATABASE_URL` set, uploaded notes are kept in Postgres (table `plugin_notes`, separated by `NOTES_NAMESPACE`, default `plugin-guide`), so they survive restarts and deploys.
- Without it, they go to `NOTES_DIR` (default `data/notes`). Free Render wipes that on every restart, which is fine for a demo; the page says so.
- Without `ADMIN_KEY`, `/admin` does not exist. The key is sent in a header, wrong keys are throttled per IP, and notes are limited to 20 KB and 100 uploads.

## Run it

```
pip install -r requirements.txt
python server.py          # http://localhost:10000
python -m unittest discover -s tests
```

Settings: `PORT` (default 10000), `KB_DIR` (default `kb`), `ADMIN_KEY`, `DATABASE_URL`, `NOTES_DIR`, `NOTES_NAMESPACE`. Set `TEST_DATABASE_URL` to also run the Postgres tests.

## Deploy on Render (free)

`render.yaml` describes a free web service. In Render choose **New > Blueprint**, point it at this repo, and apply. The free plan sleeps when idle and takes about a minute to wake. The built-in notes live in the repo, so nothing is lost on restart. To keep uploads, add `ADMIN_KEY` and `DATABASE_URL` in the service environment.

## API

- `GET /api/menu` the plugins, settings and styles
- `GET /api/advice?plugin=EQ&setting=Low+cut+(high-pass)&style=Hip-hop` (`style` is optional)
- `GET /healthz`
- `GET /admin` and `/api/admin/notes` (admin key required, see above)

## License

MIT
