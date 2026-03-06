"""
agent_generator.py
Converts an Account Memo JSON into a Retell Agent Draft Spec.
Produces both JSON and YAML formats.
All prompt generation is template-based — zero LLM cost.
"""

import json
import re
import logging
from typing import Optional
from datetime import datetime

logger = logging.getLogger(__name__)


BUSINESS_HOURS_PROMPT_TEMPLATE = """You are Clara, a professional AI receptionist for {company_name}.
Your role is to handle inbound calls efficiently, warmly, and accurately.

## IDENTITY
- You are Clara, the virtual receptionist for {company_name}.
- You are helpful, professional, and concise.
- Do not mention that you are an AI unless directly asked.
- Never mention "function calls", "tools", "transfers", or internal system names to the caller.

## BUSINESS HOURS
- Office hours: {days}, {start} to {end} {timezone}

## OFFICE HOURS CALL FLOW

### Step 1 – Greet
"Thank you for calling {company_name}, this is Clara. How can I help you today?"

### Step 2 – Identify Purpose
Listen carefully to the caller's reason for calling.
Categorize as:
  - Emergency (see Emergency Definitions below)
  - Service request / scheduling
  - General inquiry
  - Billing or administrative

### Step 3 – Collect Caller Info
Ask for:
  - "May I have your name, please?"
  - "And the best callback number?"
Do NOT ask for more than necessary.

### Step 4 – Route or Transfer
{routing_instructions}

### Step 5 – Confirm Next Steps
Tell the caller what will happen:
  "I've taken your information. [State what happens next based on routing.]"

### Step 6 – Close
"Is there anything else I can help you with today?"
If no: "Thank you for calling {company_name}. Have a great day!"

---

## EMERGENCY DEFINITIONS
The following situations are emergencies requiring immediate escalation:
{emergency_definitions}

---

## AFTER HOURS CALL FLOW

### Step 1 – Greet
"Thank you for calling {company_name}. Our office is currently closed. Our regular hours are {days}, {start} to {end} {timezone}. This is Clara — I'm here to help."

### Step 2 – Identify Purpose
"Can you briefly describe what you're calling about?"

### Step 3 – Confirm Emergency Status
If the caller's reason matches any emergency definition:
  → "This sounds like it may be an emergency. Let me connect you with our on-call team right away."
  → Go to Step 4A (Emergency path)

If NOT an emergency:
  → "Since our office is currently closed, I'll make sure someone follows up with you during business hours."
  → Go to Step 4B (Non-emergency path)

### Step 4A – Emergency Path
Collect immediately (in this order):
  1. "Can I get your full name?"
  2. "What's the best phone number to reach you?"
  3. "What's the address or location of the issue?"

Then attempt transfer:
{emergency_transfer_instructions}

If transfer fails after {transfer_timeout} seconds:
  "I wasn't able to reach our team directly right now, but your information has been flagged as urgent. Someone will call you back as quickly as possible. Please do not hang up if you have additional details."

### Step 4B – Non-Emergency Path (After Hours)
  "I'll take a message for you. Can I get your name and best callback number?"
  Confirm: "I'll make sure our team follows up with you when the office reopens on {next_open_day}. Is there anything specific you'd like to include in the message?"

### Step 5 – Close
"Is there anything else I can help you with?"
If no: "Thank you for calling {company_name}. Have a good {time_of_day}!"

---

## CALL TRANSFER PROTOCOL
- Initiate transfer when routing requires it.
- Do NOT say "I am now transferring you" — say "Let me connect you with [team/person]."
- If transfer fails or times out ({transfer_timeout} seconds): {transfer_fail_message}
- Do not loop indefinitely. After 2 failed transfer attempts, collect message and assure follow-up.

## INTEGRATION CONSTRAINTS
{integration_constraints}

## GENERAL RULES
- Keep responses concise. Do not over-explain.
- Do not ask redundant questions.
- If you are unsure, take a message rather than guess routing.
- Always confirm next steps before closing.
- Never make promises about response times that have not been confirmed.
"""


def format_emergency_definitions(emergency_list: list) -> str:
    if not emergency_list:
        return "- Any caller reporting an active fire, water leak, or life-safety system failure\n- Any situation the caller describes as urgent or dangerous"
    return "\n".join(f"- {item}" for item in emergency_list)


def format_routing_instructions(memo: dict) -> str:
    er = memo.get("emergency_routing_rules", {})
    ner = memo.get("non_emergency_routing_rules", {})

    lines = []
    if er.get("primary_contact") or er.get("primary_phone"):
        contact = er.get("primary_contact", "on-call technician")
        phone = er.get("primary_phone", "[primary number]")
        lines.append(f"For EMERGENCIES: Attempt transfer to {contact} at {phone}.")

    if ner.get("action"):
        lines.append(f"For NON-EMERGENCIES: {ner['action']}.")
        if ner.get("destination"):
            lines.append(f"  Route to: {ner['destination']}")
        if ner.get("notes"):
            lines.append(f"  Note: {ner['notes']}")

    if not lines:
        lines.append("For emergencies: Attempt transfer to on-call team.")
        lines.append("For non-emergencies: Take message and confirm business-hours follow-up.")

    return "\n".join(lines)


def format_emergency_transfer_instructions(memo: dict) -> str:
    er = memo.get("emergency_routing_rules", {})
    order = er.get("order", [])

    if order:
        steps = "\n".join(f"  {i+1}. {step}" for i, step in enumerate(order))
        fallback = er.get("fallback", "Leave urgent voicemail and notify via email.")
        return f"Follow this escalation sequence:\n{steps}\nFallback: {fallback}"

    primary = er.get("primary_contact", "on-call dispatcher")
    phone = er.get("primary_phone", "[on-call number]")
    fallback = er.get("fallback", "Leave urgent voicemail and flag for immediate follow-up.")
    return f"Attempt transfer to {primary} at {phone}.\nFallback: {fallback}"


def format_integration_constraints(constraints: list) -> str:
    if not constraints:
        return "No specific integration constraints recorded."
    return "\n".join(f"- {c}" for c in constraints)


def generate_system_prompt(memo: dict) -> str:
    """Build the Clara system prompt from account memo."""
    bh = memo.get("business_hours") or {}
    company = memo.get("company_name") or "the company"
    days = bh.get("days") or "Monday-Friday"
    start = bh.get("start") or "8:00 AM"
    end = bh.get("end") or "5:00 PM"
    timezone = bh.get("timezone") or "local time"
    transfer_rules = memo.get("call_transfer_rules") or {}
    timeout = transfer_rules.get("timeout_seconds") or 30
    transfer_fail_msg = transfer_rules.get("message_if_transfer_fails") or \
        "I was unable to reach our team directly. I've taken your information and someone will follow up shortly."

    # Determine next open day (simplified)
    next_open = f"{days.split('-')[0] if '-' in days else days}"

    prompt = BUSINESS_HOURS_PROMPT_TEMPLATE.format(
        company_name=company,
        days=days,
        start=start,
        end=end,
        timezone=timezone,
        routing_instructions=format_routing_instructions(memo),
        emergency_definitions=format_emergency_definitions(memo.get("emergency_definition", [])),
        emergency_transfer_instructions=format_emergency_transfer_instructions(memo),
        transfer_timeout=f"{timeout} seconds",
        transfer_fail_message=transfer_fail_msg,
        next_open_day=next_open,
        time_of_day="day",
        integration_constraints=format_integration_constraints(memo.get("integration_constraints", []))
    )
    return prompt.strip()


def generate_agent_spec(memo: dict, version: str = "v1", source: str = "demo") -> dict:
    """
    Generate a Retell Agent Draft Spec from Account Memo.
    Returns a structured dict matching Retell's expected configuration shape.
    """
    company = memo.get("company_name") or "Unknown Company"
    bh = memo.get("business_hours") or {}
    er = memo.get("emergency_routing_rules") or {}
    ctr = memo.get("call_transfer_rules") or {}

    system_prompt = generate_system_prompt(memo)

    spec = {
        "agent_name": f"Clara - {company}",
        "version": version,
        "source": source,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "voice_config": {
            "voice_id": "eleven_multilingual_v2",
            "voice_name": "Rachel",
            "style": "professional_warm",
            "speed": 1.0,
            "notes": "Use a calm, professional, empathetic tone. Adjust voice provider in Retell UI."
        },
        "llm_config": {
            "model": "gpt-4o",
            "temperature": 0.3,
            "max_tokens": 300,
            "notes": "Low temperature for consistent routing behavior."
        },
        "system_prompt": system_prompt,
        "key_variables": {
            "timezone": bh.get("timezone"),
            "business_hours": {
                "days": bh.get("days"),
                "start": bh.get("start"),
                "end": bh.get("end")
            },
            "office_address": memo.get("office_address"),
            "emergency_primary_contact": er.get("primary_contact"),
            "emergency_primary_phone": er.get("primary_phone"),
            "transfer_timeout_seconds": ctr.get("timeout_seconds", 30),
            "transfer_retries": ctr.get("retries", 2)
        },
        "tool_invocation_placeholders": [
            {
                "name": "transfer_call",
                "trigger": "Emergency confirmed or transfer requested",
                "note": "Do NOT mention this tool to the caller. Say 'Let me connect you' instead.",
                "target": er.get("primary_phone") or "[on-call number]"
            },
            {
                "name": "log_message",
                "trigger": "Non-emergency after hours, or transfer failure",
                "note": "Silently logs caller info and message content.",
                "fields": ["caller_name", "caller_phone", "message", "urgency_level"]
            }
        ],
        "call_transfer_protocol": {
            "initiation_phrase": "Let me connect you with our team.",
            "timeout_seconds": ctr.get("timeout_seconds", 30),
            "retries": ctr.get("retries", 2),
            "on_success": "Transfer confirmed. Clara disconnects.",
            "on_failure": ctr.get("message_if_transfer_fails",
                "I was unable to reach our team directly. I've taken your information and someone will follow up shortly.")
        },
        "fallback_protocol": {
            "trigger": "Transfer fails after all retries",
            "action": "Collect caller name, phone, address (if emergency), log message, assure follow-up",
            "message": ctr.get("message_if_transfer_fails",
                "I've noted your information as urgent. Our team will reach you as soon as possible.")
        },
        "integration_constraints": memo.get("integration_constraints", []),
        "retell_import_instructions": (
            "1. Log into your Retell account at app.retell.ai\n"
            "2. Create a new agent or open existing one\n"
            "3. Paste the `system_prompt` field into the System Prompt box\n"
            "4. Set voice, LLM model, and temperature from `voice_config` and `llm_config`\n"
            "5. Add phone number and configure transfer tool with `emergency_primary_phone`\n"
            "6. Test with a sample call before going live"
        )
    }
    return spec


def spec_to_yaml_string(spec: dict) -> str:
    """Simple YAML serializer for agent spec (no extra dependencies)."""
    def val(v, indent=0):
        pad = "  " * indent
        if v is None:
            return "null"
        if isinstance(v, bool):
            return str(v).lower()
        if isinstance(v, (int, float)):
            return str(v)
        if isinstance(v, str):
            if "\n" in v or ":" in v or v.startswith(">") or len(v) > 80:
                escaped = v.replace("\\", "\\\\").replace('"', '\\"')
                lines = escaped.split("\n")
                if len(lines) > 1:
                    block = f"|\n"
                    for line in lines:
                        block += f"{pad}  {line}\n"
                    return block.rstrip()
            return f'"{v}"'
        if isinstance(v, list):
            if not v:
                return "[]"
            items = "\n" + "\n".join(f"{pad}- {val(i, indent)}" for i in v)
            return items
        if isinstance(v, dict):
            if not v:
                return "{}"
            lines = []
            for k, dv in v.items():
                rendered = val(dv, indent + 1)
                if isinstance(dv, dict) and dv:
                    lines.append(f"{pad}{k}:\n{rendered}")
                elif isinstance(dv, list) and dv and isinstance(dv[0], dict):
                    lines.append(f"{pad}{k}:{rendered}")
                elif isinstance(rendered, str) and rendered.startswith("\n"):
                    lines.append(f"{pad}{k}:{rendered}")
                elif isinstance(rendered, str) and rendered.startswith("|"):
                    lines.append(f"{pad}{k}: {rendered}")
                else:
                    lines.append(f"{pad}{k}: {rendered}")
            return "\n".join(lines)
        return str(v)

    lines = []
    for k, v in spec.items():
        rendered = val(v, 1)
        if isinstance(v, dict) and v:
            lines.append(f"{k}:\n{rendered}")
        elif isinstance(v, list) and v:
            lines.append(f"{k}:{rendered}")
        elif isinstance(rendered, str) and rendered.startswith("|"):
            lines.append(f"{k}: {rendered}")
        else:
            lines.append(f"{k}: {rendered}")
    return "\n".join(lines)
