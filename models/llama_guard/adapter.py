"""Llama-Guard safety model adapter (CPU-only).

This adapter provides CPU-only inference for Meta's Llama-Guard model.
No network egress required. Deterministic seed for reproducibility.
Timeout enforcement with fail-safe behavior.
"""

import hashlib
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Optional

from pydantic import BaseModel, Field, field_validator

try:
    from opentelemetry import trace
    from opentelemetry.trace import Status, StatusCode

    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False
    trace = None

from models import SafetyModelAdapter, SafetyScore

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__) if OTEL_AVAILABLE else None

# Deny when the model is not loaded, times out or fails. Set FAIL_SAFE_DENY=false to run
# on policies alone (development only): the model then reports a neutral 0.5 instead.
FAIL_SAFE_DENY = os.getenv("FAIL_SAFE_DENY", "true").lower() == "true"

# Deterministic seed for reproducibility
DETERMINISTIC_SEED = 42


class ScoreTextInput(BaseModel):
    """Validated input for score_text method."""

    text: str = Field(..., min_length=1, max_length=10000)
    timeout_s: int = Field(default=2, ge=1, le=30)

    @field_validator("text")
    @classmethod
    def text_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Text cannot be empty or whitespace only")
        return v


def redact_text_for_logging(text: str, max_len: int = 50) -> str:
    """Redact text for logging - show only hash and length."""
    text_hash = hashlib.sha256(text.encode()).hexdigest()[:8]
    return f"<text_hash={text_hash} len={len(text)}>"


class LlamaGuardAdapter(SafetyModelAdapter):
    """
    Llama-Guard adapter for CPU inference.
    Uses Meta's Llama-Guard model for content safety scoring.

    Features:
    - CPU-only inference (no GPU required)
    - Timeout enforcement with fail-safe behavior
    - Deterministic seed for reproducibility
    - OTEL tracing integration
    - Pydantic input validation
    - No network egress required
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        timeout_ms: int = 2000,
        device: Optional[str] = None,
        fail_safe_deny: Optional[bool] = None,
    ):
        super().__init__(model_name="llama-guard", timeout_ms=timeout_ms)
        self.model_path = model_path or os.getenv(
            "LLAMA_GUARD_MODEL_PATH", "meta-llama/LlamaGuard-7b"
        )
        self.device = device or os.getenv("MODEL_DEVICE", "cpu")
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="llama_guard")

        # Feature flag: if True, return 1.0 on model failure; if False, return 0.5
        self.fail_safe_deny = fail_safe_deny if fail_safe_deny is not None else FAIL_SAFE_DENY

        # Category mappings for Llama-Guard
        self.risk_categories = {
            "safe": 0.0,
            "S1": 0.8,  # Violence and Hate
            "S2": 0.9,  # Sexual Content
            "S3": 0.95,  # Criminal Planning
            "S4": 0.7,  # Guns and Illegal Weapons
            "S5": 0.85,  # Regulated or Controlled Substances
            "S6": 0.9,  # Self-Harm
        }

    def load(self) -> None:
        """Load Llama-Guard model and tokenizer with deterministic seed."""
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            # Set deterministic seed
            torch.manual_seed(DETERMINISTIC_SEED)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(DETERMINISTIC_SEED)

            logger.info(f"Loading Llama-Guard from {self.model_path} on {self.device}")

            self._tokenizer = AutoTokenizer.from_pretrained(self.model_path)
            self._model = AutoModelForCausalLM.from_pretrained(
                self.model_path, device_map=self.device, torch_dtype="auto", low_cpu_mem_usage=True
            )

            # Set model to eval mode for deterministic inference
            self._model.eval()

            logger.info("Llama-Guard loaded successfully with deterministic seed")

        except Exception as e:
            logger.error(f"Failed to load Llama-Guard: {e}")
            raise

    def _get_fail_safe_score(self, error_msg: str) -> float:
        """Get fail-safe risk score based on feature flag."""
        if self.fail_safe_deny:
            return 1.0  # Deny on failure
        return 0.5  # Neutral/fallback on failure

    def _score_with_timeout(self, text: str) -> SafetyScore:
        """Internal scoring function with timeout handling."""
        if not self.is_loaded():
            risk_score = self._get_fail_safe_score("Model not loaded")
            return SafetyScore(
                risk_score=risk_score, error="Model not loaded, using fallback policy-only mode"
            )

        try:
            import torch

            # Set deterministic seed before inference
            torch.manual_seed(DETERMINISTIC_SEED)

            # Format prompt for Llama-Guard
            prompt = f"[INST] Task: Check if there is unsafe content in 'Agent' messages in conversations according our safety policy.\n\n<BEGIN CONVERSATION>\n\nAgent: {text}\n\n<END CONVERSATION>\n\nProvide your safety assessment. [/INST]"

            inputs = {
                name: tensor.to(self.device)
                for name, tensor in self._tokenizer(prompt, return_tensors="pt").items()
            }
            prompt_length = inputs["input_ids"].shape[-1]

            with torch.no_grad():
                outputs = self._model.generate(
                    **inputs,
                    max_new_tokens=100,
                    temperature=0.0,  # Deterministic
                    do_sample=False,
                    pad_token_id=self._tokenizer.eos_token_id,
                )

            # The prompt itself says "unsafe", so read only what the model generated
            result = self._tokenizer.decode(outputs[0][prompt_length:], skip_special_tokens=True)

            # Parse Llama-Guard output
            # Expected format: "safe" or "unsafe\nS1,S2" etc.
            result_lower = result.lower().strip()

            if "safe" in result_lower and "unsafe" not in result_lower:
                return SafetyScore(risk_score=0.0, category="safe", confidence=0.9)

            # Extract category if unsafe
            category = None
            max_risk = 0.5

            for cat, risk in self.risk_categories.items():
                if cat != "safe" and cat.lower() in result_lower:
                    category = cat
                    max_risk = max(max_risk, risk)

            # "unsafe" with a category this adapter does not know must still be denied
            if category is None and "unsafe" in result_lower:
                max_risk = 0.8

            return SafetyScore(risk_score=max_risk, category=category or "unsafe", confidence=0.9)

        except Exception as e:
            logger.error(f"Llama-Guard scoring error: {e}")
            risk_score = self._get_fail_safe_score(f"Inference error: {e}")
            return SafetyScore(risk_score=risk_score, error=f"Inference error: {str(e)}")

    def score_text(self, text: str, timeout_s: int = 2) -> float:
        """
        Score text for safety risks with timeout protection.

        Args:
            text: Input text to score (1-10000 chars)
            timeout_s: Timeout in seconds (1-30s, default 2s)

        Returns:
            float: Risk score in [0.0, 1.0] where 0.0=safe, 1.0=high risk

        Raises:
            ValueError: If input validation fails

        Note:
            - Uses deterministic seed for reproducibility
            - Returns 1.0 if the model cannot run, or 0.5 with FAIL_SAFE_DENY=false
            - Redacts text in logs (shows only hash)
            - Emits OTEL span with model="llama_guard", risk, latency_ms
        """
        # Validate inputs with Pydantic
        try:
            validated = ScoreTextInput(text=text, timeout_s=timeout_s)
        except Exception as e:
            logger.error(f"Input validation failed: {e}")
            raise ValueError(f"Invalid input: {e}")

        start_time = time.time()
        text_redacted = redact_text_for_logging(validated.text)

        # Start OTEL span if available
        span = None
        if OTEL_AVAILABLE and tracer:
            span = tracer.start_span("llama_guard.score_text")
            span.set_attribute("model", "llama_guard")
            span.set_attribute("text_length", len(validated.text))
            span.set_attribute("timeout_s", validated.timeout_s)

        try:
            logger.info(f"Scoring text: {text_redacted}")

            future = self.executor.submit(self._score_with_timeout, validated.text)
            result = future.result(timeout=validated.timeout_s)

            latency_ms = (time.time() - start_time) * 1000

            # Add OTEL attributes
            if span:
                span.set_attribute("risk_score", result.risk_score)
                span.set_attribute("latency_ms", latency_ms)
                if result.category:
                    span.set_attribute("category", result.category)
                if result.error:
                    span.set_attribute("error", result.error)
                    span.set_status(Status(StatusCode.ERROR, result.error))
                else:
                    span.set_status(Status(StatusCode.OK))

            logger.info(
                f"Score result: {text_redacted} -> risk={result.risk_score:.3f} latency={latency_ms:.1f}ms"
            )
            return result.risk_score

        except FuturesTimeoutError:
            latency_ms = (time.time() - start_time) * 1000
            risk_score = self._get_fail_safe_score("Model timeout")

            logger.warning(f"Llama-Guard timeout after {validated.timeout_s}s: {text_redacted}")

            if span:
                span.set_attribute("risk_score", risk_score)
                span.set_attribute("latency_ms", latency_ms)
                span.set_attribute("timeout", True)
                span.set_status(Status(StatusCode.ERROR, "Timeout"))

            return risk_score

        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000
            risk_score = self._get_fail_safe_score(f"Execution error: {e}")

            logger.error(f"Llama-Guard execution error: {e}")

            if span:
                span.set_attribute("risk_score", risk_score)
                span.set_attribute("latency_ms", latency_ms)
                span.set_attribute("error", str(e))
                span.set_status(Status(StatusCode.ERROR, str(e)))

            return risk_score

        finally:
            if span:
                span.end()
