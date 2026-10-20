"""Smoke test: confirms we can reach the IFB220 API before building the chatbot."""

import os
import sys
import yaml
import openai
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

# --- 3. Build the API client (settings come from config.yaml) ---
client = AzureOpenAI(
    base_url=api_cfg["base_url"],
    api_version=api_cfg["api_version"],
    timeout=api_cfg["timeout_seconds"],
    max_retries=api_cfg["max_retries"],
    api_key = api_key
)


def call_api(label, make_request):
    """Run one API request and turn each kind of failure into a readable message.

    make_request is a function with no arguments that performs the request
    (passed as a lambda). Returns its result, or None if the request failed.
    """
    try:
        return make_request()
    except openai.AuthenticationError:
        print(f"{label} failed: API key rejected (401). Check API_KEY.")
    except openai.NotFoundError:
        print(f"{label} failed: deployment or URL not found (404). Check config.yaml.")
    except openai.BadRequestError as e:
        # Azure's content filter blocks prompts with HTTP 400 and code "content_filter"
        if e.code == "content_filter":
            print(f"{label} blocked by Azure content filter (400).")
        else:
            print(f"{label} failed: bad request ({e.status_code}, code={e.code}).")
    except openai.RateLimitError:
        print(f"{label} failed: rate limited (429) even after retries. Try again later.")
    except openai.APITimeoutError:
        # Must come BEFORE APIConnectionError, because it is a subclass of it
        print(f"{label} failed: no reply within {api_cfg['timeout_seconds']}s (timeout).")
    except openai.APIConnectionError:
        print(f"{label} failed: could not connect. Check internet and base_url.")
    except openai.APIStatusError as e:
        # Any other HTTP error (e.g. 500) not covered above
        print(f"{label} failed: server returned HTTP {e.status_code}.")
    return None


# --- 4. Chat test ---
raw = call_api("Chat", lambda: client.chat.completions.with_raw_response.create(
    model=api_cfg["chat_deployment"],
    messages=[
        {"role": "system", "content": "You are a helpful climbing coach."},
        {"role": "user", "content": "In one sentence, what is a crimp hold?"},
    ],
    max_tokens=80,
))
if raw is not None:
    resp = raw.parse()
    print("\n--- Chat test ---")
    print("Replied text:", resp.choices[0].message.content)
    print("Prompt:", resp.usage.prompt_tokens)
    print("Completion:", resp.usage.completion_tokens)
    print("Total Tokens:", resp.usage.total_tokens)
    print("Request ID header:", raw.headers.get("apim-request-id"))

# --- 5. Embeddings test ---
emb = call_api("Embeddings", lambda: client.embeddings.create(
    model=api_cfg["embedding_deployment"],
    input="crimp grip on a sloper",
))
if emb is not None:
    vector = emb.data[0].embedding
    print("\n--- Embeddings test ---")
    print("Length of vector:", len(vector))
    print("First 5 values:", vector[:5])
    print("Tokens used:", emb.usage.total_tokens)
