#!/usr/bin/env python3
"""Build a stratified gold-sample annotation sheet from raw BPK artifacts.

The output is a CSV with candidate diarization turns, approximate text,
YouTube deep links and empty annotation columns. It is a starting point for
manual review, not a gold standard by itself.

Run from the repository root:

    python tools/build_gold_sample.py
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VIDEOS = ["DRVaAbkEIlc", "3MRO1U7aVEw"]
TURNS_PER_VIDEO = 50
TIME_BINS = 10
MONTHS = {
    "januar": "01", "februar": "02", "märz": "03", "maerz": "03",
    "april": "04", "mai": "05", "juni": "06", "juli": "07",
    "august": "08", "september": "09", "oktober": "10",
    "november": "11", "dezember": "12",
}
DATE_RE = re.compile(r"(\d{1,2})\.\s*([A-Za-zÄÖÜäöüß]+)\s*(\d{4})")


def parse_rttm(path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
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
            entries.append({
                "start": start,
                "end": start + duration,
                "duration": duration,
                "speaker": parts[7],
            })
    return entries


def merge_turns(entries: list[dict[str, Any]], gap: float = 0.5) -> list[dict[str, Any]]:
    if not entries:
        return []
    ordered = sorted(entries, key=lambda item: item["start"])
    merged: list[dict[str, Any]] = []
    current = {
        "speaker": ordered[0]["speaker"],
        "start": ordered[0]["start"],
        "end": ordered[0]["end"],
        "segments": 1,
    }
    for entry in ordered[1:]:
        if entry["speaker"] == current["speaker"] and entry["start"] - current["end"] <= gap:
            current["end"] = max(current["end"], entry["end"])
            current["segments"] += 1
        else:
            current["duration"] = current["end"] - current["start"]
            merged.append(current)
            current = {
                "speaker": entry["speaker"],
                "start": entry["start"],
                "end": entry["end"],
                "segments": 1,
            }
    current["duration"] = current["end"] - current["start"]
    merged.append(current)
    return merged


def assign_text(turns: list[dict[str, Any]], segments: list[dict[str, Any]]) -> None:
    for turn in turns:
        turn["parts"] = []
    for segment in segments:
        try:
            seg_start = float(segment.get("start") or 0.0)
            seg_end = float(segment.get("end") or 0.0)
            text = str(segment.get("text") or "").strip()
        except (TypeError, ValueError):
            continue
        if not text:
            continue
        midpoint = (seg_start + seg_end) / 2.0
        owner = None
        for turn in turns:
            if turn["start"] <= midpoint <= turn["end"]:
                owner = turn
                break
        if owner is None:
            nearest = min(
                turns,
                key=lambda turn: min(abs(midpoint - turn["start"]), abs(midpoint - turn["end"])),
                default=None,
            )
            if nearest is not None:
                distance = min(abs(midpoint - nearest["start"]), abs(midpoint - nearest["end"]))
                if distance <= 2.0:
                    owner = nearest
        if owner is not None:
            owner["parts"].append(text)
    for turn in turns:
        turn["text"] = " ".join(turn["parts"]).strip()
        turn["word_count"] = len(turn["text"].split())


def date_from_title(title: str) -> str | None:
    match = DATE_RE.search(title or "")
    if not match:
        return None
    day, month_name, year = match.groups()
    month = MONTHS.get(month_name.lower())
    if not month:
        return None
    return f"{year}-{month}-{int(day):02d}"


def stratified_sample(turns: list[dict[str, Any]], count: int, bins: int) -> list[dict[str, Any]]:
    candidates = [
        turn for turn in turns
        if turn["word_count"] >= 8 and turn["duration"] >= 2.0
    ]
    if len(candidates) <= count:
        return candidates
    start = min(turn["start"] for turn in candidates)
    end = max(turn["end"] for turn in candidates)
    width = (end - start) / bins if end > start else 0.0
    per_bin = max(1, count // bins)
    chosen: list[dict[str, Any]] = []
    used: set[int] = set()

    for index in range(bins):
        low = start + index * width
        high = low + width
        bucket = [
            turn for turn in candidates
            if low <= turn["start"] < high and id(turn) not in used
        ]
        if not bucket:
            continue
        if len(bucket) <= per_bin:
            picks = bucket
        else:
            step = (len(bucket) - 1) / (per_bin - 1) if per_bin > 1 else 0
            positions = [round(i * step) for i in range(per_bin)] if step else [0]
            picks = [bucket[position] for position in positions]
        for turn in picks:
            if id(turn) in used:
                continue
            chosen.append(turn)
            used.add(id(turn))

    if len(chosen) < count:
        for turn in candidates:
            if id(turn) in used:
                continue
            chosen.append(turn)
            used.add(id(turn))
            if len(chosen) >= count:
                break
    chosen.sort(key=lambda turn: turn["start"])
    return chosen[:count]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a gold-sample annotation CSV.")
    parser.add_argument("--videos", nargs="*", default=DEFAULT_VIDEOS)
    parser.add_argument("--turns-per-video", type=int, default=TURNS_PER_VIDEO)
    parser.add_argument("--output", default="data/gold_sample.csv")
    parser.add_argument("--summary", default="data/gold_sample_summary.json")
    args = parser.parse_args()

    rows: list[dict[str, Any]] = []
    summary: dict[str, Any] = {"generated_at": datetime.now(timezone.utc).isoformat(), "videos": []}

    for video_id in args.videos:
        json_path = REPO_ROOT / "public" / "data" / "json" / f"{video_id}.json"
        rttm_path = REPO_ROOT / "public" / "data" / "rttm" / f"{video_id}.rttm"
        if not json_path.exists() or not rttm_path.exists():
            raise SystemExit(f"Missing artifacts for {video_id}")
        data = json.loads(json_path.read_text(encoding="utf-8"))
        meta = data.get("metadata") or {}
        title = str(meta.get("original_title") or "")
        date = str(meta.get("publish_date") or "")[:10] or date_from_title(title)
        segments = data.get("segments") or []
        turns = merge_turns(parse_rttm(rttm_path))
        assign_text(turns, segments)
        chosen = stratified_sample(turns, args.turns_per_video, TIME_BINS)

        for index, turn in enumerate(chosen, start=1):
            start = max(0, int(round(turn["start"])))
            rows.append({
                "turn_id": f"{video_id}-{index:03d}",
                "video_id": video_id,
                "date": date or "",
                "start": f"{turn['start']:.3f}",
                "end": f"{turn['end']:.3f}",
                "duration_s": f"{turn['duration']:.2f}",
                "speaker_label": turn["speaker"],
                "text": turn["text"],
                "true_speaker_name": "",
                "role": "",
                "party_org": "",
                "topic": "",
                "notes": "",
                "confidence": "",
                "audio_url": f"https://youtu.be/{video_id}?t={start}",
            })

        summary["videos"].append({
            "video_id": video_id,
            "title": title,
            "date": date,
            "format": "legacy" if date and date < "2020" else "modern",
            "merged_turns": len(turns),
            "eligible_turns": sum(1 for t in turns if t["word_count"] >= 8 and t["duration"] >= 2.0),
            "sampled_turns": len(chosen),
        })

    output_path = REPO_ROOT / args.output
    summary_path = REPO_ROOT / args.summary
    output_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "turn_id", "video_id", "date", "start", "end", "duration_s",
        "speaker_label", "text", "true_speaker_name", "role", "party_org",
        "topic", "notes", "confidence", "audio_url",
    ]
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    summary["total_rows"] = len(rows)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {len(rows)} candidate turns to {output_path}")
    for video in summary["videos"]:
        print(
            f"  {video['video_id']} ({video['format']}): "
            f"{video['sampled_turns']} of {video['eligible_turns']} eligible turns, "
            f"{video['merged_turns']} merged turns"
        )
    print(f"Wrote summary to {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())