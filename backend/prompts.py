"""Load prompt templates from /prompts, fill them in, and log every constructed prompt.

Templates use {{placeholder}} markers (double braces) so that code examples
containing normal { } braces don't break the substitution.
"""
import json
import re
from datetime import datetime

from backend.config import PROMPT_LOG_DIR, PROMPTS_DIR


def load_template(filename: str) -> str:
    return (PROMPTS_DIR / filename).read_text(encoding="utf-8")


def render(template: str, **values) -> str:
    def replace(match):
        key = match.group(1)
        if key not in values:
            raise KeyError(f"Missing value for prompt placeholder {{{{{key}}}}}")
        return str(values[key])

    return re.sub(r"\{\{(\w+)\}\}", replace, template)


def format_profile_block(profile: dict) -> str:
    """The organization profile as a structured block for the system prompt."""

    def as_list(items):
        return "\n".join(f"  - {item}" for item in items) if items else "  - (none listed)"

    return "\n".join(
        [
            "<organization_profile>",
            f"Name: {profile.get('name') or '(not set)'}",
            f"Mission: {profile.get('mission') or '(not set)'}",
            "Programs:",
            as_list(profile.get("programs")),
            "Key metrics tracked:",
            as_list(profile.get("metrics")),
            f"Report audience: {profile.get('audience') or '(not set)'}",
            f"Preferred tone: {profile.get('tone') or 'plain'}",
            f"Preferred length: {profile.get('length') or 'medium'}",
            "</organization_profile>",
        ]
    )


def build_system_prompt(profile: dict) -> str:
    return render(load_template("system_prompt.md"), profile_block=format_profile_block(profile))


def log_prompt(run_id: str, system_prompt: str, user_prompt: str, extra: dict | None = None) -> str:
    """Save the fully constructed prompt for one run as JSON. Returns the file path."""
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = PROMPT_LOG_DIR / f"{timestamp}_{run_id}.json"
    payload = {
        "run_id": run_id,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
        **(extra or {}),
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return str(path)
