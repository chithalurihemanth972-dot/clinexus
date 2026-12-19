"""Minimal Gemini REST client (generateContent with a JSON schema). Standard library only.

- The API key goes in the ``x-goog-api-key`` header, never in the URL, and is never logged.
- Request and response bodies (clinical text) are never logged.
- Model fallback: models are tried in order (primary first). A model that answers 429 is put on
  cool-down (the server's retry hint, else 60 s) and the call moves to the next model at once.
  When every model is cooling down, the client waits for the earliest one. One API key, one
  project: this is not a way around quotas, only a choice between models the project may use.
- 5xx / network errors are retried with exponential backoff on the same model.
- Every failure is raised as ``LLMError`` with a fixed code; upstream messages are not propagated.
"""

from __future__ import annotations

import json
import logging
import random
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from pydantic import SecretStr

logger = logging.getLogger(__name__)

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_COOLDOWN_S = 60.0
MAX_WAIT_S = 90.0


class LLMError(Exception):
    """code: LLM_NOT_CONFIGURED | LLM_AUTH | LLM_RATE_LIMITED | LLM_UNAVAILABLE | LLM_BAD_REQUEST |
    LLM_BLOCKED | LLM_TRUNCATED | LLM_MALFORMED_OUTPUT"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _RateLimited(Exception):
    def __init__(self, delay: float) -> None:
        self.delay = delay


class _Unavailable(Exception):
    pass


@dataclass(frozen=True)
class LLMResponse:
    data: dict
    input_tokens: int | None
    output_tokens: int | None
    model: str | None = None  # the model that actually answered


class GeminiClient:
    def __init__(self, api_key: SecretStr | None, model: str | None, *, fallback_models: tuple[str, ...] | list[str] = (),
                 timeout_seconds: float = 300, max_retries: int = 5, thinking_level: str | None = None) -> None:
        if not api_key or not api_key.get_secret_value() or not model:
            raise LLMError("LLM_NOT_CONFIGURED")
        self._key, self.model = api_key, model
        self.models = tuple(dict.fromkeys([model, *(m for m in fallback_models if m)]))
        self._timeout, self._max_retries = timeout_seconds, max_retries
        self._thinking_level = thinking_level  # e.g. "low" for speed; None = model default
        self._cooldown_until = {m: 0.0 for m in self.models}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ public
    def generate_json(self, system: str, user: str, schema: dict) -> LLMResponse:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema},
        }
        if self._thinking_level:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self._thinking_level}
        raw, used = self._call(body)
        candidates = raw.get("candidates") or []
        if not candidates:
            raise LLMError("LLM_BLOCKED")
        cand = candidates[0]
        if cand.get("finishReason") == "MAX_TOKENS":
            raise LLMError("LLM_TRUNCATED")
        if cand.get("finishReason") not in (None, "STOP"):
            raise LLMError("LLM_BLOCKED")
        text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []) if not p.get("thought"))
        try:
            data = json.loads(text)
        except ValueError:
            raise LLMError("LLM_MALFORMED_OUTPUT") from None
        if not isinstance(data, dict):
            raise LLMError("LLM_MALFORMED_OUTPUT")
        usage = raw.get("usageMetadata", {})
        return LLMResponse(data, usage.get("promptTokenCount"), usage.get("candidatesTokenCount"), used)

    # ------------------------------------------------------------------ model choice
    def _next_model(self) -> tuple[str | None, float]:
        """The first model not cooling down, else (None, seconds until the earliest becomes free)."""
        now = time.monotonic()
        with self._lock:
            for m in self.models:
                if self._cooldown_until[m] <= now:
                    return m, 0.0
            return None, min(self._cooldown_until.values()) - now

    def _cool(self, model: str, delay: float) -> None:
        with self._lock:
            self._cooldown_until[model] = max(self._cooldown_until[model], time.monotonic() + delay)

    def _call(self, body: dict) -> tuple[dict, str]:
        payload = json.dumps(body).encode("utf-8")
        # Hard bound on 429s, independent of cool-down values: a zero or missing retry hint must not spin forever.
        max_429 = (self._max_retries + 1) * len(self.models)
        rate_limited, failures = 0, 0
        while True:
            model, wait = self._next_model()
            if model is None:
                logger.warning("llm all models rate limited", extra={"wait_s": round(wait, 1)})
                time.sleep(min(MAX_WAIT_S, max(0.5, wait)))
                continue
            try:
                return self._post_once(f"{API_ROOT}/{model}:generateContent", payload), model
            except _RateLimited as e:
                rate_limited += 1
                if rate_limited >= max_429:
                    raise LLMError("LLM_RATE_LIMITED") from None
                self._cool(model, max(1.0, e.delay))
                logger.warning("llm model rate limited, switching", extra={"model": model, "cooldown_s": round(e.delay, 1)})
            except _Unavailable:
                failures += 1
                if failures > self._max_retries:
                    raise LLMError("LLM_UNAVAILABLE") from None
                delay = min(60.0, 2.0 ** failures + random.random())
                logger.warning("llm retry", extra={"model": model, "attempt": failures, "delay_s": round(delay, 1)})
                time.sleep(delay)

    def _post_once(self, url: str, payload: bytes) -> dict:
        req = urllib.request.Request(url, data=payload, method="POST", headers={
            "Content-Type": "application/json", "x-goog-api-key": self._key.get_secret_value()})
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            status, detail = e.code, (e.read() or b"").decode("utf-8", "replace") if e.fp else ""
            if status in (401, 403):
                raise LLMError("LLM_AUTH") from None
            if status == 429:
                hint = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', detail)
                raise _RateLimited(float(hint.group(1)) if hint else DEFAULT_COOLDOWN_S) from None
            if status >= 500:
                raise _Unavailable() from None
            raise LLMError("LLM_BAD_REQUEST") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            raise _Unavailable() from None
