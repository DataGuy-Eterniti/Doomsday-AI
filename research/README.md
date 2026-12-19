# Research documentation

DOOMSDAYAI follows a reproducible research workflow: questions and hypotheses are fixed before analysis, every
dataset has recorded provenance, every run produces a checksummed manifest, and negative findings are kept.

| Document | Contents |
|---|---|
| [protocol.md](protocol.md) | Research questions, hypotheses, planned controlled comparisons, success criteria |
| [DATASET_REGISTER.md](DATASET_REGISTER.md) | Dataset register: source, licence/terms, retrieval, checksums, personal-data assessment |
| [experiment_log.md](experiment_log.md) | Chronological log of every run, with run IDs, configs, manifest SHA-256s and outcomes |
| [limitations.md](limitations.md) | Limitations, threats to validity and negative findings |
| [ai_assistance.md](ai_assistance.md) | Human authorship and AI-assistance disclosure |
| [plotting/](plotting/) | Figure code. Figures are rendered only from saved results JSON |
| [../evals/e005/](../evals/e005/README.md) | Hallucination-control eval set (30 scenarios), method and results; Future AGI vs deterministic checks |

Evidence locations:

- `data/manifests/<run_id>.json` holds the SHA-256 and size of every artefact, the config and the environment.
  Check them with `src.provenance.verify_manifest`.
- `data/provenance/<run_id>.json` holds dataset lineage for data-acquisition runs.
- `results/raw/`, `results/processed/` and `results/figures/` (with `FIGURES.json`) hold the outputs.
- `data/manifests/SUPERSEDED.json` lists runs that have been replaced, with the reason.
