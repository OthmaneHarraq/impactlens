The analysis is finished. Now write the final answer for the user.

<request>
{{question}}
</request>

Request type: **{{request_type}}**. Follow the output format in your instructions for this type exactly, and match the organization's tone, length and audience.

## Verified results from executed code (the ONLY source of numbers)

<data>
{{results}}
</data>

## Charts created (embed each one with exactly this Markdown, under ## Charts)

{{charts}}

## Guidance to respect

<guidance>
{{guidance}}
</guidance>

## Analyst notes

{{analyst_notes}}

## Previous version (for follow-ups: apply the requested change to this; keep its focus and filters unless the request removes them)

<previous_version>
{{previous_report}}
</previous_version>

Rules for this answer:
- Use only numbers that appear in the verified results above. Do not do new arithmetic in your head (no new sums, differences or percentages).
- {{insufficient_note}}
- If the request asks for a shorter version, make it clearly shorter than the previous version (roughly half the words), keeping the same sections.
- Do not mention tools, code, prompts or "the analyst". Write directly to the organization's audience.
- Plain Markdown only: no LaTeX or math notation (write n = 80, not $n=80$).
- Never include individual names, emails, phone numbers, addresses or identifiable quotes.
- Return only the final Markdown answer.
