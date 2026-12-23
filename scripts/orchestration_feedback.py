#!/usr/bin/env python3
"""Self-updating orchestration feedback log for agy-core.

Stores real subagent & second-opinion routing observations locally in
``~/.gemini/cache/agy-core/orchestration_notes.json``.
- When empty: ``get_learned_hint()`` returns ``None`` (0 tokens).
- When populated: returns a compact one-line summary of the most recent
  verified lessons so the main agent continuously refines its choice between
  ``gemini-helium-*`` and ``gemini-4-hydrogen-*`` (and effort levels).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_NOTES_PATH = Path.home() / ".gemini" / "cache" / "agy-core" / "orchestration_notes.json"
VALID_OUTCOMES = ("ok", "fail", "slow", "bloated")
MAX_ENTRIES = 50
LEARNED_MARKER = "[LEARNED ROUTING]"


def load_notes(notes_path: Path = DEFAULT_NOTES_PATH) -> list[dict]:
    try:
        if notes_path.exists():
            data = json.loads(notes_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def save_notes(entries: list[dict], notes_path: Path = DEFAULT_NOTES_PATH) -> None:
    try:
        notes_path.parent.mkdir(parents=True, exist_ok=True)
        trimmed = entries[-MAX_ENTRIES:]
        notes_path.write_text(json.dumps(trimmed, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def log_observation(
    task_type: str,
    model: str,
    outcome: str,
    note: str = "",
    notes_path: Path = DEFAULT_NOTES_PATH,
) -> dict:
    norm_outcome = outcome.strip().lower()
    if norm_outcome not in VALID_OUTCOMES:
        raise ValueError(f"Invalid outcome '{outcome}'. Expected one of: {', '.join(VALID_OUTCOMES)}")
    entry = {
        "ts": time.time(),
        "task": task_type.strip(),
        "model": model.strip(),
        "outcome": norm_outcome,
        "note": note.strip()[:160],
    }
    entries = load_notes(notes_path)
    entries.append(entry)
    save_notes(entries, notes_path)
    return entry


def build_summary(notes_path: Path = DEFAULT_NOTES_PATH) -> dict:
    entries = load_notes(notes_path)
    stats: dict[str, dict[str, int]] = {}
    for e in entries:
        key = f"{e.get('task', 'general')} | {e.get('model', 'unknown')}"
        bucket = stats.setdefault(key, {"ok": 0, "fail": 0, "slow": 0, "bloated": 0})
        out = e.get("outcome", "ok")
        if out in bucket:
            bucket[out] += 1
    return {
        "path": str(notes_path),
        "totalEntries": len(entries),
        "stats": stats,
        "recentLessons": [e for e in entries[-5:] if e.get("note")],
    }


def get_learned_hint(notes_path: Path = DEFAULT_NOTES_PATH, max_lessons: int = 3) -> str | None:
    entries = load_notes(notes_path)
    lessons = [e for e in entries if e.get("note")][-max_lessons:]
    if not lessons:
        return None
    parts = [f"{e['task']}/{e['model']}({e['outcome']}): {e['note']}" for e in lessons]
    return f"{LEARNED_MARKER}: " + " | ".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description="Self-updating orchestration feedback log for agy-core")
    parser.add_argument("--log", action="store_true", help="Record a real routing observation")
    parser.add_argument("--task", default="general", help="Task category (e.g. search, coding, debug, review, peer)")
    parser.add_argument("--model", default="", help="Model ID used (e.g. gemini-helium-low, gemini-4-hydrogen-high)")
    parser.add_argument("--outcome", choices=VALID_OUTCOMES, default="ok", help="Observed outcome")
    parser.add_argument("--note", default="", help="Concise lesson learned (<=160 chars)")
    parser.add_argument("--summary", action="store_true", help="Show aggregated routing stats")
    parser.add_argument("--reset", action="store_true", help="Clear local orchestration notes")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    if args.reset:
        if DEFAULT_NOTES_PATH.exists():
            DEFAULT_NOTES_PATH.unlink()
        print(json.dumps({"reset": True}) if args.json else "Orchestration notes cleared.")
        return

    if args.log:
        if not args.model.strip():
            parser.error("--model is required with --log")
        entry = log_observation(args.task, args.model, args.outcome, args.note)
        print(json.dumps(entry, indent=2, ensure_ascii=False) if args.json else f"Logged: {entry['task']} | {entry['model']} ({entry['outcome']})")
        return

    summary = build_summary()
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return

    print(f"agy-core orchestration notes ({summary['totalEntries']} entries, {summary['path']}):")
    if not summary["stats"]:
        print("  - No observations yet (0 tokens injected).")
        return
    for key, counts in summary["stats"].items():
        print(f"  - {key}: ok={counts['ok']} fail={counts['fail']} slow={counts['slow']} bloated={counts['bloated']}")
    if summary["recentLessons"]:
        print("  - Recent lessons:")
        for e in summary["recentLessons"]:
            print(f"      * {e['task']}/{e['model']} ({e['outcome']}): {e['note']}")


if __name__ == "__main__":
    main()
