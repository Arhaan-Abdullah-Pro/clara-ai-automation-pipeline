"""
extractor.py
Extracts structured Account Memo JSON from call transcripts.
Uses Groq free-tier API (llama-3.1-8b-instant) — zero cost.
Falls back to rule-based extraction if Groq is unavailable.
"""

import os
import json
import re
import logging
from typing import Optional
import requests

logger = logging.getLogger(__name__)

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.1-8b-instant"  # Free on Groq

EXTRACTION_SYSTEM_PROMPT = """You are a precise data extraction assistant for Clara Answers, an AI voice agent platform.
Extract structured information from call transcripts into a JSON object.
Rules:
- Extract ONLY what is explicitly stated. Never invent details.
- If a field is not mentioned, set it to null or an empty list [].
- Flag genuinely unclear items in questions_or_unknowns.
- Do not paraphrase routing rules — capture them literally.
- Return ONLY valid JSON. No preamble, no markdown fences, no explanation.
"""

EXTRACTION_USER_PROMPT = """Extract the following fields from this call transcript into a JSON object.

Required fields:
{
  "account_id": "<auto-assigned, leave as null>",
  "company_name": "<string>",
  "business_hours": {
    "days": "<e.g. Monday-Friday>",
    "start": "<e.g. 8:00 AM>",
    "end": "<e.g. 5:00 PM>",
    "timezone": "<e.g. EST>"
  },
  "office_address": "<full address or null>",
  "services_supported": ["<list of services mentioned>"],
  "emergency_definition": ["<what counts as an emergency, as stated>"],
  "emergency_routing_rules": {
    "primary_contact": "<name/role>",
    "primary_phone": "<phone or null>",
    "order": ["<step 1>", "<step 2>"],
    "fallback": "<what to do if all fail>"
  },
  "non_emergency_routing_rules": {
    "action": "<e.g. take message, schedule callback>",
    "destination": "<name/email or null>",
    "notes": "<any special conditions>"
  },
  "call_transfer_rules": {
    "timeout_seconds": <number or null>,
    "retries": <number or null>,
    "message_if_transfer_fails": "<what agent should say>"
  },
  "integration_constraints": ["<any system constraints mentioned, e.g. never create sprinkler jobs in ServiceTrade>"],
  "after_hours_flow_summary": "<paragraph summary of after-hours behavior>",
  "office_hours_flow_summary": "<paragraph summary of office-hours behavior>",
  "questions_or_unknowns": ["<only truly missing critical items>"],
  "notes": "<brief freeform notes>"
}

TRANSCRIPT:
{transcript}

Return ONLY the JSON object.
"""


def extract_memo_with_groq(transcript: str, api_key: str) -> dict:
    """Call Groq API to extract structured memo from transcript."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
            {"role": "user", "content": EXTRACTION_USER_PROMPT.format(transcript=transcript)}
        ],
        "temperature": 0.1,
        "max_tokens": 2000
    }
    response = requests.post(GROQ_API_URL, headers=headers, json=payload, timeout=30)
    response.raise_for_status()
    raw = response.json()["choices"][0]["message"]["content"].strip()

    # Strip any accidental markdown fences
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    return json.loads(raw)


def extract_memo_rule_based(transcript: str) -> dict:
    """
    Fallback: rule-based extraction using regex patterns.
    Used when Groq API key is not set or API is unreachable.
    """
    text = transcript.lower()

    memo = {
        "account_id": None,
        "company_name": _extract_company_name(transcript),
        "business_hours": _extract_business_hours(transcript),
        "office_address": _extract_address(transcript),
        "services_supported": _extract_services(text),
        "emergency_definition": _extract_emergency_keywords(text),
        "emergency_routing_rules": {
            "primary_contact": None,
            "primary_phone": _extract_phone(transcript),
            "order": [],
            "fallback": "Leave voicemail and notify dispatch by email"
        },
        "non_emergency_routing_rules": {
            "action": "Take message and schedule callback during business hours",
            "destination": None,
            "notes": None
        },
        "call_transfer_rules": {
            "timeout_seconds": _extract_timeout(text),
            "retries": 2,
            "message_if_transfer_fails": "I was unable to reach our team directly. I've taken your information and someone will follow up with you shortly."
        },
        "integration_constraints": _extract_integration_constraints(text),
        "after_hours_flow_summary": "Greet caller, identify emergency vs non-emergency, collect contact info, attempt transfer if emergency, confirm follow-up.",
        "office_hours_flow_summary": "Greet caller, identify purpose, collect name and number, transfer to appropriate team or take message.",
        "questions_or_unknowns": ["Business hours not confirmed", "Emergency routing contacts not specified"],
        "notes": "Extracted via rule-based fallback — review and verify all fields."
    }
    return memo


def _extract_company_name(text: str) -> Optional[str]:
    patterns = [
        r"(?:company|business|firm|we are|this is|I'm with|I work for|called?)\s+([A-Z][A-Za-z\s&,\.]+?)(?:\.|,|\n|said|works?)",
        r"([A-Z][A-Za-z\s&]+(?:Fire|Protection|HVAC|Electrical|Alarm|Sprinkler|Services?|Solutions?|Systems?)[A-Za-z\s]*)",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()
    return None


def _extract_business_hours(text: str) -> dict:
    hours = {"days": None, "start": None, "end": None, "timezone": None}
    day_pattern = r"(monday\s*(?:through|to|-)\s*friday|mon\s*-\s*fri|weekdays|monday\s*to\s*friday)"
    time_pattern = r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))\s*(?:to|-|through|until)\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm))"
    tz_pattern = r"\b(EST|CST|MST|PST|EDT|CDT|MDT|PDT|Eastern|Central|Mountain|Pacific)\b"

    m = re.search(day_pattern, text, re.IGNORECASE)
    if m:
        hours["days"] = "Monday-Friday"

    m = re.search(time_pattern, text, re.IGNORECASE)
    if m:
        hours["start"] = m.group(1).upper()
        hours["end"] = m.group(2).upper()

    m = re.search(tz_pattern, text, re.IGNORECASE)
    if m:
        hours["timezone"] = m.group(1).upper()

    return hours


def _extract_address(text: str) -> Optional[str]:
    pattern = r"\d{3,5}\s+[A-Z][a-zA-Z\s]+(?:Street|St|Avenue|Ave|Road|Rd|Blvd|Drive|Dr|Lane|Ln|Way|Court|Ct)[,\s]+[A-Za-z\s]+,\s*[A-Z]{2}\s*\d{5}"
    m = re.search(pattern, text)
    return m.group(0).strip() if m else None


def _extract_services(text: str) -> list:
    service_keywords = ["fire protection", "sprinkler", "alarm", "hvac", "electrical",
                        "inspection", "suppression", "extinguisher", "monitoring",
                        "maintenance", "service calls", "emergency response"]
    return [kw.title() for kw in service_keywords if kw in text]


def _extract_emergency_keywords(text: str) -> list:
    triggers = []
    if "sprinkler" in text and ("leak" in text or "flood" in text or "flowing" in text):
        triggers.append("Sprinkler leak or uncontrolled water flow")
    if "fire alarm" in text or "smoke" in text:
        triggers.append("Fire alarm activation or smoke detection")
    if "carbon monoxide" in text or "co alarm" in text:
        triggers.append("Carbon monoxide alarm")
    if "life safety" in text:
        triggers.append("Life safety system failure")
    return triggers


def _extract_phone(text: str) -> Optional[str]:
    pattern = r"(?:\+1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}"
    m = re.search(pattern, text)
    return m.group(0) if m else None


def _extract_timeout(text: str) -> Optional[int]:
    m = re.search(r"(\d+)\s*seconds?", text)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*minutes?", text)
    if m:
        return int(m.group(1)) * 60
    return None


def _extract_integration_constraints(text: str) -> list:
    constraints = []
    if "servicetrade" in text:
        if "never" in text or "don't" in text or "do not" in text:
            constraints.append("Do not create jobs in ServiceTrade without explicit approval")
        else:
            constraints.append("ServiceTrade integration mentioned — verify job creation rules")
    if "never create" in text:
        m = re.search(r"never create\s+([^.]+)\.", text)
        if m:
            constraints.append(f"Never create {m.group(1).strip()}")
    return constraints


def extract_memo(transcript: str, api_key: Optional[str] = None) -> dict:
    """
    Main entry point. Tries Groq first, falls back to rule-based.
    """
    groq_key = api_key or os.getenv("GROQ_API_KEY")
    if groq_key:
        try:
            logger.info("Using Groq API for extraction...")
            memo = extract_memo_with_groq(transcript, groq_key)
            memo["_extraction_method"] = "groq_llm"
            return memo
        except Exception as e:
            logger.warning(f"Groq extraction failed: {e}. Falling back to rule-based.")

    logger.info("Using rule-based extraction...")
    memo = extract_memo_rule_based(transcript)
    memo["_extraction_method"] = "rule_based_fallback"
    return memo
