# Adapted from tin-computer/tin src/tin_lite/prompt_panel.py @3313c10 (Apache-2.0). Modified: deterministic local service/locality/language templates.
import json
from pathlib import Path


def generate(site):
    intents = [
        "best lawyer for {service} in {locality}",
        "how to handle {service} in {locality}",
        "{service} lawyer near {locality}",
        "what should I do about {service} in {locality}",
    ]
    rows = []
    for lang in site.languages:
        for s in site.services:
            for loc in site.localities:
                for t in intents:
                    text = t.format(service=s, locality=loc)
                    if lang == "te":
                        text = f"{s} {loc} న్యాయవాది"
                    if lang == "hi":
                        text = f"{loc} में {s} वकील"
                    rows.append(
                        {
                            "language": lang,
                            "service": s,
                            "locality": loc,
                            "intent": t,
                            "prompt": text,
                        }
                    )
    return rows[:36]


def save_panel(site, rows, regenerate=False):
    path = Path("sites") / f"{site.name}.panel.json"
    if path.exists() and not regenerate:
        return path
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    return path
