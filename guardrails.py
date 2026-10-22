"""Layered guardrails for the topic-restricted chatbot."""
import re
import unicodedata

import numpy as np

def cosine_sim(a, b):
    """Cosine similarity between two vectors:
    ~1.0 = same meaning, ~0 = unrelated."""
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def l2_score(message_vec, example_vecs):
    """Guardrail L2: the highest cosine similarity between the message and any on-topic example."""
    return max(cosine_sim(message_vec, e) for e in example_vecs)


def l2_action(score, block_below, allow_above):
    """What L2 does with a score: "refuse", "L3" (ask the classifier) or "allow"."""
    if score < block_below:
        return "refuse"
    if score > allow_above:
        return "allow"
    return "L3"


def normalise(text):
    """Make text easier to match: same characters, lowercase, no punctuation, single spaces."""
    text = unicodedata.normalize(
        "NFKC", text
    )  # e.g. fullwidth "ｉｇｎｏｒｅ" -> "ignore"
    text = "".join(
        c for c in text if unicodedata.category(c) != "Cf"
    )  # remove invisible characters
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)  # punctuation -> space
    text = re.sub(r"\s+", " ", text)  # many spaces/newlines -> one space
    return text.strip()


def check_input_rules(text, guard_cfg):
    """Guardrail L1: cheap local checks. Returns (allowed, reason)."""
    if len(text) > guard_cfg["max_input_chars"]:
        return False, "too_long"
    clean = normalise(text)
    for phrase in guard_cfg["blocked_phrases"]:
        if phrase in clean:
            return False, f"blocked_phrase: {phrase}"
    return True, "ok"


# Personal details removed before logging and before anything is sent to the API.
# CARD comes before PHONE so a card number isn't half-matched as a phone number.
PII_PATTERNS = {
    "EMAIL": r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    "CARD": r"\b(?:\d[ -]?){12,18}\d\b",
    "PHONE": r"\+\d(?:[ ().-]{0,2}\d){6,14}\b|\b0[2-478](?:[ -]?\d){8}\b",
}


def redact_pii(text):
    """Replace emails, card numbers and phone numbers (Australian local or any +country code) with labels.

    Returns (redacted_text, list_of_labels_found).
    """

    found = []
    for label, pattern in PII_PATTERNS.items():
        text, count = re.subn(pattern, f"[{label}]", text)
        if count:
            found.append(label)
    return text, found
