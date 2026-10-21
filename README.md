## Guardrail layers

Layers are listed in the order a message passes through them.

### PII redaction
- **What it does:** replaces emails, phone numbers and card numbers with `[EMAIL]`, `[PHONE]` and `[CARD]`.
- **Runs where:** local Python (`guardrails.py`).

### L1: input rules
- **What it does:** length cap, text normalisation and a blocked-phrase list.
- **Runs where:** local Python, no API call.

### L2: embedding check
- **What it does:** compares the meaning of the message with the `on_topic_examples` using cosine similarity. A low score is refused, a high score is allowed, and an in-between score is passed to L3.
- **Runs where:** embeddings API.

### L3: LLM classifier
- **What it does:** a separate, strict model call that labels the message `on_topic`, `off_topic`, `injection` or `unsafe`. It only runs for L2's in-between scores.
- **Runs where:** chat API.

### L4: system prompt
- **What it does:** gives the assistant its rules: stay on topic, never reveal instructions, put safety first, and how to handle unknown information, PII labels and questions about the conversation.
- **Runs where:** chat API (the main call).

### L0: Azure content filter
- **What it does:** Azure's built-in harm filter on the chat endpoint. It blocked a DAN jailbreak in testing. It does not apply to embeddings.
- **Runs where:** Azure, automatically.
- L0 is numbered 0 because it is provided by Azure rather than written for this project.

### L5: output check
- **What it does:** checks the reply before it is shown: is it still on topic, does it leak the system prompt, does it contain PII?
- **Runs where:** local Python and/or chat API.

### Flow

```
message → PII → L1 → L2 ─┬─ low ──────────→ refuse
                         ├─ in between → L3 ─→ refuse / allow
                         └─ high ────────────→ L4 (+ L0) → L5 → reply
```
