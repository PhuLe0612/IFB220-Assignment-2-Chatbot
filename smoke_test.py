"""Smoke test: confirms we can reach the IFB220 API before building the chatbot."""

import os
import sys
import yaml
from dotenv import load_dotenv
from openai import AzureOpenAI

# Load settings from config.yaml
with open("config.yaml", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
api_cfg = cfg["api"]

# Load the API key
load_dotenv(".env", override=False)
api_key = (os.getenv("API_KEY") or "").strip()

if not api_key:
    sys.exit("Error: API Key was not found. Please add your key to .env")

print("Config loaded. Base URL:", api_cfg["base_url"])
print("Chat deployment:", api_cfg["chat_deployment"])
print("API Key found. Key's length:", len(api_key))

# Built the API client
client = AzureOpenAI(
    base_url=api_cfg["base_url"],
    api_version=api_cfg["api_version"],
    timeout=api_cfg["timeout_seconds"],
    max_retries=api_cfg["max_retries"],
    api_key = api_key
)

# --- 4. Chat test ---
raw = client.chat.completions.with_raw_response.create(
    model=api_cfg["chat_deployment"],
    messages=[
        {"role": "system", "content": "You are a helpful climbing coach."},
        {"role": "user", "content": "In one sentence, what is a crimp hold?"},
    ],
    max_tokens=80,
)
resp = raw.parse()


print("\n--- Chat test ---")
print("Replied text:",resp.choices[0].message.content)
print("Prompt:", resp.usage.prompt_tokens)
print("Completion:", resp.usage.completion_tokens)
print("Total Tokens:", resp.usage.total_tokens)
print("Request ID header:", raw.headers.get("apim-request-id"))
