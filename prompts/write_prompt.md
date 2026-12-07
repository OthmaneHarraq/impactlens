The analysis is finished. Now write the final answer for the user.

<request>
{{question}}
</request>

Request type: **{{request_type}}**. Follow the output format in your instructions for this type exactly, and match the organization's tone and audience. Use the organization's preferred length unless the request explicitly asks for a different length (see the length rule below).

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
- Length rule: if the request explicitly asks for a shorter, briefer or condensed version, that request overrides the organization's preferred length. The previous version has about {{previous_words}} words, so aim for about {{target_words}} words (half). Keep the same sections, but cut secondary findings, repeated numbers and long tables (show at most a few rows, or summarize them in a sentence) rather than trimming every sentence. If the request also changes the focus, apply both: new focus, half the length.
- Do not mention tools, code, prompts or "the analyst". Write directly to the organization's audience.
- Plain Markdown only: no LaTeX or math notation (write n = 80, not $n=80$).
- Never include individual names, emails, phone numbers, addresses or identifiable quotes.
- Return only the final Markdown answer.
