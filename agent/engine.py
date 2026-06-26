"""LLM engine: call DeepSeek API, parse JSON response."""

import json
import re
import logging

logger = logging.getLogger(__name__)


def _build_client(config: dict):
    """Build OpenAI client. Import is deferred so parse_response works without openai installed."""
    from openai import OpenAI

    llm_cfg = config.get("llm", {})
    return OpenAI(
        api_key=llm_cfg.get("api_key", ""),
        base_url=llm_cfg.get("base_url", "https://api.deepseek.com/v1"),
    )


def call_llm(system_prompt: str, user_prompt: str, config: dict) -> str:
    """Call DeepSeek API and return raw text response."""
    client = _build_client(config)
    llm_cfg = config.get("llm", {})
    model = llm_cfg.get("model", "deepseek-chat")
    temperature = llm_cfg.get("temperature", 0.3)

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
        timeout=30,
    )
    return resp.choices[0].message.content or ""


def parse_response(text: str) -> dict | None:
    """Extract JSON dict from LLM response.

    Handles ```json ... ``` blocks and bare JSON objects.
    Returns None if parsing fails.
    """
    m = re.search(r"```(?:json)?\s*\n?(.*?)```", text, re.DOTALL)
    if m:
        text = m.group(1).strip()

    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        logger.warning("No JSON object found in LLM response")
        return None

    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        logger.warning(f"Failed to parse JSON from LLM: {e}")
        logger.debug(f"Raw response: {text[:500]}")
        return None
