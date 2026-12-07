"""Command line entry points: generate, validate, validate-samples, trace, schema."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .chapters import ChapterSet, load_chapters
from .config import ProjectConfig, load_config
from .desensitize import desensitize
from .generator import GenerationRequest, ShowNotesRejected, generate
from .postcheck import run_postcheck
from .providers import ChatCompletionProvider, MockShowNotesProvider
from .queue import ReviewQueue
from .schema import document_schema

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SAMPLES = REPO_ROOT / "samples"


def _now(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _episode_paths(samples_dir: Path, key: str) -> dict[str, Path]:
    return {
        "config": samples_dir / "project_configs" / f"{key}.json",
        "transcript": samples_dir / "transcripts" / f"{key}.txt",
        "chapters": samples_dir / "chapters" / f"{key}.chapters.json",
        "output": samples_dir / "outputs" / f"{key}.show_notes.json",
    }


def _check_files(config: ProjectConfig, transcript: str, chapters: ChapterSet, document: dict):
    sanitized = desensitize(transcript, config.redact_terms)
    return run_postcheck(document, config, chapters.chapters, sanitized.text)


def cmd_generate(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    transcript = Path(args.transcript).read_text(encoding="utf-8")
    chapters = load_chapters(args.chapters)
    request = GenerationRequest(
        episode_id=args.episode_id or config.project_id,
        config=config,
        transcript=transcript,
        chapters=chapters.chapters,
        chapter_status=chapters.status,
    )
    provider = MockShowNotesProvider() if args.provider == "mock" else ChatCompletionProvider()
    queue = ReviewQueue(args.queue) if args.queue else None
    try:
        result = generate(request, provider, now=_now(args.now), queue=queue)
    except ShowNotesRejected as rejected:
        payload = {
            "ok": False,
            "attempts": [
                {
                    "attempt": attempt.attempt,
                    "ok": attempt.ok,
                    "violations": list(attempt.violations),
                }
                for attempt in rejected.attempts
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2
    if args.out:
        _write_json(Path(args.out), result.document)
    checked = run_postcheck(
        result.document,
        config,
        chapters.chapters,
        result.sanitized_text,
    )
    payload = {
        "ok": True,
        "out": str(args.out) if args.out else None,
        "attempts": len(result.attempts),
        "draft_id": result.queue_entry.get("draft_id") if result.queue_entry else None,
        "stats": checked.stats,
        "desensitize_counts": result.desensitize_counts,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    transcript = Path(args.transcript).read_text(encoding="utf-8")
    chapters = load_chapters(args.chapters)
    document = json.loads(Path(args.output).read_text(encoding="utf-8"))
    checked = _check_files(config, transcript, chapters, document)
    print(json.dumps(checked.to_dict(), ensure_ascii=False, indent=2))
    return 0 if checked.ok else 1


def cmd_validate_samples(args: argparse.Namespace) -> int:
    samples_dir = Path(args.samples_dir)
    output_files = sorted((samples_dir / "outputs").glob("*.show_notes.json"))
    if not output_files:
        print("no sample outputs found", file=sys.stderr)
        return 1
    failures = 0
    print("episode | postcheck | title_max | intro_chars | bio_chars | highlight_max | timeline")
    for path in output_files:
        key = path.name.split(".")[0]
        paths = _episode_paths(samples_dir, key)
        config = load_config(paths["config"])
        transcript = paths["transcript"].read_text(encoding="utf-8")
        chapters = load_chapters(paths["chapters"])
        document = json.loads(path.read_text(encoding="utf-8"))
        checked = _check_files(config, transcript, chapters, document)
        if not checked.ok:
            failures += 1
        stats = checked.stats
        verdict = "PASS" if checked.ok else "FAIL"
        print(
            f"{key} | {verdict} | {stats['title_max_chars']} | "
            f"{stats['intro_chars']} | {stats['guest_bio_chars']} | {stats['highlight_max_chars']} | "
            f"{stats['timeline_entries']}"
        )
        if not checked.ok:
            for violation in checked.violations:
                print(f"    {violation.message()}")
    print(f"summary: {len(output_files) - failures}/{len(output_files)} passed")
    return 0 if failures == 0 else 1


def cmd_trace(args: argparse.Namespace) -> int:
    samples_dir = Path(args.samples_dir)
    rows: list[dict[str, str]] = []
    for path in sorted((samples_dir / "outputs").glob("*.show_notes.json")):
        key = path.name.split(".")[0]
        config = load_config(_episode_paths(samples_dir, key)["config"])
        document = json.loads(path.read_text(encoding="utf-8"))
        known = config.fact_map()
        for clause in document["guest_bio"].split("，"):
            clause = clause.strip()
            if clause == config.guest_display_name:
                rows.append(
                    {
                        "episode": key,
                        "guest_bio": document["guest_bio"],
                        "clause": clause,
                        "fact_id": "name",
                        "label": "嘉宾显示名",
                        "config_text": config.guest_display_name,
                    }
                )
                continue
            fact = known.get(clause)
            rows.append(
                {
                    "episode": key,
                    "guest_bio": document["guest_bio"],
                    "clause": clause,
                    "fact_id": fact.fact_id if fact else "UNMATCHED",
                    "label": fact.label if fact else "UNMATCHED",
                    "config_text": fact.text if fact else "UNMATCHED",
                }
            )
    header = ["episode", "guest_bio", "clause", "fact_id", "label", "config_text"]
    if args.out_csv:
        csv_path = Path(args.out_csv)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=header)
            writer.writeheader()
            writer.writerows(rows)
    if args.out_md:
        lines = ["# guest_bio fact trace", "", "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
        for row in rows:
            lines.append("| " + " | ".join(row[column] for column in header) + " |")
        Path(args.out_md).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_md).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"trace rows: {len(rows)}")
    return 0


def cmd_schema(args: argparse.Namespace) -> int:
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document_schema(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"schema written: {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="show_notes", description="ip.show_notes.v1 pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    generate_parser = sub.add_parser("generate", help="generate one show-notes draft")
    generate_parser.add_argument("--config", required=True)
    generate_parser.add_argument("--transcript", required=True)
    generate_parser.add_argument("--chapters", required=True)
    generate_parser.add_argument("--episode-id", default=None)
    generate_parser.add_argument("--out", default=None)
    generate_parser.add_argument("--queue", default=None)
    generate_parser.add_argument("--provider", choices=("mock", "http"), default="mock")
    generate_parser.add_argument("--now", default=None)
    generate_parser.set_defaults(func=cmd_generate)

    validate_parser = sub.add_parser("validate", help="validate one output file")
    validate_parser.add_argument("--output", required=True)
    validate_parser.add_argument("--config", required=True)
    validate_parser.add_argument("--transcript", required=True)
    validate_parser.add_argument("--chapters", required=True)
    validate_parser.set_defaults(func=cmd_validate)

    samples_parser = sub.add_parser("validate-samples", help="validate every committed sample")
    samples_parser.add_argument("--samples-dir", default=str(DEFAULT_SAMPLES))
    samples_parser.set_defaults(func=cmd_validate_samples)

    trace_parser = sub.add_parser("trace", help="emit the guest_bio fact trace table")
    trace_parser.add_argument("--samples-dir", default=str(DEFAULT_SAMPLES))
    trace_parser.add_argument("--out-md", default=None)
    trace_parser.add_argument("--out-csv", default=None)
    trace_parser.set_defaults(func=cmd_trace)

    schema_parser = sub.add_parser("schema", help="write the JSON Schema file")
    schema_parser.add_argument("--out", required=True)
    schema_parser.set_defaults(func=cmd_schema)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
