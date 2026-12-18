# Adapted from tin-computer/tin src/tin_lite/prompt_panel.py @3313c10 (Apache-2.0). Modified: deterministic local service/locality/language templates.
import json
from pathlib import Path

# One template per English intent, in the same order.
TRANSLATED = {
    "te": [
        "{locality}లో {service} కోసం ఉత్తమ న్యాయవాది",
        "{locality}లో {service} ను ఎలా ఎదుర్కోవాలి",
        "{locality} దగ్గర {service} న్యాయవాది",
        "{locality}లో {service} సమస్య ఉంటే నేను ఏమి చేయాలి",
    ],
    "hi": [
        "{locality} में {service} के लिए सबसे अच्छा वकील",
        "{locality} में {service} को कैसे संभालें",
        "{locality} के पास {service} वकील",
        "{locality} में {service} के बारे में मुझे क्या करना चाहिए",
    ],
}


def _round_robin(queues, limit=None):
    """Take one item from each queue in turn until all are empty or limit is hit."""
    queues = [list(q) for q in queues if q]
    out = []
    while queues and (limit is None or len(out) < limit):
        for q in list(queues):
            if limit is not None and len(out) >= limit:
                break
            out.append(q.pop(0))
            if not q:
                queues.remove(q)
    return out


def generate(site, limit=36):
    intents = [
        "best lawyer for {service} in {locality}",
        "how to handle {service} in {locality}",
        "{service} lawyer near {locality}",
        "what should I do about {service} in {locality}",
    ]
    by_lang = []
    for lang in site.languages:
        per_service = []
        for s in site.services:
            rows = []
            # Rotate the starting intent per service so a capped panel still mixes intents.
            offset = len(per_service) % len(intents)
            for loc in site.localities:
                for i in range(len(intents)):
                    idx = (i + offset) % len(intents)
                    t = intents[idx]
                    text = t.format(service=s, locality=loc)
                    if lang in TRANSLATED:
                        text = TRANSLATED[lang][idx].format(service=s, locality=loc)
                    rows.append(
                        {
                            "language": lang,
                            "service": s,
                            "locality": loc,
                            "intent": t,
                            "prompt": text,
                        }
                    )
            per_service.append(rows)
        # Within a language, take one prompt per service in turn.
        by_lang.append(_round_robin(per_service))
    # Across languages, round-robin so any cap keeps every language and service.
    return _round_robin(by_lang, limit)


def save_panel(site, rows, regenerate=False):
    path = Path("sites") / f"{site.name}.panel.json"
    if path.exists() and not regenerate:
        return path
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    return path
