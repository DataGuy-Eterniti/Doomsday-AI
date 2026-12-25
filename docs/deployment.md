# Public demo: hosting decision and deployment (deployed 2026-12-24)

**Live:** https://dataguy-eterniti.github.io/Doomsday-AI/ — static export of recorded runs; nothing runs live.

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

## Decision: GitHub Pages through a manual workflow

GitHub Pages is selected. Eligibility, checked with the GitHub API on 2026-12-24:

- The repository `DataGuy-Eterniti/Doomsday-AI` is **public** and owned by a personal account (not an organization).
  The publishing account has admin rights.
- Pages was not enabled before approval. It was enabled on 2026-12-24, after approval, with source "GitHub Actions".
- GitHub Free supports Pages for public repositories, so no visibility change and no payment are needed.
- The site will be public, like the repository.

What is deployed:

- **`demo-site/`**: the only folder that is published. It is the export of the six recorded databases, built with
  `--meta-csp`. `demo-site/DEMO.json` lists every file with its SHA-256; that list is what is being approved.
- **`.github/workflows/pages.yml`**: runs only by hand (`workflow_dispatch`) and only if the confirmation input is
  the word `PUBLISH`. It never runs on push. A `check` job re-runs `python -m src.ui.export_static --check
  demo-site` and stops on any problem. Only then does the `deploy` job upload `demo-site/` (and nothing else) to
  Pages.
- The check refuses:
  - broken internal links;
  - forms, inline scripts or event handlers;
  - scripts that make network requests;
  - data or code files (`.sqlite`, `.db`, `.env`, `.py`, `.jsonl`);
  - credential patterns, email addresses, local file paths and named-approver fields;
  - pages without the "recorded, not live" banner;
  - any file that is not in, or differs from, the approved list in `DEMO.json`.

Validation of the current `demo-site/` build:

- **Content:** `--check` reports **publishable**, with 32 pages and 23 assets.
- **Layout:** all 32 pages served over loopback HTTP were checked at exact 390, 820 and 1440 px viewports. That is
  96 checks, with no horizontal overflow.
- **Browser console:** no CSP refusals or script errors on the sampled pages.
- **Personal data:** a scan for names, emails and local paths found none.

Residual risk: GitHub Pages cannot send `X-Frame-Options` or `frame-ancestors`, so another site could frame the
demo. The pages have no forms, actions or data entry.

Alternatives, if headers matter: Cloudflare Pages drag-and-drop of the same folder honours `_headers` but needs an
account. Vercel adds nothing for a static folder.

## Deployment record (2026-12-24)

- **Run 51659891644 failed** at `deploy-pages@v4`, which could not find the uploaded artifact. The check job
  passed. A re-run failed with a duplicate artifact.
- **Fix:** the actions were updated to their current major versions (checkout v7, setup-python v7,
  configure-pages v6, upload-pages-artifact v5, deploy-pages v5).
- **Run 51661008438 succeeded.**
- **Public check:**
  - all 32 pages and 24 of 25 listed assets were fetched byte-identical to the SHA-256 list in `DEMO.json`;
  - every page carries the recorded-data banner;
  - `.nojekyll` is not uploaded (v5 skips hidden files; not needed for an Actions deployment);
  - probes for `data/state/`, `api/cases` and `index.sqlite` return 404;
  - 96 exact-viewport checks at 390, 820 and 1440 px on the public URL found no overflow.
- **Later update:** the demo was rebuilt to add the fresh E024 case and republished with the same workflow.

## Deployment record (2026-12-25): interactive replay and case cards

- **Run 51782900082 succeeded.** This was a fresh run of commit `551331a`, not a re-run.
- **Workflow changes:** each run now uploads and deploys an artifact named after that run and attempt, and re-run
  attempts are refused. A stale `github-pages` artifact can therefore no longer cause a duplicate-artifact failure.
- **Public file check:** 64 of the 65 files in `DEMO.json` are byte-identical to the SHA-256 list. That covers all
  38 pages, and every page carries the recorded-data banner. `.nojekyll` is the exception: it is still not
  uploaded.
- **Probes:** `data/state/`, `api/cases`, `index.sqlite`, `live`, `live/run` and `.env` return 404.
- **Browser check:** run in a fresh, signed-out headless Edge profile. No JavaScript errors were reported.

  | Area | Result |
  |---|---|
  | Picker | 4 case cards; "Evidence details" shows the original case ID |
  | Investigations | 21 cards; no routine result is styled as an alert |
  | Replay | Controls appear; play revealed 7 of 28 steps in 4.5 s; "Show all" revealed 28/28 |
  | E024 case | Title "Suspicious Transaction Pattern"; 5/5 evidence in green; "Narrative rejected" in red; block hash under evidence details |
  | Mobile (390 px) | The navigation drawer opens |
  | Brand | 52 px logo; title not clipped; subtitle on two lines; footer ends "Built for Future AGI Hacks · Geek Room × Future AGI" |

## Deployment instructions (for updates)

1. Rebuild and check, only if the recorded data changed (otherwise skip):

   ```powershell
   .venv\Scripts\python.exe -m src.ui.export_static --out demo-site --meta-csp `
     --db data/state/E009-20261219T144510Z.sqlite --db data/state/E004-20261219T141541Z.sqlite `
     --db data/state/E010-20261223T205312Z-E008.sqlite --db data/state/E010-20261223T212511Z-E008.sqlite `
     --db data/state/E010-20261223T212806Z-E008.sqlite `
     --db data/state/E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite `
  --db data/state/E024-20261224T203309Z-E018-20261224T005043Z-llm-E009-20261219T144510Z.sqlite
   .venv\Scripts\python.exe -m src.ui.export_static --check demo-site
   .venv\Scripts\python.exe -m http.server 8771 --bind 127.0.0.1 --directory demo-site   # preview
   ```

2. Commit `demo-site/` and `.github/workflows/pages.yml`, then push. This makes the folder visible in the public
   repository, but nothing is served yet.
3. On GitHub: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
4. **Actions → Publish static demo (manual) → Run workflow**, type `PUBLISH`.
5. Open `https://dataguy-eterniti.github.io/Doomsday-AI/workspace/overview/` and spot-check a case page on a phone.
   Every link is relative, so the `/Doomsday-AI/` sub-path works.

To withdraw the site: Settings → Pages → Unpublish site (or disable Pages).
