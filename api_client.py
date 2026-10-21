"""Single gateway to the IFB220 API: config, key, calls, errors, usage logging."""

import os
import sys
import json
import time
import uuid
from datetime import datetime, timezone

from openai import AzureOpenAI
import yaml
from dotenv import load_dotenv
import numpy as np

def load_config(path="config.yaml"):
    """Read the YAML config file and return it as a dictionary."""
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    return cfg


def load_api_key():
    """Return the API key from the environment, with .env as a fallback.

    Exits with a helpful message if the key is missing or blank.
    """
    load_dotenv(".env", override=False)
    api_key = (os.getenv("API_KEY") or "").strip()
    if not api_key:
        sys.exit("Error: API Key was not found. Please add your key to .env")
    return api_key


class ApiClient:
    """Wraps the AzureOpenAI client. Every API call in the app goes through here."""

    def __init__(self, cfg, key):
        self.api_cfg = cfg["api"]
        self.chat_cfg = cfg["chat"]
        self.client = AzureOpenAI(
            base_url=self.api_cfg["base_url"],
            api_version=self.api_cfg["api_version"],
            timeout=self.api_cfg["timeout_seconds"],
            max_retries=self.api_cfg["max_retries"],
            api_key=key,
        )
        # --- usage logging setup ---
        log_dir = cfg["logging"]["dir"]
        os.makedirs(log_dir, exist_ok=True)  # create logs/ if it doesn't exist
        self.usage_log_path = os.path.join(log_dir, "usage.jsonl")
        self.session_id = uuid.uuid4().hex[:8]  # short random ID grouping this run's calls
        self.totals = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}

    def chat(self, messages, purpose, temperature=None, max_tokens=None):
        """Send a chat request and return the reply text.

        purpose: a label for the logs, e.g. "coach", "classifier", "summary".
        temperature / max_tokens: if None, use the defaults from config.yaml.
        """
        if temperature is None:
            temperature = self.chat_cfg["temperature"]
        if max_tokens is None:
            max_tokens = self.chat_cfg["max_tokens"]

        start = time.perf_counter()
        raw = self.client.chat.completions.with_raw_response.create(
            model=self.api_cfg["chat_deployment"],
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        latency_ms = round((time.perf_counter() - start) * 1000)
        resp = raw.parse()

        self._log_usage({
            "purpose": purpose,
            "model": self.api_cfg["chat_deployment"],
            "prompt_tokens": resp.usage.prompt_tokens,
            "completion_tokens": resp.usage.completion_tokens,
            "total_tokens": resp.usage.total_tokens,
            "latency_ms": latency_ms,
            "finish_reason": resp.choices[0].finish_reason,
            "request_id": raw.headers.get("apim-request-id"),
        })
        return resp.choices[0].message.content

    def _log_usage(self, record):
        """Append one usage record to logs/usage.jsonl and update session totals."""
        record = {
            "time": datetime.now(timezone.utc).isoformat(),
            "session": self.session_id,
            **record,
        }
        with open(self.usage_log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

        self.totals["calls"] += 1
        self.totals["prompt_tokens"] += record.get("prompt_tokens", 0)
        self.totals["completion_tokens"] += record.get("completion_tokens", 0)

    def embed(self, texts, purpose):
        """Embed a list of strings. Returns one numpy vector per text, in order."""
        start = time.perf_counter()
        raw = self.client.embeddings.with_raw_response.create(
            model=self.api_cfg["embedding_deployment"],
            input=texts,
        )
        latency_ms = round((time.perf_counter() - start) * 1000)
        resp = raw.parse()

        self._log_usage({
            "purpose": purpose,
            "model": self.api_cfg["embedding_deployment"],
            "prompt_tokens": resp.usage.prompt_tokens,
            "completion_tokens": 0,
            "total_tokens": resp.usage.total_tokens,
            "latency_ms": latency_ms,
            "count": len(texts),
            "request_id": raw.headers.get("apim-request-id"),
        })
        return [np.array(item.embedding) for item in resp.data]


if __name__ == "__main__":
    from guardrails import cosine_sim

    cfg = load_config()
    api = ApiClient(cfg, load_api_key())

    reply = api.chat(
        [{"role": "user", "content": "In one sentence, what is a sloper?"}],
        purpose="test",
    )
    print("Reply:", reply)

    crimp, sloper, lasagne = api.embed(
        ["crimp", "sloper", "lasagne recipe"], purpose="test"
    )
    print("Vector length:", len(crimp))
    print("crimp vs sloper: ", round(cosine_sim(crimp, sloper), 3))
    print("crimp vs lasagne:", round(cosine_sim(crimp, lasagne), 3))
    print("Session totals:", api.totals)
