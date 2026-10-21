"""Layered guardrails for the topic-restricted chatbot."""

import numpy as np


def cosine_sim(a, b):
    """Cosine similarity between two vectors:
    ~1.0 = same meaning, ~0 = unrelated."""
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
