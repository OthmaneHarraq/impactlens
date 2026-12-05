# Standing rules for AI coding assistants in this repo

- **No AI trailers in commits.** Do not add `Co-Authored-By` or any other AI attribution lines to commit messages.
- **Run both secret greps before every commit:** `git grep -n "AIza" -- ":!CLAUDE.md"` and `git grep -n -E "AQ\.Ab8" -- ":!CLAUDE.md"` (this file is excluded because it names the patterns). Also confirm `.env` is git-ignored and untracked. If either grep matches, stop and tell the user before pushing.
- **Never touch the contents of `.env` in logs or files.** Its values (especially `GOOGLE_API_KEY`) must never be printed or copied into code, docs, the README, `.env.example`, logs or `docs/prompt_logs/`. To change a setting, edit only that line.
- **Gemini budget is $5 total** (prepaid credits with a hard cap). Plan live runs (evals, UI checks, live tests) to stay well under it, and report approximate usage after each live run.
- Stage explicit paths only (no `git add -A`).
