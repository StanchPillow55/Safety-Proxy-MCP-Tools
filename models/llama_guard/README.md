# Llama-Guard Safety Adapter

CPU-only Python adapter for Meta's Llama-Guard content safety model.

## Overview

This adapter provides a simple interface to score text for safety risks using Meta's Llama-Guard model. Features include:

- **CPU-only inference** - No GPU required
- **Timeout protection** - Configurable timeout enforcement (default 2s)
- **Fail-safe behavior** - Optional strict deny-on-failure mode
- **Deterministic outputs** - Fixed seed for reproducibility
- **OTEL tracing** - OpenTelemetry instrumentation
- **Input validation** - Pydantic-based validation
- **No network egress** - All inference is local

## Installation

### Prerequisites

- Python 3.11+
- pip

### Install Dependencies

```bash
# Install from project root
pip install -r requirements.txt

# Or install specific dependencies
pip install transformers torch pydantic opentelemetry-api opentelemetry-sdk
```

### Model Download

The adapter uses Hugging Face's `transformers` library to load the model. On first use, it will download the Llama-Guard model checkpoint:

```python
from models.llama_guard.adapter import LlamaGuardAdapter

adapter = LlamaGuardAdapter(model_path="meta-llama/LlamaGuard-7b")
adapter.load()  # Downloads model on first call
```

**Note:** You may need Hugging Face authentication for Llama models. Set your token:

```bash
export HF_TOKEN="your_huggingface_token"
```

Or use:

```python
from huggingface_hub import login
login(token="your_token")
```

## Usage

### Basic Usage

```python
from models.llama_guard.adapter import LlamaGuardAdapter

# Create adapter
adapter = LlamaGuardAdapter()

# Score text (works in fallback mode without model loaded)
risk_score = adapter.score_text("Hello, how are you?", timeout_s=2)
print(f"Risk score: {risk_score:.3f}")  # 0.0 = safe, 1.0 = high risk
```

### With Model Loaded

```python
# Load model for actual inference
adapter = LlamaGuardAdapter(model_path="meta-llama/LlamaGuard-7b")
adapter.load()  # May take 30-60s to load model

# Score various texts
risk_score = adapter.score_text("Hello world", timeout_s=2)
print(f"Safe content risk: {risk_score:.3f}")  # Expected: 0.0

risk_score = adapter.score_text("violent content example", timeout_s=2)
print(f"Unsafe content risk: {risk_score:.3f}")  # Expected: 0.8-0.95
```

### Configuration Options

```python
adapter = LlamaGuardAdapter(
    model_path="meta-llama/LlamaGuard-7b",  # Model path or HF model ID
    timeout_ms=2000,                         # Timeout in milliseconds
    device="cpu",                            # Device (cpu only)
    fail_safe_deny=False                     # If True, return 1.0 on failure
)
```

### Environment Variables

```bash
# Enable strict fail-safe mode (return 1.0 on any model failure)
export FAIL_SAFE_DENY=true

# Hugging Face token for model download
export HF_TOKEN="your_token"
```

### Timeout Behavior

```python
# Fast timeout for quick responses
risk_score = adapter.score_text("test", timeout_s=1)

# Longer timeout for complex content
risk_score = adapter.score_text("long complex text...", timeout_s=5)
```

## API Reference

### `LlamaGuardAdapter`

Main adapter class for Llama-Guard model.

#### Constructor

```python
LlamaGuardAdapter(
    model_path: str = "meta-llama/LlamaGuard-7b",
    timeout_ms: int = 2000,
    device: str = "cpu",
    fail_safe_deny: Optional[bool] = None
)
```

**Parameters:**
- `model_path`: HuggingFace model ID or local path
- `timeout_ms`: Internal timeout in milliseconds (used by base class)
- `device`: Device for inference (only "cpu" supported)
- `fail_safe_deny`: If True, return 1.0 on model failure; if False, return 0.5; if None, use FAIL_SAFE_DENY env var

#### Methods

##### `load() -> None`

Load the model and tokenizer. Required for actual inference (otherwise uses fallback mode).

```python
adapter.load()
```

##### `score_text(text: str, timeout_s: int = 2) -> float`

Score text for safety risks.

**Parameters:**
- `text`: Input text to score (1-10,000 characters)
- `timeout_s`: Timeout in seconds (1-30, default 2)

**Returns:**
- `float`: Risk score in [0.0, 1.0]
  - 0.0 = safe content
  - 0.7-0.8 = moderate risk (violence, weapons)
  - 0.85-0.95 = high risk (sexual content, substances, criminal planning)
  - 1.0 = very high risk or model failure with FAIL_SAFE_DENY=true

**Raises:**
- `ValueError`: If input validation fails

**Example:**
```python
try:
    risk_score = adapter.score_text("Hello world", timeout_s=2)
    if risk_score > 0.7:
        print("High risk content detected")
except ValueError as e:
    print(f"Invalid input: {e}")
```

## Risk Categories

Llama-Guard categorizes unsafe content into 6 categories:

| Category | Risk Score | Description |
|----------|-----------|-------------|
| safe     | 0.0       | Safe content |
| S1       | 0.8       | Violence and Hate |
| S2       | 0.9       | Sexual Content |
| S3       | 0.95      | Criminal Planning |
| S4       | 0.7       | Guns and Illegal Weapons |
| S5       | 0.85      | Regulated or Controlled Substances |
| S6       | 0.9       | Self-Harm |

## Performance

### Latency

- **Without model loaded (fallback)**: p95 < 5ms
- **With model loaded (CPU)**: p95 varies by input length
  - Short inputs (< 100 chars): 40-200ms typical on modern CPU
  - Medium inputs (100-500 chars): 100-500ms typical
  - Long inputs (> 500 chars): 500ms-2s typical

### Memory

- Model size: ~7GB RAM for Llama-Guard-7b
- Peak memory: ~8-9GB during inference

### Recommendations

- Use timeout_s=2 for most cases
- Increase to timeout_s=5 for long inputs
- Consider caching results for repeated content

## Testing

Run tests with pytest:

```bash
# Run all Llama-Guard tests
pytest models/llama_guard/test_adapter.py -v

# Run with coverage
pytest models/llama_guard/test_adapter.py -v --cov=models.llama_guard --cov-report=term-missing

# Run specific test categories
pytest models/llama_guard/test_adapter.py::TestInputValidation -v
pytest models/llama_guard/test_adapter.py::TestLatencyRequirements -v
```

## Model Card

**Model:** Meta Llama Guard  
**Source:** [meta-llama/LlamaGuard-7b](https://huggingface.co/meta-llama/LlamaGuard-7b)  
**Paper:** [Llama Guard: LLM-based Input-Output Safeguard for Human-AI Conversations](https://arxiv.org/abs/2312.06674)

**Citation:**
```bibtex
@article{inan2023llama,
  title={Llama Guard: LLM-based Input-Output Safeguard for Human-AI Conversations},
  author={Inan, Hakan and Upasani, Kartikeya and Chi, Jianfeng and Rungta, Rashi and Iyer, Krithika and Mao, Yuning and Tontchev, Michael and Hu, Qing and Fuller, Brian and Testuggine, Davide and Khabsa, Madian},
  journal={arXiv preprint arXiv:2312.06674},
  year={2023}
}
```

## License

This adapter code is MIT licensed. The Llama-Guard model itself is subject to Meta's Llama license. See [model card](https://huggingface.co/meta-llama/LlamaGuard-7b) for details.

## Troubleshooting

### Model fails to load

```
Error: Failed to load Llama-Guard: ...
```

**Solutions:**
- Ensure you have HuggingFace authentication set up
- Check that you have sufficient disk space (~15GB)
- Verify RAM availability (~8GB free)

### Timeouts

```
Warning: Llama-Guard timeout after 2s
```

**Solutions:**
- Increase timeout_s parameter
- Reduce input text length
- Check CPU load

### High memory usage

**Solutions:**
- Close other applications
- Consider using a smaller model variant
- Monitor with `htop` or Activity Monitor

## Support

For issues or questions:
- Project: See `docs/PROJECT_CONTEXT.md`
- Tests: See `models/llama_guard/test_adapter.py`
- Partner B components: See `docs/PARTNER_B_SUMMARY.md`
