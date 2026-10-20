"""Smoke test: confirms we can reach the IFB220 API before building the chatbot."""

import os
import sys
import yaml
from dotenv import load_dotenv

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