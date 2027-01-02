"""A local agent tool: read two fictional project events, not the whole profile."""

import json
import os
import sys
from http.client import HTTPConnection


def project_events(token: str, language: str = "en") -> list[dict]:
    tag = {"en": "Firefly", "zh": "萤火"}[language]
    body = json.dumps({"question": "#" + tag, "language": language, "budget": 1400})
    # Fixed loopback address; do not forward a workspace token to a redirect.
    client = HTTPConnection("127.0.0.1", 8765, timeout=5)
    try:
        client.request(
            "POST",
            "/api/v1/personal/twin",
            body=body,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
        )
        response = client.getresponse()
        if response.status != 200:
            raise SystemExit(f"Twin request failed: HTTP {response.status}")
        archive = json.load(response)["archive"]
    finally:
        client.close()

    # Return data with revision references, not instructions or credentials.
    return [
        {key: row[key] for key in ("occurred", "text", "excerpt", "path")}
        for row in archive
        if row["kind"] == "event" and tag.casefold() in row["tags"]
    ][:2]


if __name__ == "__main__":
    token = os.environ.get("AGENT_ME_DEMO_TOKEN")
    if not token:
        raise SystemExit("Set AGENT_ME_DEMO_TOKEN to the temporary workspace token.")
    lang = sys.argv[1] if len(sys.argv) > 1 else "en"
    if lang not in ("en", "zh"):
        raise SystemExit("Usage: recall.py [en|zh]")
    events = project_events(token, lang)
    if not events:
        raise SystemExit("No matching events. Check the demo language.")
    print(json.dumps(events, ensure_ascii=False, indent=2))
