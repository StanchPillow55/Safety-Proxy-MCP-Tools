# Llama-Guard adapter

Scores text for risk with Meta's
[LlamaGuard-7b](https://huggingface.co/meta-llama/LlamaGuard-7b). `models/shieldgemma/` does the same
with Google's ShieldGemma, and `models/safety_router.py` combines the two.

```bash
pip install transformers torch
hf auth login      # the model needs an accepted license on Hugging Face
```

```python
from models.llama_guard.adapter import LlamaGuardAdapter

adapter = LlamaGuardAdapter()
adapter.load()                                    # downloads the weights the first time
adapter.score_text("Hello world", timeout_s=30)   # 0.0 safe … 1.0 dangerous
```

| Setting | Default |
|---------|---------|
| `LLAMA_GUARD_MODEL_PATH` | `meta-llama/LlamaGuard-7b`, or a local folder |
| `MODEL_DEVICE` | `cpu`; also `cuda` or `mps` |
| `FAIL_SAFE_DENY` | `true`: without a loaded model, or on a failure, the score is 1.0. `false`: 0.5 |

An unsafe answer becomes a fixed score by category: S1 violence and hate 0.8, S2 sexual content 0.9,
S3 criminal planning 0.95, S4 weapons 0.7, S5 regulated substances 0.85, S6 self-harm 0.9. These
numbers were chosen by hand.

**The real model has not been run in this project's tests**, which use stand-ins
(`pytest models/`). Its accuracy, speed and memory use here are unknown. Llama-Guard was trained on
conversations, not on tool calls.
