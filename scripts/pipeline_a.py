"""
pipeline_a.py
Pipeline A: Demo Call → Preliminary Agent (v1)

Usage:
    python pipeline_a.py --transcript data/transcripts/demo/acme_fire_demo.txt
    python pipeline_a.py --transcript demo.txt --account-id ACC-custom-123
    python pipeline_a.py --batch data/transcripts/demo/

Outputs (per account):
    outputs/accounts/<account_id>/v1/account_memo.json
    outputs/accounts/<account_id>/v1/agent_spec.json
"""

import argparse
import json
import logging
import sys
import os
from pathlib import Path
from datetime import datetime

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).parent))

from extractor import extract_memo
from agent_generator import generate_agent_spec
from storage import (
    generate_account_id, save_memo, save_agent_spec,
    read_transcript, save_run_log
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("pipeline_a")


def run_pipeline_a(transcript_path: str, account_id: str = None,
                    api_key: str = None, dry_run: bool = False) -> dict:
    """
    Process a single demo transcript through Pipeline A.
    Returns a result dict with account_id, paths, and status.
    """
    start_time = datetime.utcnow()
    logger.info(f"=== Pipeline A: {transcript_path} ===")

    result = {
        "pipeline": "A",
        "transcript_path": transcript_path,
        "account_id": None,
        "status": "pending",
        "outputs": {},
        "errors": [],
        "started_at": start_time.isoformat() + "Z"
    }

    try:
        # Step 1: Read transcript
        logger.info("Step 1/4: Reading transcript...")
        transcript = read_transcript(transcript_path)
        if len(transcript.strip()) < 50:
            raise ValueError(f"Transcript too short ({len(transcript)} chars). Likely empty or unreadable.")
        logger.info(f"  Transcript loaded: {len(transcript)} characters")

        # Step 2: Extract Account Memo
        logger.info("Step 2/4: Extracting account memo...")
        memo = extract_memo(transcript, api_key=api_key)
        logger.info(f"  Extraction method: {memo.get('_extraction_method', 'unknown')}")
        logger.info(f"  Company: {memo.get('company_name', 'UNKNOWN')}")
        logger.info(f"  Open questions: {len(memo.get('questions_or_unknowns', []))}")

        # Step 3: Assign account ID
        if account_id:
            memo["account_id"] = account_id
        elif memo.get("company_name"):
            account_id = generate_account_id(
                memo["company_name"],
                source_file=transcript_path
            )
            memo["account_id"] = account_id
        else:
            # Fallback: use file stem
            stem = Path(transcript_path).stem.replace(" ", "-")
            account_id = f"ACC-{stem[:20]}-UNKNOWN"
            memo["account_id"] = account_id
            memo.setdefault("questions_or_unknowns", []).append(
                "Company name could not be extracted from transcript"
            )
            logger.warning(f"  Could not extract company name. Using: {account_id}")

        result["account_id"] = account_id

        # Step 4: Generate agent spec
        logger.info("Step 4/4: Generating agent spec v1...")
        agent_spec = generate_agent_spec(memo, version="v1", source="demo")

        if dry_run:
            logger.info("[DRY RUN] Not saving outputs.")
            result["status"] = "dry_run_success"
            result["memo_preview"] = {k: v for k, v in memo.items()
                                        if k not in ("_extraction_method",)}
            return result

        # Save outputs
        memo_path = save_memo(memo, account_id, "v1")
        spec_path = save_agent_spec(agent_spec, account_id, "v1")

        result["outputs"] = {
            "account_memo": str(memo_path),
            "agent_spec": str(spec_path)
        }
        result["status"] = "success"
        result["extraction_method"] = memo.get("_extraction_method", "unknown")
        result["questions_count"] = len(memo.get("questions_or_unknowns", []))

        logger.info(f"✅ Pipeline A complete: {account_id}")
        logger.info(f"   Memo:       {memo_path}")
        logger.info(f"   Agent spec: {spec_path}")

    except FileNotFoundError as e:
        logger.error(f"File not found: {e}")
        result["status"] = "failed"
        result["errors"].append(str(e))
    except ValueError as e:
        logger.error(f"Validation error: {e}")
        result["status"] = "failed"
        result["errors"].append(str(e))
    except Exception as e:
        logger.error(f"Unexpected error: {e}", exc_info=True)
        result["status"] = "failed"
        result["errors"].append(str(e))

    finally:
        result["finished_at"] = datetime.utcnow().isoformat() + "Z"
        save_run_log(result)

    return result


def run_batch(directory: str, api_key: str = None) -> list:
    """Process all transcript files in a directory."""
    dir_path = Path(directory)
    if not dir_path.exists():
        logger.error(f"Directory not found: {directory}")
        return []

    transcript_files = list(dir_path.glob("*.txt")) + list(dir_path.glob("*.json"))
    if not transcript_files:
        logger.warning(f"No .txt or .json files found in {directory}")
        return []

    logger.info(f"Batch: Processing {len(transcript_files)} demo transcript(s)...")
    results = []
    for tf in sorted(transcript_files):
        result = run_pipeline_a(str(tf), api_key=api_key)
        results.append(result)

    # Print batch summary
    succeeded = sum(1 for r in results if r["status"] == "success")
    failed = sum(1 for r in results if r["status"] == "failed")
    logger.info(f"\n{'='*50}")
    logger.info(f"BATCH COMPLETE: {succeeded} succeeded, {failed} failed")
    for r in results:
        status_icon = "✅" if r["status"] == "success" else "❌"
        logger.info(f"  {status_icon} {r['account_id'] or 'UNKNOWN'} | {r['transcript_path']}")
    logger.info(f"{'='*50}")

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Pipeline A: Demo transcript → v1 account memo + agent spec"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--transcript", help="Path to a single transcript file")
    group.add_argument("--batch", metavar="DIR", help="Directory of transcript files to process")

    parser.add_argument("--account-id", help="Override auto-generated account ID")
    parser.add_argument("--api-key", help="Groq API key (or set GROQ_API_KEY env var)")
    parser.add_argument("--dry-run", action="store_true", help="Extract and display without saving")
    parser.add_argument("--output-json", help="Write batch results to this JSON file")

    args = parser.parse_args()
    api_key = args.api_key or os.getenv("GROQ_API_KEY")

    if args.transcript:
        result = run_pipeline_a(
            args.transcript,
            account_id=args.account_id,
            api_key=api_key,
            dry_run=args.dry_run
        )
        if args.dry_run and "memo_preview" in result:
            print("\n--- MEMO PREVIEW ---")
            print(json.dumps(result["memo_preview"], indent=2))

        sys.exit(0 if result["status"] in ("success", "dry_run_success") else 1)

    elif args.batch:
        results = run_batch(args.batch, api_key=api_key)
        if args.output_json:
            with open(args.output_json, "w") as f:
                json.dump(results, f, indent=2)
            logger.info(f"Batch results written to {args.output_json}")
        sys.exit(0 if all(r["status"] == "success" for r in results) else 1)


if __name__ == "__main__":
    main()
