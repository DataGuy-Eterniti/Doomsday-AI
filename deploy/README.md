# Backend deployment preparation (not deployed)

Status: **prepared only.** No container has been built or deployed, no account was created, and nothing was
spent. Deploying needs explicit approval.

## What would be served

`python -m src.cli serve-public` runs the analyst UI in **public read-only mode**:

- Only the three curated databases (`src.ui.replay.CURATED_DBS`, about 79 MB) are served. These hold the same
  cases already published on the static site, plus the recorded block evidence behind them.
- GET only. The approve and dismiss route answers 403. There are no credentials, no inference and no
  blockchain requests.
- The server refuses to start unless a person sets `DOOMSDAY_PUBLIC_DEPLOY_APPROVED=yes` on the host.
- Rate limiting: 120 requests per minute per client (existing middleware), plus security headers and CSP.

Publishing the databases is itself a publication decision. They contain public Bitcoin data, OFAC SDN matches and
case records, and no credentials. Review them before staging them in `deploy/state/`, which is git-ignored.

## Bounded live mode

`python -m src.cli ui --demo --live --db data/state/<curated db>` runs locally on loopback. Visitors can pick
only a curated target. Each run has these properties:

- Credentials stay server-side.
- Every model HTTP attempt is logged to a ledger before it is sent, against a named person's authorization
  (`python -m src.cli live-authorize --by NAME --nvidia N`, where N ≤ 36).
- Limits: at most 12 model requests per run, one run at a time, at least 60 s between runs, and 2 runs per
  client per day. Client addresses are stored only as salted hashes.
- Evidence is recorded and hash-verified. No blockchain requests are made, and the source database is never
  written to.
- Guards: the evidence-bound narrative gate and the local injection guard.
- The result is read-only and in memory only. It is not a case, and nobody can decide it.

The only live target is the E024 repeated-amounts signal. The E010 sanctions case cannot be run offline,
because only 3 of the transactions it screened are in its recorded cache.

## Hosting comparison (docs read 2026-12-24)

| | Hugging Face Spaces (CPU basic) | Render (free web service) |
|---|---|---|
| Resources | 2 vCPU, 16 GB RAM, 50 GB disk | 0.1 CPU, 512 MB RAM |
| Disk | Not persistent ("lost whenever your Docker Space restarts") | Ephemeral; free services cannot attach a persistent disk |
| Idle behaviour | Sleeps "after a period of time if unused" (period not stated on the pages read) | Spins down after 15 min idle; about 1 min to spin up |
| Quota | Not stated on the pages read | 750 instance hours per workspace per month, then suspended |
| Secrets | Space Settings → Secrets: private, not copied to duplicates, runtime environment variables | Not stated on the free-tier page |
| Docker | Port 7860, user id 1000 | Any port except 18012, 18013 and 19099 |
| Blocker | Docs: "Gradio and Docker Spaces … require a paid plan to create" | 512 MB RAM is untested for this app; restarts "at any time" |

## Recommendation

1. **Keep the GitHub Pages replay as the public demo.** It is already live and costs $0.
2. **Hosted backend, if approved: Render free, read-only (`serve-public` without `--live`).**
   Hugging Face Docker Spaces need a paid plan to create, according to its own docs, so they are out under the
   $0 rule unless the existing account already allows them.
   Before relying on Render, two things need checking:
   - that the existing account works without a card;
   - that the app fits in 512 MB, by measuring a local container.
3. **Run live investigations locally** (`ui --demo --live`). On both free hosts the disk is ephemeral, so the
   append-only budget ledger would reset on each restart and the global budget could not be guaranteed. Hosting
   live mode needs persistent storage for the ledger, which neither free tier provides.
