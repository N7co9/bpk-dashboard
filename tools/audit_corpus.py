#!/usr/bin/env python3
"""Reproducible audit of the BPK corpus.

Reads public/data/json/*.json and public/data/rttm/*.rttm, then writes:

- data/manifest.json       authoritative inventory with checksums
- data/quality_report.json per-video defects and corpus-level warnings

No third-party dependencies. Run from the repository root:

    python tools/audit_corpus.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import os
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEAKER_CAP = 12  # matches --max-speakers in bpk_playlist_pipeline.py

MONTHS = {
    "januar": "01",
    "februar": "02",
    "märz": "03",
    "maerz": "03",
    "april": "04",
    "mai": "05",
    "juni": "06",
    "juli": "07",
    "august": "08",
    "september": "09",
    "oktober": "10",
    "november": "11",
    "dezember": "12",
}

DATE_RE = re.compile(r"(\d{1,2})\.\s*([A-Za-zÄÖÜäöüß]+)\s*(\d{4})")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SEVERITY = {
    "status_not_ok": "blocker",
    "no_segments": "blocker",
    "speaker_count_at_cap": "high",
    "zdf_hallucination": "high",
    "zero_duration_metadata": "high",
    "no_rttm": "high",
    "missing_title": "medium",
    "missing_date": "medium",
    "date_mismatch": "medium",
    "low_speech_coverage": "medium",
    "overfull_speech_coverage": "medium",
    "word_count_mismatch": "low",
    "missing_source_url": "low",
}


def generated_timestamp() -> str:
    """UTC timestamp, overridable via SOURCE_DATE_EPOCH for reproducible builds."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch:
        return datetime.fromtimestamp(int(epoch), tz=timezone.utc).isoformat()
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iso_date(value: Any) -> str | None:
    if not value:
        return None
    text = str(value)
    if len(text) >= 10 and ISO_DATE_RE.match(text[:10]):
        return text[:10]
    return None


def date_from_title(title: str) -> str | None:
    if not title:
        return None
    match = DATE_RE.search(title)
    if not match:
        return None
    day, month_name, year = match.groups()
    month = MONTHS.get(month_name.lower())
    if not month:
        return None
    return f"{year}-{month}-{int(day):02d}"


def parse_rttm(path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    if not path.exists():
        return entries
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) < 9 or parts[0] != "SPEAKER":
                continue
            try:
                start = float(parts[3])
                duration = float(parts[4])
            except ValueError:
                continue
            entries.append(
                {
                    "start": start,
                    "duration": duration,
                    "end": start + duration,
                    "speaker": parts[7],
                }
            )
    return entries


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        return json.load(handle)


def analyze_video(json_path: Path, rttm_dir: Path) -> dict[str, Any]:
    data = load_json(json_path)
    meta = data.get("metadata") or {}
    video_id = str(meta.get("video_id") or json_path.stem)
    title = str(meta.get("original_title") or "")
    status = str(meta.get("status") or "unknown")

    meta_date = iso_date(meta.get("publish_date"))
    title_date = date_from_title(title)
    publish_date = meta_date or title_date
    date_source = "metadata" if meta_date else ("title" if title_date else "unknown")

    segments = data.get("segments") or []
    text = str(data.get("transcript_text") or "")
    text_words = len(text.split())
    meta_words = int(meta.get("word_count") or 0)
    word_count = meta_words or text_words

    segment_end = 0.0
    for segment in segments:
        try:
            segment_end = max(segment_end, float(segment.get("end") or 0.0))
        except (TypeError, ValueError):
            continue

    meta_duration = float(meta.get("video_length_seconds") or 0.0)
    if meta_duration > 0:
        duration = meta_duration
        duration_source = "metadata"
    elif segment_end > 0:
        duration = segment_end
        duration_source = "segments"
    else:
        duration = 0.0
        duration_source = "unknown"

    rttm_path = rttm_dir / f"{video_id}.rttm"
    entries = parse_rttm(rttm_path)
    speaker_time: dict[str, float] = defaultdict(float)
    for entry in entries:
        speaker_time[entry["speaker"]] += entry["duration"]
    total_speech = sum(speaker_time.values())
    top_speaker = max(speaker_time, key=speaker_time.get) if speaker_time else None
    top_share = (speaker_time[top_speaker] / total_speech * 100.0) if top_speaker and total_speech else 0.0
    speech_coverage = (total_speech / duration) if duration > 0 else 0.0
    rttm_max_end = max((entry["end"] for entry in entries), default=0.0)

    issues: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        issues.append({"code": code, "severity": SEVERITY.get(code, "low"), "detail": detail})

    if status != "ok":
        add("status_not_ok", f"status={status}")
    if not segments:
        add("no_segments", "segments array is empty")
    if not title:
        add("missing_title", "original_title is empty")
    if not meta_date and not title_date:
        add("missing_date", "no publish_date in metadata and no parseable date in title")
    if meta_date and title_date and meta_date != title_date:
        add("date_mismatch", f"metadata={meta_date}, title={title_date}")
    if meta_duration == 0 and segment_end > 0:
        add("zero_duration_metadata", f"metadata=0, last segment end={segment_end:.1f}s")
    if not rttm_path.exists() or not entries:
        add("no_rttm", f"missing or empty: {rttm_path.name}")
    if len(speaker_time) >= SPEAKER_CAP:
        add("speaker_count_at_cap", f"{len(speaker_time)} labels (cap={SPEAKER_CAP}); likely over-split")
    if "Untertitelung des ZDF" in text:
        add("zdf_hallucination", f"{text.count('Untertitelung des ZDF')} ZDF subtitle-credit lines")
    if duration > 0 and total_speech > 0 and speech_coverage < 0.50:
        add("low_speech_coverage", f"speech/duration={speech_coverage:.2f}")
    if duration > 0 and speech_coverage > 1.10:
        add("overfull_speech_coverage", f"speech/duration={speech_coverage:.2f} (overlaps or bad timings)")
    if meta_words and text_words and abs(meta_words - text_words) / max(meta_words, 1) > 0.05:
        add("word_count_mismatch", f"metadata={meta_words}, text={text_words}")
    if not meta.get("source_url"):
        add("missing_source_url", "source_url is empty")
    if rttm_max_end > duration + 60 and duration > 0:
        add("overfull_speech_coverage", f"RTTM ends at {rttm_max_end:.0f}s vs duration {duration:.0f}s")

    return {
        "video_id": video_id,
        "title": title,
        "publish_date": publish_date,
        "date_source": date_source,
        "duration_seconds": round(duration, 2),
        "duration_source": duration_source,
        "word_count": word_count,
        "segment_count": len(segments),
        "speaker_count": len(speaker_time),
        "speaker_labels": sorted(speaker_time),
        "rttm_turns": len(entries),
        "total_speech_seconds": round(total_speech, 2),
        "speech_coverage": round(speech_coverage, 3),
        "top_speaker": top_speaker,
        "top_speaker_share_pct": round(top_share, 1),
        "status": status,
        "model": str(meta.get("whisper_model") or ""),
        "files": {
            "json": f"public/data/json/{json_path.name}",
            "rttm": f"public/data/rttm/{rttm_path.name}" if rttm_path.exists() else None,
            "json_sha256": sha256(json_path),
            "rttm_sha256": sha256(rttm_path) if rttm_path.exists() else None,
        },
        "issues": issues,
    }


def git_commit() -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.strip() or None
    except OSError:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit the BPK corpus and write manifest + quality report.")
    parser.add_argument("--data-dir", default="public/data", help="directory containing json/ and rttm/")
    parser.add_argument("--out-dir", default="data", help="output directory for manifest and quality report")
    args = parser.parse_args()

    data_dir = (REPO_ROOT / args.data_dir).resolve()
    out_dir = (REPO_ROOT / args.out_dir).resolve()
    json_dir = data_dir / "json"
    rttm_dir = data_dir / "rttm"

    if not json_dir.exists():
        print(f"ERROR: JSON directory not found: {json_dir}")
        return 1

    videos = [analyze_video(path, rttm_dir) for path in sorted(json_dir.glob("*.json"))]
    videos.sort(key=lambda item: (item["publish_date"] or "9999", item["video_id"]))

    dates = [item["publish_date"] for item in videos if item["publish_date"]]
    total_words = sum(item["word_count"] for item in videos)
    total_duration = sum(item["duration_seconds"] for item in videos)
    total_segments = sum(item["segment_count"] for item in videos)
    total_turns = sum(item["rttm_turns"] for item in videos)
    all_labels = sorted({label for item in videos for label in item["speaker_labels"]})

    issues_by_code = Counter(issue["code"] for item in videos for issue in item["issues"])
    issues_by_severity = Counter(issue["severity"] for item in videos for issue in item["issues"])
    videos_with_issues = sum(1 for item in videos if item["issues"])

    generated_at = generated_timestamp()
    source = {
        "repository": "https://github.com/N7co9/bpk-dashboard",
        "commit": git_commit(),
        "data_dir": args.data_dir,
    }

    manifest = {
        "schema_version": "0.1.0",
        "generated_at": generated_at,
        "source": source,
        "summary": {
            "total_videos": len(videos),
            "total_words": total_words,
            "total_duration_seconds": round(total_duration, 2),
            "total_duration_hours": round(total_duration / 3600.0, 2),
            "total_segments": total_segments,
            "total_rttm_turns": total_turns,
            "date_range": {"start": min(dates) if dates else None, "end": max(dates) if dates else None},
            "speaker_labels": all_labels,
        },
        "videos": videos,
    }

    quality = {
        "schema_version": "0.1.0",
        "generated_at": generated_at,
        "source": source,
        "summary": {
            "videos": len(videos),
            "videos_with_issues": videos_with_issues,
            "issues_by_code": dict(sorted(issues_by_code.items())),
            "issues_by_severity": dict(sorted(issues_by_severity.items())),
            "speaker_cap": SPEAKER_CAP,
            "all_videos_at_speaker_cap": bool(videos) and all(item["speaker_count"] >= SPEAKER_CAP for item in videos),
            "zdf_hallucination_videos": [item["video_id"] for item in videos if any(i["code"] == "zdf_hallucination" for i in item["issues"])],
        },
        "global_findings": [
            "Speaker labels (SPEAKER_NN) are per-file ordinals, not cross-video identities.",
            "All videos hit the diarization cap of 12 speakers; over-splitting is likely.",
            "Global speaker rankings in speaker_analysis.json are invalid until identity resolution exists.",
            "Whisper name errors and ZDF subtitle hallucinations require a dedicated normalization stage.",
            "Several metadata dates are missing; title dates are used as a fallback in this manifest.",
        ],
        "videos": [
            {"video_id": item["video_id"], "issues": item["issues"]}
            for item in videos
            if item["issues"]
        ],
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.json"
    quality_path = out_dir / "quality_report.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    quality_path.write_text(json.dumps(quality, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"BPK corpus audit: {len(videos)} videos")
    print(f"Date range: {manifest['summary']['date_range']['start']} -> {manifest['summary']['date_range']['end']}")
    print(f"Words: {total_words:,} | Duration: {total_duration / 3600.0:.2f} h | Segments: {total_segments:,} | RTTM turns: {total_turns:,}")
    print(f"Speaker labels: {len(all_labels)} | At cap: {quality['summary']['all_videos_at_speaker_cap']}")
    print(f"Videos with issues: {videos_with_issues}/{len(videos)}")
    print("Issues by code:")
    for code, count in issues_by_code.most_common():
        print(f"  {code}: {count}")
    print(f"Wrote: {manifest_path}")
    print(f"Wrote: {quality_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())