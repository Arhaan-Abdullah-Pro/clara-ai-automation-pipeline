"""
batch_run.py
End-to-end batch runner for all 5 demo + 5 onboarding calls.
Usage:
    python batch_run.py
    python batch_run.py --demo-dir data/transcripts/demo --onboarding-dir data/transcripts/onboarding
    python batch_run.py --api-key YOUR_GROQ_KEY
"""

import argparse
import json
import logging
import sys
import os
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))

from pipeline_a import run_pipeline_a, run_batch as batch_a
from pipeline_b import run_pipeline_b, auto_match_account_id, run_batch as batch_b
from storage import get_account_summary

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("batch_run")

DEMO_DIR = "data/transcripts/demo"
ONBOARDING_DIR = "data/transcripts/onboarding"
BATCH_REPORT_PATH = "outputs/batch_report.json"


def run_full_batch(demo_dir: str, onboarding_dir: str, api_key: str = None) -> dict:
    """
    Run Pipeline A on all demo transcripts, then Pipeline B on all onboarding transcripts.
    """
    report = {
        "run_id": datetime.utcnow().strftime("%Y%m%d_%H%M%S"),
        "started_at": datetime.utcnow().isoformat() + "Z",
        "pipeline_a_results": [],
        "pipeline_b_results": [],
        "summary": {}
    }

    # ── Pipeline A ────────────────────────────────────────────────────────────
    logger.info("=" * 60)
    logger.info("PHASE 1: Running Pipeline A (Demo → v1)")
    logger.info("=" * 60)

    demo_path = Path(demo_dir)
    if demo_path.exists():
        demo_files = sorted(demo_path.glob("*.txt")) + sorted(demo_path.glob("*.json"))
        for tf in demo_files:
            result = run_pipeline_a(str(tf), api_key=api_key)
            report["pipeline_a_results"].append(result)
    else:
        logger.warning(f"Demo dir not found: {demo_dir}")

    # ── Pipeline B ────────────────────────────────────────────────────────────
    logger.info("=" * 60)
    logger.info("PHASE 2: Running Pipeline B (Onboarding → v2)")
    logger.info("=" * 60)

    onboarding_path = Path(onboarding_dir)
    if onboarding_path.exists():
        onboarding_files = sorted(onboarding_path.glob("*.txt")) + sorted(onboarding_path.glob("*.json"))
        for tf in onboarding_files:
            matched_id = auto_match_account_id(str(tf))
            if not matched_id:
                logger.warning(f"No account match for {tf.name} — skipping")
                report["pipeline_b_results"].append({
                    "status": "skipped",
                    "reason": "no_account_match",
                    "file": str(tf)
                })
                continue
            result = run_pipeline_b(str(tf), matched_id, api_key=api_key)
            report["pipeline_b_results"].append(result)
    else:
        logger.warning(f"Onboarding dir not found: {onboarding_dir}")

    # ── Summary ───────────────────────────────────────────────────────────────
    a_ok = sum(1 for r in report["pipeline_a_results"] if r.get("status") == "success")
    a_fail = sum(1 for r in report["pipeline_a_results"] if r.get("status") == "failed")
    b_ok = sum(1 for r in report["pipeline_b_results"] if r.get("status") == "success")
    b_fail = sum(1 for r in report["pipeline_b_results"] if r.get("status") == "failed")
    b_skip = sum(1 for r in report["pipeline_b_results"] if r.get("status") == "skipped")

    report["summary"] = {
        "pipeline_a": {"success": a_ok, "failed": a_fail, "total": len(report["pipeline_a_results"])},
        "pipeline_b": {"success": b_ok, "failed": b_fail, "skipped": b_skip, "total": len(report["pipeline_b_results"])},
        "accounts_processed": get_account_summary()
    }
    report["finished_at"] = datetime.utcnow().isoformat() + "Z"

    # Save report
    Path(BATCH_REPORT_PATH).parent.mkdir(parents=True, exist_ok=True)
    with open(BATCH_REPORT_PATH, "w") as f:
        json.dump(report, f, indent=2)

    # Print final summary
    logger.info("")
    logger.info("=" * 60)
    logger.info("BATCH RUN COMPLETE")
    logger.info("=" * 60)
    logger.info(f"Pipeline A: {a_ok}/{len(report['pipeline_a_results'])} succeeded")
    logger.info(f"Pipeline B: {b_ok}/{len(report['pipeline_b_results'])} succeeded, {b_skip} skipped")
    logger.info(f"Full report: {BATCH_REPORT_PATH}")
    logger.info("")

    for acc in report["summary"]["accounts_processed"]:
        versions = ", ".join(v["version"] for v in acc["versions"])
        company = acc["versions"][0]["company_name"] if acc["versions"] else "?"
        cl = "✅ changelog" if acc["has_changelog"] else "⚠️  no changelog"
        logger.info(f"  [{versions}] {acc['account_id']} | {company} | {cl}")

    return report


def main():
    parser = argparse.ArgumentParser(description="Full batch run: all demo + onboarding transcripts")
    parser.add_argument("--demo-dir", default=DEMO_DIR)
    parser.add_argument("--onboarding-dir", default=ONBOARDING_DIR)
    parser.add_argument("--api-key", help="Groq API key (or set GROQ_API_KEY env var)")
    args = parser.parse_args()

    api_key = args.api_key or os.getenv("GROQ_API_KEY")
    report = run_full_batch(args.demo_dir, args.onboarding_dir, api_key=api_key)

    a_ok = report["summary"]["pipeline_a"]["success"]
    b_ok = report["summary"]["pipeline_b"]["success"]
    a_total = report["summary"]["pipeline_a"]["total"]
    b_total = report["summary"]["pipeline_b"]["total"]

    # Exit 0 only if at least 1 pipeline succeeded (graceful for missing data)
    if a_ok + b_ok == 0 and a_total + b_total > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
