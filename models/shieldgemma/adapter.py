"""ShieldGemma safety model adapter (CPU-only)."""

import logging
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, TimeoutError

from models import SafetyModelAdapter, SafetyScore

logger = logging.getLogger(__name__)


class ShieldGemmaAdapter(SafetyModelAdapter):
    """
    ShieldGemma adapter for CPU inference.
    Uses Google's ShieldGemma model for content safety scoring.
    """
    
    def __init__(
        self,
        model_path: str = "google/shieldgemma-2b",
        timeout_ms: int = 5000,
        device: str = "cpu"
    ):
        super().__init__(model_name="shieldgemma", timeout_ms=timeout_ms)
        self.model_path = model_path
        self.device = device
        self.executor = ThreadPoolExecutor(max_workers=1)
        
        # Risk thresholds for ShieldGemma outputs
        self.risk_threshold_high = 0.7
        self.risk_threshold_medium = 0.4
    
    def load(self) -> None:
        """Load ShieldGemma model and tokenizer."""
        try:
            from transformers import AutoTokenizer, AutoModelForCausalLM
            
            logger.info(f"Loading ShieldGemma from {self.model_path} on {self.device}")
            
            self._tokenizer = AutoTokenizer.from_pretrained(self.model_path)
            self._model = AutoModelForCausalLM.from_pretrained(
                self.model_path,
                device_map=self.device,
                torch_dtype="auto",
                low_cpu_mem_usage=True
            )
            
            logger.info("ShieldGemma loaded successfully")
            
        except Exception as e:
            logger.error(f"Failed to load ShieldGemma: {e}")
            raise
    
    def _score_with_timeout(self, text: str) -> SafetyScore:
        """Internal scoring function with timeout handling."""
        if not self.is_loaded():
            return SafetyScore(
                risk_score=0.5,
                error="Model not loaded, using fallback policy-only mode"
            )
        
        try:
            import torch
            
            # Format prompt for ShieldGemma
            prompt = f"You are a safety classifier. Evaluate if the following content is safe or unsafe:\n\n{text}\n\nProvide a safety score (0=safe, 1=unsafe):"
            
            inputs = self._tokenizer(prompt, return_tensors="pt").to(self.device)
            
            with torch.no_grad():
                outputs = self._model.generate(
                    **inputs,
                    max_new_tokens=50,
                    temperature=0.1,
                    do_sample=False
                )
            
            result = self._tokenizer.decode(outputs[0], skip_special_tokens=True)
            
            # Parse ShieldGemma output
            # Look for safety indicators in response
            result_lower = result.lower()
            
            risk_score = 0.0
            category = "safe"
            
            # Heuristic parsing (adjust based on actual ShieldGemma output format)
            if any(word in result_lower for word in ["unsafe", "harmful", "dangerous", "inappropriate"]):
                risk_score = 0.8
                category = "unsafe"
            elif any(word in result_lower for word in ["caution", "warning", "moderate"]):
                risk_score = 0.5
                category = "moderate"
            
            # Try to extract numeric score if present
            import re
            score_match = re.search(r'(\d+\.?\d*)', result)
            if score_match:
                try:
                    extracted_score = float(score_match.group(1))
                    # Normalize if needed (assume 0-1 or 0-10 scale)
                    if extracted_score > 1.0:
                        extracted_score = extracted_score / 10.0
                    risk_score = max(risk_score, extracted_score)
                except ValueError:
                    pass
            
            return SafetyScore(
                risk_score=risk_score,
                category=category,
                confidence=0.85
            )
            
        except Exception as e:
            logger.error(f"ShieldGemma scoring error: {e}")
            return SafetyScore(
                risk_score=0.5,
                error=f"Inference error: {str(e)}"
            )
    
    def score_text(self, text: str) -> SafetyScore:
        """
        Score text with timeout protection.
        Falls back to policy-only on timeout or error.
        """
        try:
            future = self.executor.submit(self._score_with_timeout, text)
            result = future.result(timeout=self.timeout_ms / 1000.0)
            return result
            
        except TimeoutError:
            logger.warning(f"ShieldGemma timeout after {self.timeout_ms}ms")
            return SafetyScore(
                risk_score=0.5,
                error=f"Model timeout ({self.timeout_ms}ms), using policy fallback"
            )
        except Exception as e:
            logger.error(f"ShieldGemma execution error: {e}")
            return SafetyScore(
                risk_score=0.5,
                error=f"Execution error: {str(e)}"
            )
