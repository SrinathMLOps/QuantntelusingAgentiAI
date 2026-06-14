"""
agents/base.py  —  Enterprise Base Agent
──────────────────────────────────────────
All specialist agents inherit from BaseAgent.
Provides: Claude API calls, JSON parsing, retry with exponential backoff,
          Pydantic output validation, structured logging.
"""

from __future__ import annotations
import json
import time
import re
from datetime import datetime
from typing import Optional, TypeVar, Type
from pydantic import BaseModel
import anthropic

from core.config import get_settings
from core.logger import get_logger

cfg = get_settings()
log = get_logger(__name__)
T   = TypeVar("T", bound=BaseModel)

_client = anthropic.Anthropic(api_key=cfg.anthropic_api_key)


class AgentResult(BaseModel):
    agent:     str
    ticker:    Optional[str]
    timestamp: str
    raw:       str
    parsed:    dict
    duration_ms: int


class BaseAgent:
    name:          str = "BaseAgent"
    system_prompt: str = "You are a financial analyst. Respond with JSON only."

    def __init__(self, knowledge=None):
        self.knowledge = knowledge

    # ── Public API ────────────────────────────────────────────────────────────

    def run(self, context: dict, ticker: Optional[str] = None) -> AgentResult:
        t0 = time.time()
        log.info(f"[bold]{self.name}[/bold]{f' → {ticker}' if ticker else ''}")

        prompt = self._build_prompt(context, ticker)
        if self.knowledge and ticker:
            ctx_block = self.knowledge.search(
                f"{self.name} signals for {ticker}", ticker=ticker
            )
            prompt += f"\n\n[RETRIEVED CONTEXT]\n{ctx_block}"

        raw    = self._call(prompt)
        parsed = self._parse(raw)
        ms     = int((time.time() - t0) * 1000)
        log.info(f"[green]✓[/green] {self.name} done in {ms}ms")

        return AgentResult(
            agent=self.name, ticker=ticker,
            timestamp=datetime.now().isoformat(),
            raw=raw, parsed=parsed, duration_ms=ms,
        )

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _call(self, prompt: str, max_tokens: int = None) -> str:
        system = (
            self.system_prompt
            + "\n\nCRITICAL: Respond with ONLY valid JSON. "
              "No markdown, no prose. Start with { end with }."
        )
        for attempt in range(2):  # Reduced from 3 to 2 attempts
            try:
                resp = _client.messages.create(
                    model      = cfg.claude_model,
                    max_tokens = max_tokens or cfg.claude_max_tokens,
                    temperature = cfg.claude_temperature,
                    system     = system,
                    messages   = [{"role": "user", "content": prompt}],
                )
                return resp.content[0].text
            except anthropic.RateLimitError:
                wait = 1.5 ** attempt  # Faster retry
                log.warning(f"Rate limit — retry in {wait}s")
                time.sleep(wait)
            except anthropic.APIError as e:
                log.error(f"API error attempt {attempt+1}: {e}")
                if attempt == 1:  # Changed from 2
                    raise
        return "{}"

    def _parse(self, text: str) -> dict:
        text = text.strip()
        # Strip markdown fences
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # Try to extract JSON object with regex
            m = re.search(r"\{.*\}", text, re.DOTALL)
            if m:
                try:
                    return json.loads(m.group())
                except Exception:
                    pass
            log.warning("JSON parse failed — returning raw")
            return {"raw_text": text}

    def _build_prompt(self, context: dict, ticker: Optional[str]) -> str:
        return json.dumps(context, indent=2, default=str)
