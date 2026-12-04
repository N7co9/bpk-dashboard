# State of the Project — Audit

- **Repository:** `N7co9/bpk-dashboard`
- **Commit audited:** `1e61764` (2026-01-09)
- **Audit date:** 2026-12-04
- **Corpus:** 11 BPK transcripts + 11 RTTM diarizations

This document records what actually works, what is still fiction, and which
defects block semantic analysis. It is deliberately blunt.

---

## 1. What works

### Acquisition pipeline

`bpk_playlist_pipeline.py` is a solid, resumable pipeline:

- yt-dlp streaming playlist manifest, retries, SQLite state
- ffmpeg conversion to 16 kHz mono WAV
- MLX Whisper `whisper-large-v3-turbo`
- hallucination filter and outro detection
- pyannote `speaker-diarization-3.1` → RTTM
- atomic JSON/RTTM writes, graceful shutdown, per-video error records

It is, however, written for **macOS / Apple Silicon (MLX)**. It will not run
as-is on this Windows workstation without porting the ASR and device layers.

### Aggregation pipeline

`aggregation/` is cleanly structured (loaders → extractors → manifest) and runs
on the 11-video corpus. It produces:

- `public/data/aggregated/corpus_stats.json`
- `public/data/aggregated/speaker_analysis.json`
- `public/data/aggregated/content_stats.json`
- `public/data/aggregated/_manifest.json`

The code quality is good. The analytical assumptions are not — see below.

### One live dashboard component

`app/components/Statistics/StatisticalBasics.vue` is wired to
`useAggregatedData()` and displays real values from `content_stats.json`.

Everything else is prototype or mock.

---

## 2. Frontend reality check

| Component | Data source | Reality |
|---|---|---|
| `CoreMetrics.vue` | hard-coded `mockData` | **Fake**: 1,368 BPKs, 15.7M words, invented distributions |
| `SpeakerMetrics.vue` | hard-coded `mockSpeakers` | **Fake**: invented speaker names, word counts, `Math.random()` frame scores |
| `QATransparency.vue` | hard-coded `mockData` | **Fake**: 18,734 questions, invented follow-up chains |
| `ContentLanguage.vue` | hard-coded `mockData` | **Fake**: invented POS distributions, entities, topics |
| `ViralMoments.vue` | hard-coded `mockData` | **Fake**: invented hotspots and timestamps |
| `StatisticalBasics.vue` | `useAggregatedData()` | **Real**, but inherits noisy NER and invalid speaker data |
| `SpeakerAnalysis.vue` | none | Placeholder (“Coming Soon”) |
| `ContentAnalysis.vue` | `useBPKData()` | **Broken/unused**: fetches `advanced_analysis.json`, which does not exist |
| `FrequencyDistribution.vue` | `useBPKData()` | **Broken/unused**: fetches `top_persons.json`, `top_entities.json`, etc., none exist |

`useBPKData.ts` is a legacy contract for a pipeline version that is not in this
repository. `ContentAnalysis.vue` and `FrequencyDistribution.vue` are not even
imported by `app/pages/index.vue`.

**Consequence:** the visible dashboard currently communicates a fictional
corpus. This must be fixed before any result is shown to an audience.

---

## 3. Corpus audit

| Metric | Value |
|---|---:|
| Videos | 11 |
| Total speech | 567.8 min (9.46 h effective; 512.4 min metadata-reported) |
| Words | 76,814 |
| Whisper segments | 8,452 |
| RTTM turns | 6,068 |
| Speaker labels per file | 12 in **all** files |
| Unique speaker labels | 12 (`SPEAKER_00`…`SPEAKER_11`) |
| Date span | 2016-09-19 → 2025-12-15 |
| Legacy sessions (<2020) | 2 |
| Modern sessions (2025) | 9 |

### Format difference is real and measurable

| Session | Top-speaker share |
|---|---:|
| 2016-09-19 | **20.6%** |
| 2017-12-20 | 67.7% |
| 2025 sessions | 25.6%–80.3% |

The 2016 session is a multi-journalist format with many short turns; modern
“Regierungspressekonferenz” sessions are dominated by the government
spokesperson. Any model that assumes a stable turn structure will fail on the
legacy format.

---

## 4. Defects that block semantic analysis

### D1 — Speaker labels are not identities (critical)

Every RTTM uses `SPEAKER_00`…`SPEAKER_11`, assigned by order of appearance
within that file. `SPEAKER_02` is a different person in every video.

`speaker_analysis.json` sums these labels globally and reports
“global speaker rankings”. Those rankings are **invalid**. This is the single
most important defect in the repository.

### D2 — Diarization is pinned at the maximum speaker count

`bpk_playlist_pipeline.py` runs with `--max-speakers 12`. All 11 files contain
exactly 12 labels, which indicates the cap is being hit and speakers are being
over-split. Real BPKs have roughly 5–8 active voices plus the moderator.

### D3 — Whisper mangles the names the analysis depends on

Examples from a single transcript:

| Correct | Whisper output |
|---|---|
| Giese | Kiese / Kiese / Giesig |
| Pugliese | Poliese |
| Delfs | Delves / Dervs |
| Klaßmann | Klassmann / Glasmann |
| Layadi | Lehadi |
| Merz | März / Merz |

NER on this text yields “persons” such as **“Before’n”** and
**“Modernisierungsagenda”**, and duplicates such as “Merz” vs “Herr Merz”.

### D4 — ZDF subtitle hallucination

Several transcripts end with repeated lines:

```
Untertitelung des ZDF, 2020
```

The current `filter_hallucinations()` catches repeated single words but not
repeated phrases.

### D5 — Metadata is incomplete

- 7 of 11 videos have no `publish_date` in metadata; the date exists only in
  the title.
- `bgpjF2wwM7M` has an empty title and `video_length_seconds = 0`, although it
  contains 7,410 words and 709 segments.
- `speaker_analysis.json` and `content_stats.json` disagree on the date range
  (`2025-12-12` vs `2025-12-15`) because one uses metadata and the other title
  dates.

### D6 — NER is not yet scientific

The current `content_stats.json` “top persons” include journalists, procedural
titles and false positives. The hard-coded filter lists are brittle and
incomplete. There is no entity linking, alias resolution, or evaluation set.

### D7 — Segment-level speaker attribution is approximate

Whisper segments span multiple speakers; RTTM turns cut mid-sentence. Assigning
whole segments to the dominant turn produces plausible but wrong quotations.
Word-level timestamps and word-to-speaker assignment are required.

---

## 5. What is salvageable

- The raw JSON/RTTM data is a useful pilot corpus.
- The aggregation architecture can be extended rather than rewritten.
- The Nuxt shell, layout and chart components are reusable once fed real data.
- The acquisition pipeline’s state/retry design is worth porting to Windows.

## 6. Immediate risks

1. Building semantic layers on top of invalid speaker IDs would produce
   confident nonsense.
2. Publishing the current dashboard would misrepresent the corpus by two orders
   of magnitude.
3. Adding more mock panels increases the cost of the eventual cleanup.

The next phase therefore starts with contracts, audits and a manually verified
gold sample — not with more analysis.