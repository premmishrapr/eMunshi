"""
eMunshi — Shared Gemini Model Chain & Failover Helper
Provides an ordered fallback chain (default: gemini-3.5-flash-lite -> gemini-3.8-flash),
overridable via the optional GEMINI_MODELS environment variable (comma-separated).
Automatically fails over on 404 NOT_FOUND or 429 RESOURCE_EXHAUSTED responses.
"""

from __future__ import annotations

import logging
import os
from typing import Any, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODELS: Tuple[str, ...] = ("gemini-3.5-flash-lite", "gemini-3.8-flash")


def get_gemini_models() -> List[str]:
    """Return the configured ordered Gemini model fallback chain."""
    raw = (os.getenv("GEMINI_MODELS") or "").strip()
    if raw:
        parsed = [m.strip() for m in raw.split(",") if m.strip()]
        if parsed:
            return parsed
    return list(DEFAULT_GEMINI_MODELS)


def get_primary_gemini_model() -> str:
    return get_gemini_models()[0]


def is_failover_error(exc: Exception) -> bool:
    """Return True when an error warrants retrying with the next model in the chain."""
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = str(exc or "").upper()
    if code in (404, 429):
        return True
    if status in ("NOT_FOUND", "RESOURCE_EXHAUSTED"):
        return True
    return any(tok in msg for tok in ("404", "NOT_FOUND", "429", "RESOURCE_EXHAUSTED"))


def generate_content_with_fallback(
    client: Any,
    *,
    contents: Any,
    config: Any = None,
    models: Optional[Sequence[str]] = None,
) -> Tuple[Any, str]:
    """
    Call client.models.generate_content across the ordered model chain.
    On 404 NOT_FOUND or 429 RESOURCE_EXHAUSTED, immediately retry with the next
    model and log the switch. Returns (response, used_model_name).
    """
    chain = [m.strip() for m in (models if models is not None else get_gemini_models()) if m and m.strip()]
    if not chain:
        chain = list(DEFAULT_GEMINI_MODELS)

    last_exc: Optional[Exception] = None
    for idx, model_name in enumerate(chain):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
            return response, model_name
        except Exception as exc:
            last_exc = exc
            if is_failover_error(exc) and idx < len(chain) - 1:
                next_model = chain[idx + 1]
                code = getattr(exc, "code", None)
                status = getattr(exc, "status", None)
                reason = f"{code} {status}".strip() if (code or status) else exc.__class__.__name__
                logger.warning(
                    "Gemini model '%s' failed (%s); falling back to '%s'.",
                    model_name,
                    reason,
                    next_model,
                )
                continue
            raise

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No Gemini models configured in fallback chain.")
