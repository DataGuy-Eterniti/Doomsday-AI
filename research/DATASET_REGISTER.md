# Dataset register

## D1: Bitcoin mainnet block snapshot (in use)

| Field | Value |
|---|---|
| Source | Esplora REST API at `https://blockstream.info/api` ([API docs](https://github.com/Blockstream/esplora/blob/master/API.md)) |
| Access | Public, unauthenticated, read-only HTTP GET. Bounded client: 60-request budget, at most 1 request/s |
| Terms | Public ledger data. Esplora is open source (MIT). Public endpoint used at low volume under fair use |
| Retrieved | 2026-12-19T13:14:28.807Z to 13:15:46.161Z (run `E002-20261219T131428Z`) |
| Scope | Heights 980,788–980,793 (tip at retrieval: 980,798, so ≥ 6 confirmations) |
| Size | 6 raw blocks, 9.96 MB uncompressed; 27,669 txs; 64,832 outputs; 300-tx enriched fee sample |
| Integrity | Each block passed header-hash, Merkle-root and proof-of-work checks, API txid-order and metadata agreement, and an enriched output-value cross-check with 0 mismatches |
| Manifest | `data/manifests/E002-20261219T131428Z.json` (SHA-256 `d66bd66d21e9dd3f644daa78d0990dad4f036971eb264c70771c952152e1e7e1`) |
| Provenance | `data/provenance/E002-20261219T131428Z.json` |
| Personal data | Pseudonymous on-chain data only. No addresses or off-chain identities are stored |
| Reproduce | `python -m experiments.e002_bitcoin_snapshot --heights 980788,980789,980790,980791,980792,980793`, then compare `raw_sha256` |

Block hashes and raw-byte SHA-256 values:

| Height | Block hash | SHA-256 of raw block | Txs |
|---|---|---|---|
| 980788 | `0000000000000000000165b33e59de619ce4e083f7a9f490ffb5ca853074e2d3` | `abdfd014cc8e0a2b7c5693028be13e446f3d1f04c4be6513114cc7b82f0828e8` | 3,821 |
| 980789 | `00000000000000000000ad4d949a2fb5d6064ee5e21a074f9cf34e647c963ce7` | `92eb0970542a0a182d3b120fa91dc45754ae5c9153d300fb7b9808680450acb9` | 4,960 |
| 980790 | `000000000000000000020507fd14f0d397c01057dbc5322cb29ec48643602869` | `5ebd5c710ec161da654d483e7e175a7db4086253d520a68318a3c6462465c462` | 5,689 |
| 980791 | `00000000000000000001249b6676395aac584c57e9d7c86f38879b961a2f2e64` | `4fb71e04997decf035dca546b591ae0bf6a478d83d8ddddf7f48d70d1202c8ab` | 3,675 |
| 980792 | `000000000000000000011c4c1e23474d4f5304081bb5efa04206c7daa6201339` | `c325d48fedee319b83d4cfe299d74fcdedbdbc20f91fe2139a1563d6116567a9` | 6,207 |
| 980793 | `0000000000000000000083c6e68740e0c688956b6dc6d9b3fd00b8fb910eaebf` | `a0e97e48b4290d124930e25e4eb283b818e154c41b784e3669c4ae6f008b8bf3` | 3,317 |

## D2: Test fixtures (in use)

These are real historical data, checked into `tests/fixtures/` (27 KB total): the genesis block (height 0),
block 170 (the first peer-to-peer payment), and SegWit transaction
`a582ab31372072171fa8440a1011d964855c986b7ab6ec71b3c4625f37d4195f` from block 900,000.
Checksums are in `tests/fixtures/PROVENANCE.json`, and the generator is `tests/fixtures/fetch_fixtures.py`.

## D3: Synthetic controls (in use, simulated)

These are generated in E003 from seed `20261219` (`configs/e003_benford.yaml`). They are **simulated data**
with known ground truth, used only to validate and calibrate the instrument. They are never presented as
real-world evidence.

## D4: UCI BitcoinHeist Ransomware Address dataset (**verified, deferred**)

Status: metadata verified on 2026-12-19. **Not downloaded.** The team chose on 2026-12-19 to defer acquisition
(and the scikit-learn install) until after Phase 2, which now prioritises the investigation agent.

| Field | Verified value | How verified |
|---|---|---|
| Name / UCI id | Bitcoin Heist Ransomware Address / 526 | UCI API `https://archive.ics.uci.edu/api/dataset?id=526` |
| Dataset page | https://archive.ics.uci.edu/dataset/526/bitcoinheist+ransomware+address+dataset | HTTP 200 |
| DOI | 10.24432/C5BG8V | Dataset page HTML (the API's `doi` field is null) |
| Licence | Creative Commons Attribution 4.0 International (CC BY 4.0). Attribution required | Dataset page HTML (the API's `license` field is null) |
| Download URL | `https://archive.ics.uci.edu/static/public/526/bitcoinheistransomwareaddressdataset.zip` | HEAD returns HTTP 200. The commonly guessed `.../bitcoinheist+ransomware+address+dataset.zip` returns **404** |
| Archive size | 116,104,947 bytes (110.7 MiB) compressed | Page metadata `totalCompressedSize`. The server's HEAD sends no Content-Length or ETag |
| Contents | One file, `BitcoinHeistData.csv`, 235,882,597 bytes (225 MiB) | Page file listing |
| Published checksum | **None**. The page has no MD5 or SHA. We must compute our own SHA-256 at acquisition | Page searched for md5, sha and checksum: 0 matches |
| Rows / features | 2,916,697 instances; 10 columns; no missing values | UCI API |
| Schema | `address` (string), `year` (int), `day` (int, day of year 1–365), `length` (int), `weight` (float), `count` (int), `looped` (int), `neighbors` (int), `income` (int, **satoshis**), `label` (ransomware family name, or `white`) | UCI API `variable_info` |
| Time span | Bitcoin transaction graph, January 2009 to December 2018, in 24-hour windows | UCI summary |
| Research paper | https://ijcai.org/Proceedings/2020/0612.pdf (supplied by the team; not yet read or verified by us) | n/a |

**Construction caveats (from the UCI summary; they constrain any use):**

- **0.3 BTC filter.** Network edges transferring less than 0.3 BTC were removed when the graph was built.
  `income` is therefore truncated at the low end, so digit-distribution features will be biased and Benford's Law
  is not applicable to raw `income` without accounting for the truncation.
- **"white" means not known to be ransomware**, not confirmed innocent. Treat it as unlabelled background, not as a
  negative class with certainty.
- **Labels** come from three prior studies (Montreal, Princeton, Padua). They cover historical ransomware families
  only, not fraud or financial crime in general.
- **Unit of observation** is an address-day aggregate, not a transaction. The same address can appear on many dates,
  so splits must group by address and respect time.
- `address` and `label` must never be model inputs.

**Planned acquisition (when approved):** one download, no mirrors; streamed SHA-256; a 130 MB hard limit and a
timeout; ZIP CRC and size checks against the values above; read directly from the ZIP without extraction (saves
225 MB); provenance record and manifest; stored under git-ignored `data/raw/`.

## D5: E005 evidence snapshot (in use, real, recorded)

- **File:** `evals/e005/evidence_snapshot.json` (tracked, 23,597 bytes, SHA-256 `da11f4beadf514ef…`). The full
  hash is recorded in each E005 manifest `config.inputs`.
- **Content:**
  - Esplora responses recorded live on 2026-12-19 from `https://blockstream.info/api` with 7 GET requests (request
    log included): 3 transactions in block 980788, block 980788, and 3 addresses (the genesis address and two output
    addresses).
  - 4 signals computed offline from the verified E002 blocks (height 980793).
- **Use:** offline replay for the E005 hallucination evals. Unknown ids return 404, as the live API does.
- **Licence and privacy:** public ledger data. Addresses are pseudonymous, and no attribution is made or implied.

## D6: Live monitor blocks (in use, real, git-ignored)

- **Path:** `data/raw/monitor/<run_id>/block_<height>_<hash>.raw.gz`.
- **First set:** E004-20261219T141541Z, heights 980792–980799, 8 blocks, 12.7 MB compressed, 17 requests.
- **Verification:** each block's header hash, Merkle root, proof-of-work and prev-hash continuity were verified at
  ingestion. SHA-256 values are in the E004 manifest. The blocks are immutable and can be re-fetched by hash.

## D7: OFAC SDN list, Bitcoin (XBT) addresses (in use, official, recorded)

- **Publisher:** U.S. Department of the Treasury, Office of Foreign Assets Control. Specially Designated Nationals and
  Blocked Persons List, classic XML.
- **URL:** `https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.XML`. It redirects to a
  pre-signed URL on OFAC's GovCloud S3 bucket, which is allow-listed for this downloader only.
- **Retrieved:** 2026-12-19 by E007. Publish_Date 12/18/2026; 19,635 records; 29,717,514 bytes; SHA-256
  `85678d080394baa053f1cd85ad69e1a3586d781ea17e371e1cc9ef8de4623873`.
- **Storage:** the raw XML is in `data/raw/ofac/<run>/SDN.XML` (git-ignored). The tracked extract is
  `results/processed/e007_ofac_sanctions/<run>/xbt_addresses.json`, with an embedded SHA-256 over the address records
  that is checked on every load. Downstream code uses the newest E007 run whose manifest verifies.
- **Content used:** 533 valid XBT ids (531 distinct addresses, 65 entries); 1 rejected non-Bitcoin id.
- **Licence:** U.S. Government work, in the public domain in the U.S. (17 U.S.C. §105).
- **Personal data:** names of designated persons and entities, as published. They are used only for exact-match
  screening and shown to analysts with the match. No inference is made about other parties.
- **Use rule:** a match is a *screening hit for analyst review*, never a determination of wrongdoing.

## D8: Historical block for the E008 case

Block 617123 (`00000000000000000000479c…59be`), 1,168,099 bytes, SHA-256 `b01b5c94…a714c`. It was verified (hash,
Merkle root, PoW) and stored git-ignored in `data/raw/e008/<run>/`.

## D9: Backfill blocks (E009)

18 new final blocks in the range 980775–980804, 37.5 MB raw downloaded and about 29 MB stored gzip in
`data/raw/backfill/<run>/` (git-ignored). Each was verified at ingestion. 12 further blocks were reused from D1 and D6.

## Candidate datasets (not yet acquired; licence review required before use)

| Candidate | Purpose | Open questions |
|---|---|---|
| Elliptic Data Set (Bitcoin, labelled illicit/licit) | H2 controlled comparison, historical intelligence | Licence terms and permitted use in a competition; download size |
| Elliptic++ (transactions + actors) | Graph investigation and address-level labels | Licence; size |
| OFAC SDN list (digital currency addresses) | Sanctions screening intelligence | Update cadence; attribution requirements |

None of these has been downloaded. Each will be registered here with licence, checksum and retrieval time
before use.
