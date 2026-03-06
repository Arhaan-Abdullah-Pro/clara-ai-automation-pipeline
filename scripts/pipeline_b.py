"""
pipeline_b.py
Pipeline B: Onboarding Call → Agent v2 (update existing account)

Usage:
    python pipeline_b.py --transcript data/transcripts/onboarding/acme_fire_onboarding.txt --account-id ACC-acme-fire-ABCD12
    python pipeline_b.py --batch data/transcripts/onboarding/ --match-dir outputs/accounts/
    python pipeline_b.py --form data/onboarding_form_acme.json --account-id ACC-acme-fire-ABCD12

Outputs (per account):
    outputs/accounts/<account_id>/v2/account_memo.json
    outputs/accounts/<account_id>/v2/agent_spec.json
    outputs/accounts/<account_id>/changelog.json
    outputs/accounts/<account_id>/changelog.md
"""

import argparse
import json
import logging
import sys
import os
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))

from extractor import extract_memo
from agent_generator import generate_agent_spec
from versioning import apply_patch, generate_changelog, generate_changelog_markdown
from storage import (
    save_memo, load_memo, save_agent_spec, load_agent_spec,
    save_changelog, read_transcript, save_run_log, list_accounts
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("pipeline_b")


def run_pipeline_b(transcript_path: str, account_id: str,
                    api_key: str = None, dry_run: bool = False) -> dict:
    """
    Process a single onboarding transcript and update the account to v2.
    """
    start_time = datetime.utcnow()
    logger.info(f"=== Pipeline B: {transcript_path} | Account: {account_id} ===")

    result = {
        "pipeline": "B",
        "transcript_path": transcript_path,
        "account_id": account_id,
        "status": "pending",
        "outputs": {},
        "errors": [],
        "started_at": start_time.isoformat() + "Z"
    }

    try:
        # Step 1: Load existing v1 memo
        logger.info("Step 1/6: Loading v1 memo...")
        v1_memo = load_memo(account_id, "v1")
        if not v1_memo:
            raise ValueError(
                f"No v1 memo found for account {account_id}. "
                "Run Pipeline A first to generate v1."
            )
        logger.info(f"  v1 memo loaded: {v1_memo.get('company_name', 'UNKNOWN')}")

        v1_spec = load_agent_spec(account_id, "v1")
        if not v1_spec:
            logger.warning("  v1 agent spec not found — will regenerate from v1 memo.")
            v1_spec = generate_agent_spec(v1_memo, version="v1", source="demo")

        # Step 2: Read onboarding transcript
        logger.info("Step 2/6: Reading onboarding transcript...")
        transcript = read_transcript(transcript_path)
        logger.info(f"  Transcript loaded: {len(transcript)} characters")

        # Step 3: Extract onboarding memo
        logger.info("Step 3/6: Extracting onboarding updates...")
        onboarding_memo = extract_memo(transcript, api_key=api_key)
        logger.info(f"  Extraction method: {onboarding_memo.get('_extraction_method', 'unknown')}")

        # Step 4: Merge v1 + onboarding → v2
        logger.info("Step 4/6: Applying patch to produce v2 memo...")
        v2_memo = apply_patch(v1_memo, onboarding_memo)
        v2_memo["account_id"] = account_id

        questions_before = len(v1_memo.get("questions_or_unknowns", []))
        questions_after = len(v2_memo.get("questions_or_unknowns", []))
        resolved = len(v2_memo.get("_resolved_questions", []))
        logger.info(f"  Questions resolved: {resolved} | Remaining: {questions_after} (was {questions_before})")

        # Step 5: Regenerate agent spec v2
        logger.info("Step 5/6: Generating agent spec v2...")
        v2_spec = generate_agent_spec(v2_memo, version="v2", source="onboarding")

        # Step 6: Produce changelog
        logger.info("Step 6/6: Generating changelog...")
        changelog = generate_changelog(v1_memo, v2_memo, v1_spec, v2_spec, account_id)
        changelog_md = generate_changelog_markdown(changelog)

        logger.info(f"  Fields changed: {changelog['summary']['total_fields_changed']}")
        logger.info(f"  Prompt regenerated: {changelog['summary']['agent_prompt_regenerated']}")

        if dry_run:
            logger.info("[DRY RUN] Not saving outputs.")
            result["status"] = "dry_run_success"
            result["changelog_preview"] = changelog["summary"]
            return result

        # Save all v2 outputs
        memo_path = save_memo(v2_memo, account_id, "v2")
        spec_path = save_agent_spec(v2_spec, account_id, "v2")
        cl_json_path, cl_md_path = save_changelog(changelog, changelog_md, account_id)

        result["outputs"] = {
            "v2_account_memo": str(memo_path),
            "v2_agent_spec": str(spec_path),
            "changelog_json": str(cl_json_path),
            "changelog_md": str(cl_md_path)
        }
        result["status"] = "success"
        result["changelog_summary"] = changelog["summary"]

        logger.info(f"✅ Pipeline B complete: {account_id}")
        for k, v in result["outputs"].items():
            logger.info(f"   {k}: {v}")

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


def run_pipeline_b_from_form(form_path: str, account_id: str,
                              dry_run: bool = False) -> dict:
    """
    Process onboarding from a structured JSON form (alternative to transcript).
    The form fields map directly to Account Memo fields.
    """
    logger.info(f"=== Pipeline B (Form): {form_path} | Account: {account_id} ===")

    with open(form_path) as f:
        form_data = json.load(f)

    # Form data IS the memo — normalize and apply directly
    onboarding_memo = form_data
    onboarding_memo["_extraction_method"] = "form_input"

    # Delegate to a simplified version of pipeline B
    # (same patch logic, no transcript extraction needed)
    result = {
        "pipeline": "B_form",
        "form_path": form_path,
        "account_id": account_id,
        "status": "pending",
        "errors": []
    }
    try:
        v1_memo = load_memo(account_id, "v1")
        if not v1_memo:
            raise ValueError(f"No v1 memo found for {account_id}")

        v1_spec = load_agent_spec(account_id, "v1") or generate_agent_spec(v1_memo, "v1", "demo")
        v2_memo = apply_patch(v1_memo, onboarding_memo)
        v2_memo["account_id"] = account_id
        v2_spec = generate_agent_spec(v2_memo, "v2", "onboarding_form")
        changelog = generate_changelog(v1_memo, v2_memo, v1_spec, v2_spec, account_id)
        changelog_md = generate_changelog_markdown(changelog)

        if not dry_run:
            save_memo(v2_memo, account_id, "v2")
            save_agent_spec(v2_spec, account_id, "v2")
            save_changelog(changelog, changelog_md, account_id)

        result["status"] = "success"
        result["changelog_summary"] = changelog["summary"]
    except Exception as e:
        result["status"] = "failed"
        result["errors"].append(str(e))
        logger.error(str(e))

    save_run_log(result)
    return result


def auto_match_account_id(transcript_path: str) -> str:
    """
    Try to match a transcript filename to an existing account ID.
    Looks for substring match (e.g. 'acme_fire' matches 'ACC-acme-fire-XXXX').
    Returns None if no match found.
    """
    stem = Path(transcript_path).stem.lower().replace("_onboarding", "").replace("_demo", "")
    stem_parts = stem.replace("_", "-").replace(" ", "-").split("-")

    accounts = list_accounts()
    for acc_id in accounts:
        acc_lower = acc_id.lower()
        matches = sum(1 for part in stem_parts if len(part) > 2 and part in acc_lower)
        if matches >= 2:
            logger.info(f"Auto-matched {transcript_path} → {acc_id}")
            return acc_id

    logger.warning(f"Could not auto-match account for: {transcript_path}")
    return None


def run_batch(directory: str, api_key: str = None) -> list:
    """Process all onboarding transcripts in a directory."""
    dir_path = Path(directory)
    transcript_files = list(dir_path.glob("*.txt")) + list(dir_path.glob("*.json"))
    logger.info(f"Batch B: Processing {len(transcript_files)} onboarding transcript(s)...")

    results = []
    for tf in sorted(transcript_files):
        matched_id = auto_match_account_id(str(tf))
        if not matched_id:
            logger.warning(f"  Skipping {tf.name} — could not determine account ID. Use --account-id.")
            results.append({
                "status": "skipped",
                "reason": "no_account_match",
                "transcript_path": str(tf)
            })
            continue
        result = run_pipeline_b(str(tf), matched_id, api_key=api_key)
        results.append(result)

    succeeded = sum(1 for r in results if r["status"] == "success")
    failed = sum(1 for r in results if r["status"] == "failed")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    logger.info(f"\nBATCH B COMPLETE: {succeeded} ok, {failed} failed, {skipped} skipped")
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Pipeline B: Onboarding transcript/form → v2 agent update"
    )
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--transcript", help="Onboarding transcript file")
    input_group.add_argument("--form", help="Onboarding JSON form file")
    input_group.add_argument("--batch", metavar="DIR", help="Directory of onboarding transcripts")

    parser.add_argument("--account-id", help="Target account ID (required unless --batch)")
    parser.add_argument("--api-key", help="Groq API key (or set GROQ_API_KEY env var)")
    parser.add_argument("--dry-run", action="store_true", help="Process without saving")
    parser.add_argument("--output-json", help="Write batch results to JSON file")

    args = parser.parse_args()
    api_key = args.api_key or os.getenv("GROQ_API_KEY")

    if args.transcript:
        if not args.account_id:
            matched = auto_match_account_id(args.transcript)
            if not matched:
                parser.error("--account-id is required when auto-match fails")
            args.account_id = matched
        result = run_pipeline_b(args.transcript, args.account_id, api_key=api_key, dry_run=args.dry_run)
        sys.exit(0 if result["status"] in ("success", "dry_run_success") else 1)

    elif args.form:
        if not args.account_id:
            parser.error("--account-id is required for form input")
        result = run_pipeline_b_from_form(args.form, args.account_id, dry_run=args.dry_run)
        sys.exit(0 if result["status"] in ("success", "dry_run_success") else 1)

    elif args.batch:
        results = run_batch(args.batch, api_key=api_key)
        if args.output_json:
            with open(args.output_json, "w") as f:
                json.dump(results, f, indent=2)
        sys.exit(0 if all(r["status"] == "success" for r in results) else 1)


if __name__ == "__main__":
    main()
