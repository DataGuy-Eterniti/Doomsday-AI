# Public read-only demo: architecture (prepared, not deployed)

Status: **design only.** Nothing is deployed. A public deployment needs the project owner's explicit approval. Until
then the workspace runs on loopback only (`--demo` refuses any non-loopback peer or host).

## Goal

Let judges open the workspace in a browser without installing anything, while making it impossible for a visitor to:
read credentials, trigger inference or network calls, record an analyst decision, or mistake recorded data for live
monitoring.

## Shape

```
visitor ──HTTPS GET──▶ static host (CDN) ──▶ pre-rendered HTML + /static assets
                                              (no application server, no database, no keys)
```

The recommended form is a **static export**, not a hosted copy of the FastAPI app:

1. Run the workspace locally in `--demo` mode against the chosen recorded databases.
2. Crawl the GET pages: the eight workspace sections, the queue, every case page, the case JSON exports and the
   static assets. Save them as files with relative links. A small script is needed, in the same style as
   `cdp_shots`; it has not been written yet.
3. Add a `DEMO.json` that lists every source database and manifest SHA-256, so each page traces to a verified run.
4. Publish the folder to a static host. Publishing requires approval.

A static export removes whole classes of risk. There is no process to send an LLM request, no `/alerts/investigate`
endpoint, no decision form handler, no `.env` on the host and no SQLite file to download.

## Controls (each applies even if the static route is not chosen)

| Risk | Control |
|---|---|
| Credentials exposed | The export contains only rendered HTML, CSS, SVG and JS. `.env` is never read by the exporter. Before publishing, a check greps the output for `FI_`, `NVIDIA`, `API_KEY` and `SECRET` and fails on any hit. |
| Paid or third-party calls | There is no server. The local `--demo` mode already returns 403 for `POST /alerts/investigate` and decisions. |
| Writes or decisions | Decision forms are not rendered in demo mode. The banner reads "Read-only local demo. Analyst decisions require authenticated mode." |
| Mistaken for live monitoring | Every page carries "Recorded activity from stored runs, not a live feed", and the mode pill reads "read-only". |
| Accusation or compliance claims | Copy states that screening matches are for qualified analyst review and are not findings. There is no automated blocking, freezing or filing, and no claim of legal compliance. |
| Framing or injection | Content-Security-Policy `default-src 'self'` with no inline scripts, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`. Configure the same headers on the static host. |
| Search | Static pages cannot run the `/search` endpoint. The export either omits the search box or replaces it with a client-side index of case ids, heights, txids and addresses from the exported pages. |
| Personal data | Inputs are public blockchain data and the public OFAC SDN list. No customer data is present. |

## If a live server is ever preferred

Run the same app behind a reverse proxy, with demo mode extended to accept the proxy's host. Allow GET and HEAD only
at the proxy, and keep no keys in the process environment. This requires a code change to the loopback check in
`src/ui/security.py`, a review, and the owner's approval. It is **not** implemented.
