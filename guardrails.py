"""Layered guardrails for the topic-restricted chatbot."""
import re
import unicodedata

import numpy as np

def cosine_sim(a, b):
    """Cosine similarity between two vectors:
    ~1.0 = same meaning, ~0 = unrelated."""
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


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
