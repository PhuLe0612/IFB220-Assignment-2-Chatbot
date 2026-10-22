"""Terminal chat interface: reads input, prints replies, handles commands."""

import sys

from api_client import load_config, load_api_key, ApiClient, ApiError
from chatbot import Chatbot
from context_manager import estimate_tokens
from knowledge_base import open_store


def main():
    cfg = load_config()
    api = ApiClient(cfg, load_api_key())
    try:
        store = open_store(api, cfg["rag"])
    except ApiError as e:
        sys.exit(f"Could not build the knowledge base: {e.message}")
    try:
        bot = Chatbot(cfg, api, store)
    except ApiError as e:
        sys.exit(f"Could not start the topic check: {e.message}")

    print("(Type /quit to exit or /stats for usage.)")
    print(f"Assistant: {bot.greet()}")

    while True:
        try:
            user_text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):  # Ctrl+D or Ctrl+C
            print()
            break

        if not user_text:
            continue
        if user_text == "/quit":
            break
        if user_text == "/stats":
            print(api.totals)
            print(f"History: {len(bot.history)} messages, about {estimate_tokens(bot.history)} tokens")
            continue

        print(f"Assistant: {bot.respond(user_text)}")

    print("Bye! Session totals:", api.totals)


if __name__ == "__main__":
    main()
