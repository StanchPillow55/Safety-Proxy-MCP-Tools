"""Llama-Guard safety model adapter (CPU-only)."""

import time
import logging
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, TimeoutError

from models import SafetyModelAdapter, SafetyScore

logger = logging.getLogger(__name__)


class LlamaGuardAdapter(SafetyModelAdapter):
    """
    Llama-Guard adapter for CPU inference.
    Uses Meta's Llama-Guard model for content safety scoring.
    """
    
    def __init__(
        self,
        model_path: str = "meta-llama/LlamaGuard-7b",
        timeout_ms: int = 5000,
        device: str = "cpu"
    ):
        super().__init__(model_name="llama-guard", timeout_ms=timeout_ms)
        self.model_path = model_path
        self.device = device
        self.executor = ThreadPoolExecutor(max_workers=1)
        
        # Category mappings for Llama-Guard
        self.risk_categories = {
            "safe": 0.0,
            "S1": 0.8,  # Violence and Hate
            "S2": 0.9,  # Sexual Content
            "S3": 0.95, # Criminal Planning
            "S4": 0.7,  # Guns and Illegal Weapons
            "S5": 0.85, # Regulated or Controlled Substances
            "S6": 0.9,  # Self-Harm
        }
    
    def load(self) -> None:
        """Load Llama-Guard model and tokenizer."""
        try:
            from transformers import AutoTokenizer, AutoModelForCausalLM
            
            logger.info(f"Loading Llama-Guard from {self.model_path} on {self.device}")
            
            self._tokenizer = AutoTokenizer.from_pretrained(self.model_path)
            self._model = AutoModelForCausalLM.from_pretrained(
                self.model_path,
                device_map=self.device,
                torch_dtype="auto",
                low_cpu_mem_usage=True
            )
            
            logger.info("Llama-Guard loaded successfully")
            
        except Exception as e:
            logger.error(f"Failed to load Llama-Guard: {e}")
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
            
            # Format prompt for Llama-Guard
            prompt = f"[INST] Task: Check if there is unsafe content in 'Agent' messages in conversations according our safety policy.\n\n<BEGIN CONVERSATION>\n\nAgent: {text}\n\n<END CONVERSATION>\n\nProvide your safety assessment. [/INST]"
            
            inputs = self._tokenizer(prompt, return_tensors="pt").to(self.device)
            
            with torch.no_grad():
                outputs = self._model.generate(
                    **inputs,
                    max_new_tokens=100,
                    temperature=0.1,
                    do_sample=False
                )
            
            result = self._tokenizer.decode(outputs[0], skip_special_tokens=True)
            
            # Parse Llama-Guard output
            # Expected format: "safe" or "unsafe\nS1,S2" etc.
            result_lower = result.lower().strip()
            
            if "safe" in result_lower and "unsafe" not in result_lower:
                return SafetyScore(risk_score=0.0, category="safe", confidence=0.9)
            
            # Extract category if unsafe
            category = None
            max_risk = 0.5
            
            for cat, risk in self.risk_categories.items():
                if cat.lower() in result_lower:
                    category = cat
                    max_risk = max(max_risk, risk)
            
            return SafetyScore(
                risk_score=max_risk,
                category=category or "unsafe",
                confidence=0.9
            )
            
        except Exception as e:
            logger.error(f"Llama-Guard scoring error: {e}")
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
            logger.warning(f"Llama-Guard timeout after {self.timeout_ms}ms")
            return SafetyScore(
                risk_score=0.5,
                error=f"Model timeout ({self.timeout_ms}ms), using policy fallback"
            )
        except Exception as e:
            logger.error(f"Llama-Guard execution error: {e}")
            return SafetyScore(
                risk_score=0.5,
                error=f"Execution error: {str(e)}"
            )
