# BPK Dashboard

Research infrastructure for the German federal press conferences
(*Bundespressekonferenzen*, BPK) published by the Jung & Naiv channel.

The long-term goal is a reproducible corpus and analysis pipeline for
speaker-resolved, semantically annotated BPK transcripts: who said what, in
which role, about which topic, with which framing, stance and narrative — and
with provenance for every number shown in the dashboard.

## Status (2026-12-04)

This repository is a **pilot**, not a finished product. The current state is:

| Layer | State | Notes |
|---|---|---|
| Acquisition (`bpk_playlist_pipeline.py`) | Functional | macOS/MLX-specific: yt-dlp → ffmpeg → Whisper large-v3-turbo → pyannote 3.1 |
| Raw corpus | 11 BPKs | 2016, 2017 and nine 2025 sessions; 512 minutes, 76,814 words |
| Aggregation (`aggregation/`) | Functional | Produces `corpus_stats`, `speaker_analysis`, `content_stats` |
| Speaker identity | **Not solved** | pyannote labels are per-file ordinals (`SPEAKER_00`…`SPEAKER_11`), not persons |
| Transcript quality | **Noisy** | Whisper name errors and ZDF subtitle hallucinations remain |
| Frontend (`app/`) | **Mostly mock data** | Only `StatisticalBasics.vue` reads real aggregated data; most panels are hard-coded |
| Ontology / knowledge graph | Not started | Design phase |

> **Important:** do not treat the dashboard numbers as research results yet.
> Several panels display invented values (for example *1,368 BPKs* and
> *15,775,296 words*, while the corpus actually contains 11 BPKs and 76,814
> words). See [`docs/STATE_OF_PROJECT.md`](docs/STATE_OF_PROJECT.md).

## Corpus snapshot

- **11** transcripts, **11** RTTM diarizations
- **567.8 min** (9.46 h) of effective speech, **76,814** words, **8,452** Whisper segments
  (512.4 min are metadata-reported; one file has no duration and is estimated from its segments)
- **6,068** diarization turns
- Dates: **2016-09-19**, **2017-12-20**, then **2025-11-21 → 2025-12-15**
- Every file contains exactly **12** speaker labels — the diarization cap, not
  twelve distinct people

## Repository layout

```
bpk-dashboard/
├── bpk_playlist_pipeline.py   # acquisition: YouTube → JSON + RTTM
├── aggregation/               # Python aggregation pipeline (SOLID)
│   ├── loaders/               # JSON + RTTM loaders
│   ├── extractors/            # basic, speaker, content (spaCy NER)
│   ├── models/                # raw and aggregated dataclasses
│   ├── pipeline.py            # orchestrator
│   └── run.py                 # CLI entry point
├── app/                       # Nuxt 4 / Vue 3 dashboard
├── public/data/               # raw transcripts, RTTM, precomputed aggregates
├── schema/                    # JSON Schema contracts
├── tools/                     # reproducible audits and maintenance scripts
├── data/                      # generated audit outputs (manifest, quality report)
└── docs/                      # project state, plan, decisions
```

## Quick start

### Aggregation (works now)

```bash
python -m aggregation.run --summary-only
python -m aggregation.run -v
```

Dependencies are in `aggregation/requirements.txt`. The NER extractor needs
the German spaCy model:

```bash
python -m spacy download de_core_news_lg
```

### Corpus audit (works now)

```bash
python tools/audit_corpus.py
```

Writes `data/manifest.json` and `data/quality_report.json`.

### Gold sample (works now)

```bash
python tools/build_gold_sample.py
```

Writes `data/gold_sample.csv` (100 stratified candidate turns with YouTube
deep links) and `data/gold_sample_summary.json`. Annotation rules are in
[`docs/ANNOTATION_GUIDE.md`](docs/ANNOTATION_GUIDE.md).

### Frontend (not installed yet)

Node 24 is available; `bun` is not installed, although the repo contains
`bun.lock`. Either install Bun or use npm:

```bash
npm install
npm run dev
```

The dashboard is a prototype. Replacing mock panels with the real aggregated
data contract is part of Phase 4.

## Data contracts

- [`schema/bpk-transcript.schema.json`](schema/bpk-transcript.schema.json)
- [`schema/bpk-manifest.schema.json`](schema/bpk-manifest.schema.json)

The generated `data/manifest.json` is the authoritative inventory of the
corpus. Any pipeline stage that adds or changes data must update the manifest
and the quality report.

## Roadmap

See [`docs/PLAN.md`](docs/PLAN.md). The short version:

1. **Phase 0** — freeze contracts, audit the corpus, establish a gold sample.
2. **Phase 1** — fix transcripts and cross-video speaker identity.
3. **Phase 2** — semantic enrichment: NER, topics, keyness, connotation,
   frames, Q&A structure, narratives.
4. **Phase 3** — ontology and knowledge graph.
5. **Phase 4** — replace mock dashboard panels with real, provenance-aware data.
6. **Phase 5** — scale from 11 videos to the full playlist.

## Ground rules

- No invented numbers in production views.
- Every derived value carries provenance (source file, model, version, date).
- Speaker identity is a first-class entity, not a per-file label.
- Manual review is allowed and expected; it must be recorded, not hidden.
- Prefer measurable baselines over impressive-looking dashboards.