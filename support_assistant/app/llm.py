"""
Optional real-LLM path, only exercised when MOCK_LLM=0 is explicitly set.

Uses Groq's free-tier API (OpenAI-compatible /chat/completions endpoint) by
default. Any other LLM provider with a genuinely free tier can be substituted
by changing GROQ_API_URL / GROQ_MODEL / the request shape below — this whole
module is optional and does not affect the graded mock baseline.

Also implements Task 4's validation-retry logic: if the raw LLM output fails
to validate against AskResponse, retry up to 2 additional times (3 attempts
total) with a corrective instruction appended to the prompt, before giving up
and returning a clearly marked error response.
"""

import os
import json
import requests
from pydantic import ValidationError

from app.graph import AskResponse
from app.structured_prompt import CORRECTIVE_SUFFIX

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")

MAX_RETRIES = 2  


def _call_raw_llm(prompt: str) -> str:   
    if not GROQ_API_KEY:
        raise RuntimeError(
            "MOCK_LLM=0 but GROQ_API_KEY is not set. Sign up free at console.groq.com "
            "and export GROQ_API_KEY, or swap in another free-tier LLM provider in app/llm.py."
        )
    resp = requests.post(
        GROQ_API_URL,
        headers={
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": GROQ_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


def _extract_json(text: str) -> dict: 
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.replace("json\n", "", 1).replace("json\r\n", "", 1)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in LLM output.")
    return json.loads(cleaned[start : end + 1])


def call_llm_structured(prompt: str) -> AskResponse:
    current_prompt = prompt
    last_error = None

    for attempt in range(MAX_RETRIES + 1):
        try:
            raw_text = _call_raw_llm(current_prompt)
            parsed = _extract_json(raw_text)
            return AskResponse(**parsed)
        except (ValidationError, ValueError, KeyError, json.JSONDecodeError) as exc:
            last_error = str(exc)
            current_prompt = prompt + CORRECTIVE_SUFFIX.format(error=last_error)
        except requests.RequestException as exc:
            # Network/provider errors aren't schema failures — don't burn retries pointlessly,
            # fail straight to the marked error response.
            last_error = f"LLM request failed: {exc}"
            break

    return AskResponse(
        answer=f"[ERROR] Real-LLM call failed validation after {MAX_RETRIES + 1} attempts: {last_error}",
        sources=[],
        confidence=0.0,
    )
