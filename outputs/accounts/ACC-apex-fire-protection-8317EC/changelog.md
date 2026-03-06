# Changelog: ACC-apex-fire-protection-8317EC
**v1 → v2** | Generated: 2026-03-06T09:08:49.543736Z

## Summary
- Total fields changed: **7**
- Demo values confirmed: 1
- Demo values overridden by onboarding: 6
- New fields added: 0
- Open questions resolved: 0
- Agent prompt regenerated: Yes

## Overridden Fields (Demo → Onboarding)

### `integration_constraints`
- **Demo (v1):** `["Do not create jobs in ServiceTrade without explicit approval", "Never create a sprinkler job directly"]`
- **Onboarding (v2):** `["Do not create jobs in ServiceTrade without explicit approval"]`

### `call_transfer_rules.timeout_seconds`
- **Demo (v1):** `30`
- **Onboarding (v2):** `45`

### `business_hours.end`
- **Demo (v1):** `"5 PM"`
- **Onboarding (v2):** `"5:30 PM"`

### `business_hours.start`
- **Demo (v1):** `"8 AM"`
- **Onboarding (v2):** `"7:30 AM"`

### `services_supported`
- **Demo (v1):** `["Fire Protection", "Sprinkler", "Alarm", "Inspection", "Suppression", "Monitoring", "Service Calls"]`
- **Onboarding (v2):** `["Fire Protection", "Sprinkler", "Alarm", "Inspection", "Suppression", "Extinguisher"]`

### `questions_or_unknowns`
- **Demo (v1):** `["Business hours not confirmed", "Emergency routing contacts not specified"]`
- **Onboarding (v2):** `["Emergency routing contacts not specified", "Business hours not confirmed"]`

## Confirmed Fields (were null in v1, filled by onboarding)

- `emergency_routing_rules.primary_phone`: `"614-555-0192"`

## Remaining Open Questions

- ❓ Emergency routing contacts not specified
- ❓ Business hours not confirmed

---
*v2 generated from onboarding call. All overridden fields were demo-derived assumptions replaced by confirmed values. Agent prompt was regenerated from updated memo.*