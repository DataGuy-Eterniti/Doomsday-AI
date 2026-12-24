# Public demo: hosting options and deployment checklist (prepared, not deployed)

The public demo is the static export of recorded investigations (`src/ui/export_static.py`). It has no server, no
database, no credentials and no way to start an investigation or record a decision. **Nothing is deployed until the
owner approves.**

## What was validated (2026-12-24)

Six recorded state databases were exported: E009, E004, three E010 runs and E018 (the list is in the commands
below).

| Check | Result |
|---|---|
| Pages and assets | 32 HTML pages, 23 assets (2 JS, 1 SVG, 20 case JSON exports), `_headers`, `.nojekyll`, `DEMO.json` |
| Internal links | Every relative `href`/`src` in every page resolves to an exported file. The export fails otherwise (`check_links`). |
| Inert content | No `<form>`, no inline `<script>`, no inline event handlers. No `fetch`/XHR/WebSocket/beacon in the 2 scripts. No `.sqlite`, `.db`, `.env`, `.py` or `.jsonl` files. The export fails otherwise (`validate_static`). |
| Credentials | Every page and asset is checked against key patterns at export time. A separate scan of the changed repository files and the export against the actual `.env` key values found none. |
| Labelling | Every page carries "Static export of recorded investigations ... Nothing on this site runs live". The mode pill reads "Public demo · read-only". |
| Browser, served over HTTP | Served from `127.0.0.1:8770` and loaded in headless Edge with the meta CSP: no console errors and no CSP refusals on 4 sampled pages. |
| Responsive layout | All 32 pages at exact 390 px and 1440 px viewports (64 checks) had no horizontal overflow and no overflowing element. 4 pages were also checked at 820 px. Headless Edge only: no physical devices, other browsers or screen readers. |

The 2 scripts only toggle the sidebar and highlight the evidence graph. Neither makes a network request. Search is
removed in the export because it needs the server.

## Options compared

Facts below are from each provider's documentation, read on 2026-12-24. Confirm them at sign-up: the pages read did
not state whether a card is required for Cloudflare or Vercel.

| | GitHub Pages | Cloudflare Pages | Vercel (Hobby) |
|---|---|---|---|
| Cost | Free for a public repository on GitHub Free | Free plan | "The Hobby plan is free" |
| New account | No: the repository is already public on GitHub | Yes | Yes |
| Custom security headers | **No** documented mechanism. Use `--meta-csp`, which covers the CSP except `frame-ancestors`. `X-Frame-Options` cannot be set. | **Yes**: the exported `_headers` file is applied as is | Yes, via `vercel.json` `headers` (not generated yet) |
| Deploy prebuilt files | Push to a branch (with `.nojekyll`) or an Actions artifact | Drag-and-drop a folder or zip, or `npx wrangler pages deploy <dir>`. The docs now steer new static sites to Workers Static Assets, and Direct Upload cannot later switch to Git. | "Other" preset with an output directory; CLI upload not confirmed in the pages read |
| Limits relevant here | Site ≤ 1 GB; soft 100 GB/month bandwidth | 20,000 files (Wrangler) or 1,000 files (drag-and-drop); 25 MiB per file | 100 GB transfer, 1M CDN requests per month |
| Use restrictions | Not for running an online business or e-commerce; a hackathon demo is not that | None found in the pages read | Fair-use page lists static sites as fair use |
| Site visibility | Always public | Public | Public |

## Recommendation

1. **GitHub Pages from an orphan `gh-pages` branch, exported with `--meta-csp`.** It is the simplest option: no new
   account, no card, the repository is already public, and nothing builds in CI. The cost is the missing
   `X-Frame-Options`/`frame-ancestors`, so another site could frame the demo. The risk is low because the pages
   have no forms, no actions and no data entry.
2. **Cloudflare Pages drag-and-drop**, if the full header set matters. The same folder works, and `_headers` is
   honoured. It needs a Cloudflare account.
3. Vercel adds nothing for a static folder and would need a `vercel.json`. Not recommended.

The export contains only public blockchain data, the public OFAC SDN list matches, recorded model notes and verifier
results. It contains no customer data and no credentials.

## Commands

Build and check the export (local; nothing is published):

```powershell
.venv\Scripts\python.exe -m src.ui.export_static --out build/demo --meta-csp `
  --db data/state/E009-20261219T144510Z.sqlite --db data/state/E004-20261219T141541Z.sqlite `
  --db data/state/E010-20261223T205312Z-E008.sqlite --db data/state/E010-20261223T212511Z-E008.sqlite `
  --db data/state/E010-20261223T212806Z-E008.sqlite `
  --db data/state/E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite
.venv\Scripts\python.exe -m http.server 8770 --bind 127.0.0.1 --directory build/demo   # preview
```

`build/` is git-ignored. After approval, publish to GitHub Pages:

```powershell
git worktree add --orphan -b gh-pages ..\doomsday-pages
Copy-Item -Recurse build\demo\* ..\doomsday-pages\
Copy-Item build\demo\.nojekyll ..\doomsday-pages\
git -C ..\doomsday-pages add -A
git -C ..\doomsday-pages commit -m "demo: static export of recorded investigations"
git -C ..\doomsday-pages push origin gh-pages
```

Then, in the repository on GitHub: Settings → Pages → Source "Deploy from a branch" → `gh-pages` / root. The site
URL will be `https://dataguy-eterniti.github.io/Doomsday-AI/`. Every link is relative, so the sub-path works.

Before publishing, run the credential scan once more and open a few pages from the preview server.
