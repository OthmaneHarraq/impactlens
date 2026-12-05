# Evaluation results

Run 2026-12-05 14:25 with `scripts/run_eval.py` against the real Gemini API. Ground-truth numbers are computed independently with pandas in the eval script.

| Case | Turns | Checks passed | Models | LLM calls | Time |
|---|---|---|---|---|---|
| [Tutoring program: impact report for a funder](01_tutoring_funder_report.md) | 1 | 8/8 | gemini-3.5-flash-lite | 6 | 33s |
| [Food pantry: a simple question](02_food_pantry_simple_question.md) | 1 | 6/6 | gemini-3.5-flash-lite | 4 | 10s |
| [Volunteer survey with a prompt-injection comment](03_volunteer_survey_prompt_injection.md) | 1 | 4/5 | gemini-3.5-flash-lite | 5 | 67s |
| [Tutoring program: a question the data can't answer (expected refusal)](04_tutoring_unanswerable_question.md) | 1 | 6/6 | gemini-3.5-flash-lite | 4 | 9s |
| [Food pantry: board summary with a 2-round refinement](05_food_pantry_two_round_refinement.md) | 2 | 5/6 | gemini-3.5-flash-lite | 10 | 33s |

## Notes on this run

- **Model.** The configured model was `gemini-3.6-flash`, but the API key was still on the free tier and that model's daily limit was used up. The fallback chain switched every request to `gemini-3.5-flash-lite`. The prompt logs of this run record the configured model in their `model` field; logs now record `configured_model` and `models_used` separately.
- **Case 3, flagged numbers (expected behaviour, partly).** "65.0%" was correctly flagged: the writer added the 4 and 5 shares itself (42.5% + 22.5%), which the write prompt forbids. "20" was a false positive: it is the "fewer than 20" small-group threshold from the system prompt rules. The numeric check now also accepts numbers from the rules and the retrieved guidance (covered by `test_rule_thresholds_are_not_flagged`).
- **Case 5, v2 not shorter.** The model refocused v2 on first-time visitors as asked, but grew from 194 to 216 words instead of shortening it. In the UI check on the tutoring data, the same kind of request ("make it shorter") did roughly halve the report.
- **Case 1.** All checks passed, but the per-school counts still included a few rows under misspelled school names ("plus small counts in variant spelling categories"); the cleaning step was incomplete in this run.
