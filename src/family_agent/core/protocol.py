"""Parse one ReAct action. Only a real tool can supply the observation."""

import json
import re

from .runs import web_json

LABEL = re.compile(
    r"(?im)^[ \t]*(?:\*\*|__|`)?(Action Input|Action|Observation|Final Answer|Thought)"
    r"(?:\*\*|__|`)?[ \t]*:(?:\*\*|__|`)?[ \t]*"
)


def normalize_reply(text):
    text = LABEL.sub(lambda m: m[1].title() + ": ", text)
    if text.startswith(("{", "```")):
        try:
            obj = web_json(text)
        except ValueError:
            return text
        if isinstance(obj, dict) and isinstance(obj.get("action"), str):
            args = obj.get("action_input", obj.get("arguments"))
            if isinstance(args, dict) and re.fullmatch(r"[\w.:-]+", obj["action"]):
                return f"Action: {obj['action']}\nAction Input: {json.dumps(args, ensure_ascii=False)}"
    return text


def arguments(raw):
    # Discard model-generated observations, never arbitrary trailing commands.
    raw = re.split(r"(?m)^\s*(?:Observation|Final Answer|Thought):", raw, maxsplit=1)[0].strip()
    if raw.startswith("`") and not raw.startswith("```") and raw.endswith("`"):
        raw = raw[1:-1]
    result = web_json(raw)
    if isinstance(result, str):
        result = json.loads(result)
    if not isinstance(result, dict):
        raise ValueError("Ожидается объект JSON")
    return result
