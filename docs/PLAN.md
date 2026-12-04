# BPK Research Plan

- **Version:** 0.1 (draft)
- **Date:** 2026-12-04
- **Scope of this plan:** 11-video pilot first, then scale
- **Working assumptions:** one focused developer plus AI assistance; manual
  review is allowed; Windows workstation is the current machine; a Mac/GPU
  machine may still exist for MLX transcription

---

## 1. Research goal

Build a reproducible, speaker-resolved corpus of German federal press
conferences and a semantic analysis layer that can answer questions such as:

- Who speaks, in which role, for how long, and about what?
- Which topics, entities and frames are associated with which speakers?
- How do questions, answers, follow-ups and evasions unfold over a session?
- How do topics, frames and narratives change across years and formats?
- Which claims are supported, hedged, attributed or left unanswered?

The output should be usable both as a dashboard and as a research dataset with
documented provenance and measurable quality.

## 2. Non-goals (for now)

- A production-grade public web service.
- Full-corpus processing before the pilot is validated.
- A formal OWL ontology before the data model is stable.
- Fully automatic speaker naming with no human review.
- Sentiment analysis presented as ground truth rather than a measured signal.

## 3. Working assumptions

These are defaults until explicitly changed:

1. **Pilot first:** validate on the 11 available videos, then scale.
2. **Speaker review:** manual confirmation of ambiguous clusters is acceptable.
3. **Ontology:** start with JSON-LD + SKOS + PROV-O; formalize later.
4. **Compute:** port ASR/diarization to Windows (CUDA if available, CPU
   otherwise) or keep transcription on the Mac and move artifacts.
5. **Language:** German is the analysis language; English only for code and
   documentation.

---

## 4. Target architecture

```
YouTube / archive
      │
      ▼
[1] Acquisition            yt-dlp → audio → ASR → diarization
      │                    raw JSON + RTTM + provenance
      ▼
[2] Normalization          hallucination removal, spelling, proper names,
      │                    word-level alignment, segment repair
      ▼
[3] Speaker resolution     voice embeddings → within-session clustering
      │                    → cross-session linkage → speaker registry
      ▼
[4] Enrichment             NER + entity linking, topics, keyness,
      │                    connotation, frames, Q&A, discourse, narratives
      ▼
[5] Ontology / graph       JSON-LD documents + relational store
      │                    (SQLite/Postgres, optional Neo4j)
      ▼
[6] Serving                aggregated JSON → Nuxt dashboard + export API
```

Every stage writes an immutable artifact plus a manifest entry. No stage reads
from a later stage.

---

## 5. Phase plan

### Phase 0 — Foundation (2–3 days)

**Deliverables**
- [x] Git authentication and commit identity
- [x] Repository audit (`docs/STATE_OF_PROJECT.md`)
- [x] JSON Schema contracts for transcript and manifest
- [x] Reproducible corpus audit (`tools/audit_corpus.py`)
- [x] Generated `data/manifest.json` and `data/quality_report.json`
- [ ] Decide compute target and ASR stack
- [x] Select two gold-sample videos (one legacy, one modern)
- [x] Generate stratified candidate turns (`tools/build_gold_sample.py`)
- [ ] Manually annotate 50 turns per gold video: speaker, name, role, topic

**Acceptance criteria**
- `python tools/audit_corpus.py` runs deterministically from a clean checkout.
- Every raw file appears in the manifest with a SHA-256 checksum.
- Every quality defect has a code and severity.
- The gold sample has an explicit annotation guide.

### Phase 1 — Text and speaker identity (1–2 weeks)

**1A. Text normalization**
- Phrase-level hallucination detection (ZDF credit, repeated tails).
- German number/date normalization.
- BPK name gazetteer: ministers, spokespeople, recurring journalists.
- Alias resolution and ASR correction with confidence scores.
- Human-review diff for low-confidence corrections.

**1B. Word-level alignment**
- Replace segment-level attribution with word-level timestamps
  (WhisperX or faster-whisper + forced alignment).
- Assign words to diarization turns by overlap, preserving gaps and overlaps.
- Reconstruct readable turns without crossing speaker boundaries.

**1C. Speaker identity**
- Extract voice embeddings per turn (pyannote or WeSpeaker/ECAPA).
- Within-session clustering with a soft speaker-count prior (5–9 for modern
  BPKs, higher for legacy sessions), not a hard cap of 12.
- Cross-session linkage using centroid similarity + conservative threshold.
- Speaker registry: `person_id`, canonical name, aliases, role, organization,
  confidence, evidence, review status.
- Manual review table (CSV or local UI) for ambiguous clusters.
- Bootstrap labels from vocatives and introductions (“Herr Giese”, “Frau
  Pugliese”) and from session metadata.

**Acceptance criteria**
- No `SPEAKER_NN` appears in a user-facing analysis without a registry entry.
- Gold-sample speaker assignment ≥ 90% turn accuracy after review.
- Name correction precision ≥ 95% on the curated gazetteer sample.
- Cross-session linkage precision ≥ 95% on the gold pairs (recall may be lower).

### Phase 2 — Semantic enrichment (2–3 weeks)

**Named entities**
- spaCy baseline, then alias resolution and entity linking to Wikidata.
- Separate mention types: person, organization, location, event, law,
  institution, media.
- Evaluate precision/recall/F1 on the gold sample.

**Topics**
- BERTopic with German embeddings; keyword/keyness baseline for comparison.
- Dynamic topics over time; topic–speaker association with uncertainty.
- Human-readable labels and a documented merge/split log.

**Lexical analysis**
- Frequency, keyness (log-likelihood vs. reference corpus), dispersion,
  collocations, hapax legomena.
- Speaker-specific vocabulary and style markers.
- Report effect sizes and confidence, not only top-10 lists.

**Connotation and stance**
- Lexicon baseline (SentiWS/GermEval) and contextual classifier.
- Separate explicit evaluation, attribution and hedging.
- Report lexicon and model scores separately; never merge them into one
  unlabeled “sentiment” number.

**Frames and narratives**
- Documented codebook (security, migration, economy, Europe, Ukraine, climate,
  social policy, etc.).
- Weak supervision from frame lexicons, then a classifier.
- Narrative roles: victim, actor, threat, solution; causal claims; promises;
  attributions.

**Q&A and discourse**
- Turn classification: announcement, question, follow-up, answer, evasion,
  procedural.
- Measures: answer latency, answer length, follow-up depth, topic shift,
  non-answer markers.
- Agreement study on a manually labeled subset.

**Acceptance criteria**
- Each enrichment output has a schema, a model/version record and an
  evaluation number on the gold sample.
- No “top person” list without alias merging and journalist filtering.
- Every dashboard metric can be traced to an artifact.

### Phase 3 — Ontology and knowledge graph (2 weeks)

Start with a layered JSON-LD model, not OWL.

**Layers**
1. **Provenance (PROV-O):** source video, retrieval, ASR model, diarization
   model, alignment model, confidence, review status.
2. **Session:** BPK date, format (legacy/modern), agenda, duration, location.
3. **Actor:** Person, Role, Organization, Party, `same_as` identity links.
4. **Utterance:** turn, speaker, addressee, timestamps, text, question/answer
   type.
5. **Content:** entity mentions, topics (SKOS), frames, stance, claims,
   narratives.
6. **Relations:** `asks`, `answers`, `mentions`, `affiliated_with`,
   `criticizes`, `promises`, `contradicts`, `precedes`.

**Storage**
- SQLite/Postgres for normalized tables and queries.
- JSON-LD export for interoperability.
- Optional Neo4j only if graph queries justify it.

**Acceptance criteria**
- SHACL or JSON Schema validation for every exported document.
- Stable identifiers for persons, sessions, turns and mentions.
- Ontology documentation with examples and a versioning policy.

### Phase 4 — Dashboard and validation (2 weeks)

- Replace every mock panel with real data, one at a time.
- Add a visible “demo data” banner until a panel is real.
- Add provenance badges: source, model, date, confidence.
- Views: corpus overview, timeline, speaker registry/review, topic explorer,
  entity graph, Q&A transparency, frames/narratives, exports.
- Add a methods/limitations page with evaluation results.
- Add a data-quality page fed by `quality_report.json`.

**Acceptance criteria**
- Zero hard-coded corpus numbers in production components.
- Every chart has a documented data source and a fallback state.
- A fresh checkout can reproduce the dashboard data from raw artifacts.

### Phase 5 — Scale (after pilot acceptance)

- Run the full playlist in batches with the same manifest/quality gates.
- Monitor cost, runtime and failure rates per stage.
- Freeze a corpus version; publish a data card.
- Re-run evaluation on a stratified sample of new videos.

---

## 6. Core data model (minimum viable)

| Entity | Key fields |
|---|---|
| `Session` | `session_id`, `date`, `format`, `duration`, `source_url` |
| `Video` | `video_id`, `session_id`, `path`, `sha256` |
| `Turn` | `turn_id`, `session_id`, `speaker_id`, `start`, `end`, `text` |
| `Person` | `person_id`, `canonical_name`, `aliases`, `role_ids` |
| `Role` | `role_id`, `label`, `organization_id`, `valid_from`, `valid_to` |
| `Organization` | `org_id`, `name`, `type`, `parent_id` |
| `EntityMention` | `mention_id`, `turn_id`, `entity_id`, `surface`, `type`, `confidence` |
| `Topic` | `topic_id`, `label`, `parent_id`, `vocabulary` |
| `Frame` | `frame_id`, `label`, `codebook_version` |
| `Claim` | `claim_id`, `turn_id`, `text`, `stance`, `attribution`, `confidence` |
| `Annotation` | `target_id`, `label`, `annotator`, `confidence`, `provenance` |

---

## 7. Evaluation

- **Gold sample:** 2 videos (2016 and 2025), 50 turns each, fully reviewed.
- **Speaker:** turn-level accuracy, cross-session linkage precision/recall.
- **ASR/name correction:** word error rate on names, precision of corrections.
- **NER:** entity-level precision/recall/F1 by type.
- **Topics:** coherence (c_v), human judgment of labels, stability across seeds.
- **Frames/connotation:** Cohen's κ or Krippendorff's α against manual labels.
- **Q&A:** classification accuracy and macro-F1.
- **Dashboard:** every displayed metric must match its artifact; add automated
  contract tests.

---

## 8. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Speaker identity remains unsolved | Invest in embeddings + registry + review before semantic layers |
| Whisper noise propagates into NER | Gazetted correction + word-level alignment + confidence gates |
| Over-fitting the 11-video sample | Gold sample split by format; evaluate on held-out videos |
| Ontology over-engineering | JSON-LD first, OWL only after schema stabilizes |
| Dashboard fiction persists | Remove mock data early; add provenance badges |
| Compute bottleneck | Measure runtime per stage; batch and cache aggressively |
| Manual review does not scale | Automate high-confidence cases; review only ambiguous clusters |

---

## 9. Open decisions

1. **Scope:** is the 11-video set the pilot, or is the full Jung & Naiv BPK
   playlist the target? How many videos are expected?
2. **Compute:** where will ASR/diarization run? Is there an NVIDIA GPU, or
   should we port to CPU and accept slower runs?
3. **Speaker review:** CSV workflow or a small local review UI?
4. **Ontology:** lightweight JSON-LD/SKOS or formal OWL for publication?

Until these are answered, Phase 0 and the text/speaker groundwork can proceed.