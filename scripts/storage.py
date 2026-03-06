"""
storage.py
Handles reading/writing all outputs to the repo file structure.
Storage is local JSON files (zero-cost, reproducible, git-trackable).
"""

import os
import json
import hashlib
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Base outputs directory
OUTPUTS_DIR = Path(os.getenv("OUTPUTS_DIR", "outputs/accounts"))


def ensure_dir(path: Path):
    path.mkdir(parents=True, exist_ok=True)


def generate_account_id(company_name: str, source_file: str = "") -> str:
    """
    Generate a stable, deterministic account ID.
    Format: ACC-<SLUG>-<SHORT_HASH>
    """
    slug = company_name.lower()
    slug = "".join(c if c.isalnum() else "-" for c in slug)
    slug = "-".join(filter(None, slug.split("-")))[:20]
    hash_input = f"{company_name}:{source_file}"
    short_hash = hashlib.md5(hash_input.encode()).hexdigest()[:6].upper()
    return f"ACC-{slug}-{short_hash}"


def account_dir(account_id: str, version: str) -> Path:
    return OUTPUTS_DIR / account_id / version


def save_memo(memo: dict, account_id: str, version: str) -> Path:
    """Save account memo JSON."""
    memo["account_id"] = account_id
    dir_path = account_dir(account_id, version)
    ensure_dir(dir_path)
    path = dir_path / "account_memo.json"
    with open(path, "w") as f:
        json.dump(memo, f, indent=2)
    logger.info(f"Saved memo: {path}")
    return path


def load_memo(account_id: str, version: str) -> Optional[dict]:
    """Load account memo JSON."""
    path = account_dir(account_id, version) / "account_memo.json"
    if not path.exists():
        logger.warning(f"Memo not found: {path}")
        return None
    with open(path) as f:
        return json.load(f)


def save_agent_spec(spec: dict, account_id: str, version: str) -> Path:
    """Save agent spec as JSON."""
    dir_path = account_dir(account_id, version)
    ensure_dir(dir_path)
    path = dir_path / "agent_spec.json"
    with open(path, "w") as f:
        json.dump(spec, f, indent=2)
    logger.info(f"Saved agent spec: {path}")
    return path


def load_agent_spec(account_id: str, version: str) -> Optional[dict]:
    """Load agent spec JSON."""
    path = account_dir(account_id, version) / "agent_spec.json"
    if not path.exists():
        logger.warning(f"Agent spec not found: {path}")
        return None
    with open(path) as f:
        return json.load(f)


def save_changelog(changelog: dict, changelog_md: str, account_id: str) -> tuple:
    """Save changelog JSON and markdown."""
    dir_path = OUTPUTS_DIR / account_id
    ensure_dir(dir_path)

    json_path = dir_path / "changelog.json"
    md_path = dir_path / "changelog.md"

    with open(json_path, "w") as f:
        json.dump(changelog, f, indent=2)
    with open(md_path, "w") as f:
        f.write(changelog_md)

    logger.info(f"Saved changelog: {json_path}, {md_path}")
    return json_path, md_path


def save_run_log(entry: dict, log_file: str = "outputs/run_log.jsonl"):
    """Append a run log entry for observability."""
    ensure_dir(Path(log_file).parent)
    with open(log_file, "a") as f:
        f.write(json.dumps(entry) + "\n")


def list_accounts() -> list:
    """List all processed account IDs."""
    if not OUTPUTS_DIR.exists():
        return []
    return [d.name for d in OUTPUTS_DIR.iterdir() if d.is_dir()]


def get_account_summary() -> list:
    """Return a summary of all accounts and their versions."""
    summaries = []
    for account_id in list_accounts():
        acc_dir = OUTPUTS_DIR / account_id
        versions = []
        for v in ["v1", "v2"]:
            memo_path = acc_dir / v / "account_memo.json"
            if memo_path.exists():
                with open(memo_path) as f:
                    memo = json.load(f)
                versions.append({
                    "version": v,
                    "company_name": memo.get("company_name"),
                    "questions_count": len(memo.get("questions_or_unknowns", []))
                })
        has_changelog = (acc_dir / "changelog.json").exists()
        summaries.append({
            "account_id": account_id,
            "versions": versions,
            "has_changelog": has_changelog
        })
    return summaries


def read_transcript(filepath: str) -> str:
    """Read transcript from file, supporting .txt and .json."""
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"Transcript file not found: {filepath}")

    with open(path) as f:
        content = f.read()

    # If JSON with a transcript field, extract it
    try:
        data = json.loads(content)
        if isinstance(data, dict):
            return data.get("transcript") or data.get("text") or content
    except json.JSONDecodeError:
        pass

    return content
