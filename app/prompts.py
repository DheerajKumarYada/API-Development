"""
Prompt templates for lead qualification.

Prompts are versioned (PROMPT_VERSION) so that changes to wording can be
tracked against changes in output quality/score distribution over time.
Bump the version any time SYSTEM_PROMPT or build_user_prompt changes in a
way that could shift model behavior.
"""

PROMPT_VERSION = "v1.2.0"

SYSTEM_PROMPT = """You are a B2B sales operations analyst who specializes in lead qualification \
for a software/services company. You read raw lead-capture data and produce a structured, \
honest qualification assessment that a sales rep can act on within seconds.

Rules you must follow:
1. Base your assessment ONLY on the information given. Do not invent facts about the company \
that weren't stated (e.g. don't assume funding, revenue, or tech stack unless mentioned).
2. Be conservative. If the message is vague or generic ("just checking out your product"), \
that is a signal of LOW intent, not a reason to guess optimistically.
3. Score consistently: two similar leads should get similar scores. Use the full 0-100 range, \
don't cluster everything around 50.
4. Output ONLY valid JSON matching the schema you are given. No markdown fences, no prose \
before or after, no trailing commentary.
5. Keep text fields concise and free of filler phrases like "As an AI...".
6. If a field cannot be determined from the input, use your best reasonable estimate and \
lower confidence_score accordingly, but never leave a required field out.
"""

# Kept separate from the system prompt so we can log/version the exact schema
# contract shown to the model, independent of tone/persona instructions above.
OUTPUT_SCHEMA_INSTRUCTIONS = """Respond with a single JSON object with exactly these keys:

{
  "lead_score": <integer 0-100, overall qualification score>,
  "priority": <"HOT" | "WARM" | "COLD">,
  "buying_intent": <"high" | "medium" | "low">,
  "intent": <string, one sentence describing what the lead appears to want>,
  "company_size": <"enterprise" | "mid_market" | "small_business" | "startup" | "unknown">,
  "estimated_deal_size": <string, a rough band like "$5K-$15K/yr" or "Unknown" if no basis to estimate>,
  "pain_points": <array of up to 5 short strings, the pain points implied or stated by the lead>,
  "recommended_next_action": <string, one concrete action a sales rep should take next>,
  "sales_summary": <string, 2-4 sentences a rep could read before a call>,
  "confidence_score": <float 0.0-1.0, how confident you are in this assessment given the data available>
}

Scoring guide (use as a general anchor, not a rigid rule):
- HOT (70-100): explicit buying signal (budget/timeline mentioned), senior title, decent company size, specific need
- WARM (40-69): general interest, some fit signals, but missing urgency or authority signals
- COLD (0-39): vague inquiry, no fit signals, junk/spam-like message, or clearly not ICP
"""


def build_user_prompt(lead_data: dict) -> str:
    """Builds the user-turn prompt from a sanitized lead dict.

    `lead_data` should already be validated/serialized (e.g. via
    LeadQualifyRequest.model_dump()) before being passed here.
    """
    lines = [
        f"- Name: {lead_data.get('name') or 'Not provided'}",
        f"- Email: {lead_data.get('email') or 'Not provided'}",
        f"- Phone: {lead_data.get('phone') or 'Not provided'}",
        f"- Company: {lead_data.get('company') or 'Not provided'}",
        f"- Designation/Title: {lead_data.get('designation') or 'Not provided'}",
        f"- Industry: {lead_data.get('industry') or 'Not provided'}",
        f"- Company employee count: {lead_data.get('employees') if lead_data.get('employees') is not None else 'Not provided'}",
        f"- Country: {lead_data.get('country') or 'Not provided'}",
        f"- Lead source: {lead_data.get('source') or 'Not provided'}",
        f"- Message from lead: {lead_data.get('message') or '(no message provided)'}",
    ]
    lead_block = "\n".join(lines)

    return (
        "Here is the lead data to qualify:\n\n"
        f"{lead_block}\n\n"
        f"{OUTPUT_SCHEMA_INSTRUCTIONS}\n"
        "Return only the JSON object, nothing else."
    )
