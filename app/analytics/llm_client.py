"""Minimal DeepSeek client for explicit, JSON-only research actions."""

import json
import logging
import re
from typing import Any, Dict, Optional

import httpx

from app import config

logger = logging.getLogger(__name__)
AI_CONFIG_PATH = config.DATA_DIR / "ai_config.json"


def _read_saved_config() -> Dict[str, Any]:
    if not AI_CONFIG_PATH.exists():
        return {}
    try:
        value = json.loads(AI_CONFIG_PATH.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        logger.warning("Unable to read AI configuration file")
        return {}


def save_deepseek_config(api_key: Optional[str] = None, model: Optional[str] = None,
                         provider: Optional[str] = None) -> Dict[str, Any]:
    current = _read_saved_config()
    if api_key is not None:
        current["deepseek_api_key"] = api_key.strip()
    if model is not None and model.strip():
        current["deepseek_model"] = model.strip()[:120]
    if provider is not None:
        current["provider"] = provider if provider in {"gemini", "deepseek", "heuristic"} else "heuristic"
    AI_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    AI_CONFIG_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return current


def resolve_deepseek_key(custom_api_key: Optional[str] = None) -> str:
    saved = _read_saved_config()
    return ((custom_api_key or "").strip() or config.DEEPSEEK_API_KEY
            or str(saved.get("deepseek_api_key") or "").strip())


def deepseek_settings() -> Dict[str, Any]:
    saved = _read_saved_config()
    key = resolve_deepseek_key()
    return {
        "provider": saved.get("provider") or config.AI_PROVIDER,
        "model": str(saved.get("deepseek_model") or config.DEEPSEEK_MODEL),
        "has_key": bool(key),
        "masked_key": f"{key[:6]}...{key[-4:]}" if len(key) > 10 else ("Configured" if key else ""),
    }


def _parse_json_content(text: str) -> Optional[Dict[str, Any]]:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def generate_deepseek_json(prompt: str, api_key: Optional[str] = None, model: Optional[str] = None,
                           timeout: float = 35.0, temperature: float = 0.2) -> Optional[Dict[str, Any]]:
    """Call once; no automatic retry so one click cannot unexpectedly double usage."""
    key = resolve_deepseek_key(api_key)
    if not key:
        return None
    selected_model = (model or deepseek_settings()["model"]).strip()
    base_url = config.DEEPSEEK_BASE_URL.rstrip("/")
    payload = {
        "model": selected_model,
        "messages": [
            {"role": "system", "content": "Return one valid JSON object only. Never invent measurements or sources."},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": 1800,
        "response_format": {"type": "json_object"},
    }
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                f"{base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            )
        if response.status_code != 200:
            logger.warning("DeepSeek API returned status %s", response.status_code)
            return None
        body = response.json()
        content = body["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content)
        return _parse_json_content(content)
    except Exception as exc:
        logger.warning("DeepSeek call failed: %s", type(exc).__name__)
        return None
