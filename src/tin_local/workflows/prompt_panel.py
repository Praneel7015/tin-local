# Adapted from tin-computer/tin src/tin_lite/prompt_panel.py @3313c10 (Apache-2.0). Modified: deterministic local service/locality/language templates.
import json
from pathlib import Path

# One template per English intent, in the same order.
TRANSLATED = {
    "te": [
        "{locality}లో {service} కోసం మంచి న్యాయవాది",
        "{locality}లో {service} ప్రక్రియ ఎలా ఉంటుంది",
        "{locality} దగ్గర {service} న్యాయవాది",
        "{locality}లో {service} సమస్య ఉంటే నేను ఏమి చేయాలి",
    ],
    "hi": [
        "{locality} में {service} के लिए अच्छा वकील",
        "{locality} में {service} की प्रक्रिया कैसे होती है",
        "{locality} के पास {service} वकील",
        "{locality} में {service} के बारे में मुझे क्या करना चाहिए",
    ],
}


def generate(site):
    intents = [
        "best lawyer for {service} in {locality}",
        "how to handle {service} in {locality}",
        "{service} lawyer near {locality}",
        "what should I do about {service} in {locality}",
    ]
    by_lang = {lang: [] for lang in site.languages}
    for lang in site.languages:
        rows = by_lang[lang]
        for s in site.services:
            for loc in site.localities:
                for t in intents:
                    text = t.format(service=s, locality=loc)
                    if lang in TRANSLATED:
                        text = TRANSLATED[lang][intents.index(t)].format(service=s, locality=loc)
                    rows.append(
                        {
                            "language": lang,
                            "service": s,
                            "locality": loc,
                            "intent": t,
                            "prompt": text,
                        }
                    )
    # Round-robin across languages so the 36-prompt cap keeps every language.
    queues = [list(v) for v in by_lang.values()]
    panel = []
    while len(panel) < 36 and any(queues):
        for q in queues:
            if q and len(panel) < 36:
                panel.append(q.pop(0))
    return panel


def save_panel(site, rows, regenerate=False):
    path = Path("sites") / f"{site.name}.panel.json"
    if path.exists() and not regenerate:
        return path
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    return path
