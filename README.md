# Daily Brief — rendered page

Static render of Mohammed's morning brief (cron job `6eeba6f51b2c`): Doha weather, prayer times,
calendar state, Qatar/Gulf and AI news with source links, plus a "not checked" box.

- `render.py` — reads the newest cron audit file, extracts its `## Response`, writes `docs/`
- `docs/index.html` — latest brief, `docs/briefs/YYYY-MM-DD.html` — one page per day
- `docs/briefs/YYYY-MM-DD.pdf` — same page printed by headless Edge
- Published with GitHub Pages from `/docs` on `main`

Regenerate:

```bash
C:/Users/qtr_q/AppData/Local/Programs/Python/Python312/python.exe render.py
```

Backfill:

```bash
python render.py --src <cron-output.md> --no-pdf   # then make_pdf() per page
```
