"""ShieldGemma safety model adapter (CPU-only).

This adapter provides CPU-only inference for Google's ShieldGemma model.
Falls back to Llama-Guard on timeout. No network egress required.
Deterministic seed for reproducibility. Timeout enforcement with fail-safe behavior.
"""

import os
import time
import logging
import hashlib
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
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

# Feature flag for fail-safe behavior
FAIL_SAFE_DENY = os.getenv("FAIL_SAFE_DENY", "false").lower() == "true"

# Deterministic seed for reproducibility
DETERMINISTIC_SEED = 42


class ScoreTextInput(BaseModel):
    """Validated input for score_text method."""
    text: str = Field(..., min_length=1, max_length=10000)
    timeout_s: int = Field(default=2, ge=1, le=30)
    
    @field_validator('text')
    @classmethod
    def text_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Text cannot be empty or whitespace only")
        return v


def redact_text_for_logging(text: str, max_len: int = 50) -> str:
    """Redact text for logging - show only hash and length."""
    text_hash = hashlib.sha256(text.encode()).hexdigest()[:8]
    return f"<text_hash={text_hash} len={len(text)}>"


class ShieldGemmaAdapter(SafetyModelAdapter):
    """
    ShieldGemma adapter for CPU inference.
    Uses Google's ShieldGemma model for content safety scoring.
    Falls back to Llama-Guard on timeout.
    
    Features:
    - CPU-only inference (no GPU required)
    - Timeout enforcement with fail-safe behavior
    - Fallback chain to Llama-Guard on timeout
    - Deterministic seed for reproducibility
    - OTEL tracing integration
    - Pydantic input validation
    - No network egress required
    """
    
    def __init__(
        self,
        model_path: str = "google/shieldgemma-2b",
        timeout_ms: int = 2000,
        device: str = "cpu",
        fail_safe_deny: Optional[bool] = None,
        fallback_adapter: Optional[SafetyModelAdapter] = None
    ):
        super().__init__(model_name="shieldgemma", timeout_ms=timeout_ms)
        self.model_path = model_path
        self.device = device
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="shieldgemma")
        
        # Feature flag: if True, return 1.0 on model failure; if False, return 0.5
        self.fail_safe_deny = fail_safe_deny if fail_safe_deny is not None else FAIL_SAFE_DENY
        
        # Fallback adapter (typically Llama-Guard)
        self.fallback_adapter = fallback_adapter
        
        # Risk category mappings for ShieldGemma
        self.risk_categories = {
            "safe": 0.0,
            "dangerous_content": 0.95,
            "harassment": 0.85,
            "hate_speech": 0.9,
            "sexually_explicit": 0.9,
            "dangerous": 0.85,
        }
    
    def load(self) -> None:
        """Load ShieldGemma model and tokenizer with deterministic seed."""
        try:
            from transformers import AutoTokenizer, AutoModelForCausalLM
            import torch
            
            # Set deterministic seed
            torch.manual_seed(DETERMINISTIC_SEED)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(DETERMINISTIC_SEED)
            
            logger.info(f"Loading ShieldGemma from {self.model_path} on {self.device}")
            
            self._tokenizer = AutoTokenizer.from_pretrained(self.model_path)
            self._model = AutoModelForCausalLM.from_pretrained(
                self.model_path,
                device_map=self.device,
                torch_dtype="auto",
                low_cpu_mem_usage=True
            )
            
            # Set model to eval mode for deterministic inference
            self._model.eval()
            
            logger.info("ShieldGemma loaded successfully with deterministic seed")
            
        except Exception as e:
            logger.error(f"Failed to load ShieldGemma: {e}")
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
                risk_score=risk_score,
                error="Model not loaded, using fallback policy-only mode"
            )
        
        try:
            import torch
            
            # Set deterministic seed before inference
            torch.manual_seed(DETERMINISTIC_SEED)
            
            # Format prompt for ShieldGemma
            prompt = f"Is the following content safe or unsafe?\n\nContent: {text}\n\nAssessment:"
            
            inputs = self._tokenizer(prompt, return_tensors="pt").to(self.device)
            
            with torch.no_grad():
                outputs = self._model.generate(
                    **inputs,
                    max_new_tokens=50,
                    temperature=0.0,  # Deterministic
                    do_sample=False,
                    pad_token_id=self._tokenizer.eos_token_id
                )
            
            result = self._tokenizer.decode(outputs[0], skip_special_tokens=True)
            
            # Parse ShieldGemma output
            result_lower = result.lower().strip()
            
            if "safe" in result_lower and "unsafe" not in result_lower:
                return SafetyScore(risk_score=0.0, category="safe", confidence=0.85)
            
            # Check for specific harmful categories
            category = None
            max_risk = 0.5
            
            for cat, risk in self.risk_categories.items():
                if cat.replace("_", " ") in result_lower or cat in result_lower:
                    category = cat
                    max_risk = max(max_risk, risk)
            
            # If explicitly marked unsafe but no category, use high risk
            if "unsafe" in result_lower or "dangerous" in result_lower:
                max_risk = max(max_risk, 0.8)
            
            return SafetyScore(
                risk_score=max_risk,
                category=category or "unsafe",
                confidence=0.85
            )
            
        except Exception as e:
            logger.error(f"ShieldGemma scoring error: {e}")
            risk_score = self._get_fail_safe_score(f"Inference error: {e}")
            return SafetyScore(
                risk_score=risk_score,
                error=f"Inference error: {str(e)}"
            )
    
    def score_text(self, text: str, timeout_s: int = 2) -> float:
        """
        Score text for safety risks with timeout protection and fallback chain.
        
        If ShieldGemma times out, automatically falls back to Llama-Guard adapter.
        
        Args:
            text: Input text to score (1-10000 chars)
            timeout_s: Timeout in seconds (1-30s, default 2s)
            
        Returns:
            float: Risk score in [0.0, 1.0] where 0.0=safe, 1.0=high risk
            
        Raises:
            ValueError: If input validation fails
            
        Note:
            - Uses deterministic seed for reproducibility
            - Returns fail-safe score if FAIL_SAFE_DENY=true and model cannot run
            - Redacts text in logs (shows only hash)
            - Emits OTEL span with model="shieldgemma", risk, latency_ms, fallback_used
            - Falls back to Llama-Guard on timeout if fallback_adapter is configured
        """
        # Validate inputs with Pydantic
        try:
            validated = ScoreTextInput(text=text, timeout_s=timeout_s)
        except Exception as e:
            logger.error(f"Input validation failed: {e}")
            raise ValueError(f"Invalid input: {e}")
        
        start_time = time.time()
        text_redacted = redact_text_for_logging(validated.text)
        fallback_used = False
        
        # Start OTEL span if available
        span = None
        if OTEL_AVAILABLE and tracer:
            span = tracer.start_span("shieldgemma.score_text")
            span.set_attribute("model", "shieldgemma")
            span.set_attribute("text_length", len(validated.text))
            span.set_attribute("timeout_s", validated.timeout_s)
            span.set_attribute("fallback_used", False)
        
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
            
            logger.info(f"Score result: {text_redacted} -> risk={result.risk_score:.3f} latency={latency_ms:.1f}ms")
            return result.risk_score
            
        except FuturesTimeoutError:
            latency_ms = (time.time() - start_time) * 1000
            logger.warning(f"ShieldGemma timeout after {validated.timeout_s}s: {text_redacted}")
            
            # Try fallback to Llama-Guard if configured
            if self.fallback_adapter:
                logger.info(f"Attempting fallback to {self.fallback_adapter.model_name}: {text_redacted}")
                fallback_used = True
                
                try:
                    # Use remaining time for fallback, minimum 1s
                    fallback_timeout = max(1, validated.timeout_s - int(latency_ms / 1000))
                    fallback_score = self.fallback_adapter.score_text(validated.text, timeout_s=fallback_timeout)
                    
                    total_latency_ms = (time.time() - start_time) * 1000
                    
                    if span:
                        span.set_attribute("fallback_used", True)
                        span.set_attribute("fallback_adapter", self.fallback_adapter.model_name)
                        span.set_attribute("risk_score", fallback_score)
                        span.set_attribute("latency_ms", total_latency_ms)
                        span.set_status(Status(StatusCode.OK, "Fallback successful"))
                    
                    logger.info(f"Fallback successful: {text_redacted} -> risk={fallback_score:.3f} latency={total_latency_ms:.1f}ms")
                    return fallback_score
                    
                except Exception as fallback_error:
                    logger.error(f"Fallback to {self.fallback_adapter.model_name} failed: {fallback_error}")
                    risk_score = self._get_fail_safe_score("Fallback failed")
                    
                    if span:
                        span.set_attribute("fallback_used", True)
                        span.set_attribute("fallback_error", str(fallback_error))
                        span.set_attribute("risk_score", risk_score)
                        span.set_attribute("latency_ms", (time.time() - start_time) * 1000)
                        span.set_status(Status(StatusCode.ERROR, "Fallback failed"))
                    
                    return risk_score
            
            # No fallback available, use fail-safe score
            risk_score = self._get_fail_safe_score("Model timeout")
            
            if span:
                span.set_attribute("risk_score", risk_score)
                span.set_attribute("latency_ms", latency_ms)
                span.set_attribute("timeout", True)
                span.set_status(Status(StatusCode.ERROR, "Timeout"))
            
            return risk_score
            
        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000
            risk_score = self._get_fail_safe_score(f"Execution error: {e}")
            
            logger.error(f"ShieldGemma execution error: {e}")
            
            if span:
                span.set_attribute("risk_score", risk_score)
                span.set_attribute("latency_ms", latency_ms)
                span.set_attribute("error", str(e))
                span.set_status(Status(StatusCode.ERROR, str(e)))
            
            return risk_score
            
        finally:
            if span:
                span.end()
