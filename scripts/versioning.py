"""
versioning.py
Applies onboarding-derived updates to a v1 Account Memo.
Produces v2 memo, v2 agent spec, and a structured changelog.
"""

import copy
import json
import logging
from datetime import datetime
from typing import Any, Optional

logger = logging.getLogger(__name__)


def deep_diff(old: Any, new: Any, path: str = "") -> list:
    """
    Recursively compare two values and return a list of change records.
    Each record: {"path": str, "old": any, "new": any, "change_type": str}
    """
    changes = []

    if type(old) != type(new) and not (old is None or new is None):
        changes.append({"path": path, "old": old, "new": new, "change_type": "type_change"})
        return changes

    if isinstance(old, dict) and isinstance(new, dict):
        all_keys = set(list(old.keys()) + list(new.keys()))
        for key in all_keys:
            child_path = f"{path}.{key}" if path else key
            if key not in old:
                changes.append({"path": child_path, "old": None, "new": new[key], "change_type": "added"})
            elif key not in new:
                changes.append({"path": child_path, "old": old[key], "new": None, "change_type": "removed"})
            else:
                changes.extend(deep_diff(old[key], new[key], child_path))

    elif isinstance(old, list) and isinstance(new, list):
        if old != new:
            changes.append({"path": path, "old": old, "new": new, "change_type": "list_updated"})

    else:
        if old != new:
            changes.append({"path": path, "old": old, "new": new, "change_type": "updated"})

    return changes


def apply_patch(v1_memo: dict, onboarding_memo: dict) -> dict:
    """
    Merge onboarding memo into v1 memo.
    Rules:
    - Onboarding data WINS over demo data (more precise)
    - Null/empty onboarding values do NOT overwrite v1 values (preserve what we know)
    - Lists are REPLACED not appended (onboarding is authoritative)
    - questions_or_unknowns: items resolved by onboarding are removed
    - Always preserve account_id from v1
    """
    v2 = copy.deepcopy(v1_memo)

    def is_empty(val):
        return val is None or val == "" or val == [] or val == {}

    def smart_merge(base: Any, update: Any, path: str = "") -> Any:
        if isinstance(base, dict) and isinstance(update, dict):
            result = copy.deepcopy(base)
            for key, uval in update.items():
                if key in ("account_id", "_extraction_method"):
                    continue  # preserve from v1
                if is_empty(uval):
                    # Onboarding left this blank — preserve v1 value
                    logger.debug(f"Preserving v1 value for {path}.{key} (onboarding empty)")
                else:
                    bval = base.get(key)
                    if isinstance(bval, dict) and isinstance(uval, dict):
                        result[key] = smart_merge(bval, uval, f"{path}.{key}")
                    else:
                        result[key] = uval
            return result
        else:
            return update if not is_empty(update) else base

    v2 = smart_merge(v1_memo, onboarding_memo)
    v2["account_id"] = v1_memo.get("account_id")  # always preserve

    # Resolve questions_or_unknowns
    v1_questions = set(v1_memo.get("questions_or_unknowns", []))
    v2_questions = set(onboarding_memo.get("questions_or_unknowns", []))
    resolved = v1_questions - v2_questions
    v2["questions_or_unknowns"] = list(v2_questions)
    v2["_resolved_questions"] = list(resolved)

    return v2


def generate_changelog(v1_memo: dict, v2_memo: dict,
                        v1_spec: dict, v2_spec: dict,
                        account_id: str) -> dict:
    """
    Produce a structured changelog comparing v1 and v2.
    """
    memo_changes = deep_diff(v1_memo, v2_memo)
    prompt_changed = v1_spec.get("system_prompt") != v2_spec.get("system_prompt")

    # Categorize changes
    confirmed = []
    overridden = []
    added = []

    for change in memo_changes:
        path = change["path"]
        if path.startswith("_"):
            continue  # skip internal metadata fields
        if change["change_type"] == "added":
            added.append({"field": path, "value": change["new"]})
        elif change["change_type"] in ("updated", "list_updated", "type_change"):
            if change["old"] is None or change["old"] == [] or change["old"] == {}:
                confirmed.append({"field": path, "confirmed_value": change["new"]})
            else:
                overridden.append({
                    "field": path,
                    "demo_value": change["old"],
                    "onboarding_value": change["new"]
                })

    resolved_questions = v2_memo.get("_resolved_questions", [])

    changelog = {
        "account_id": account_id,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "from_version": "v1",
        "to_version": "v2",
        "summary": {
            "total_fields_changed": len(confirmed) + len(overridden) + len(added),
            "fields_confirmed_from_demo": len(confirmed),
            "fields_overridden_by_onboarding": len(overridden),
            "fields_newly_added": len(added),
            "questions_resolved": len(resolved_questions),
            "agent_prompt_regenerated": prompt_changed
        },
        "confirmed_fields": confirmed,
        "overridden_fields": overridden,
        "newly_added_fields": added,
        "resolved_questions": resolved_questions,
        "remaining_questions": v2_memo.get("questions_or_unknowns", []),
        "notes": (
            "v2 generated from onboarding call. "
            "All overridden fields were demo-derived assumptions replaced by confirmed values. "
            "Agent prompt was regenerated from updated memo."
            if overridden else
            "v2 confirmed and extended v1 demo data. No conflicting overrides found."
        )
    }
    return changelog


def generate_changelog_markdown(changelog: dict) -> str:
    """Convert changelog dict to readable markdown."""
    s = changelog["summary"]
    lines = [
        f"# Changelog: {changelog['account_id']}",
        f"**v1 → v2** | Generated: {changelog['generated_at']}",
        "",
        "## Summary",
        f"- Total fields changed: **{s['total_fields_changed']}**",
        f"- Demo values confirmed: {s['fields_confirmed_from_demo']}",
        f"- Demo values overridden by onboarding: {s['fields_overridden_by_onboarding']}",
        f"- New fields added: {s['fields_newly_added']}",
        f"- Open questions resolved: {s['questions_resolved']}",
        f"- Agent prompt regenerated: {'Yes' if s['agent_prompt_regenerated'] else 'No'}",
        "",
    ]

    if changelog["overridden_fields"]:
        lines += ["## Overridden Fields (Demo → Onboarding)", ""]
        for item in changelog["overridden_fields"]:
            lines.append(f"### `{item['field']}`")
            lines.append(f"- **Demo (v1):** `{json.dumps(item['demo_value'])}`")
            lines.append(f"- **Onboarding (v2):** `{json.dumps(item['onboarding_value'])}`")
            lines.append("")

    if changelog["confirmed_fields"]:
        lines += ["## Confirmed Fields (were null in v1, filled by onboarding)", ""]
        for item in changelog["confirmed_fields"]:
            lines.append(f"- `{item['field']}`: `{json.dumps(item['confirmed_value'])}`")
        lines.append("")

    if changelog["newly_added_fields"]:
        lines += ["## Newly Added Fields", ""]
        for item in changelog["newly_added_fields"]:
            lines.append(f"- `{item['field']}`: `{json.dumps(item['value'])}`")
        lines.append("")

    if changelog["resolved_questions"]:
        lines += ["## Resolved Questions", ""]
        for q in changelog["resolved_questions"]:
            lines.append(f"- ✅ {q}")
        lines.append("")

    if changelog["remaining_questions"]:
        lines += ["## Remaining Open Questions", ""]
        for q in changelog["remaining_questions"]:
            lines.append(f"- ❓ {q}")
        lines.append("")

    lines.append(f"---\n*{changelog['notes']}*")
    return "\n".join(lines)
