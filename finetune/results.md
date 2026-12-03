# Fine-Tuning and Model Benchmark Results

| Model | Accuracy | Average latency | Cost per 1,000 requests | Size |
|---|---:|---:|---:|---|
| openai/gpt-oss-20b | 87.9% | 1511.7 ms | $0.000000 | Hosted API (size not disclosed) |
| Qwen2.5-1.5B-Instruct (base) | 72.1% | 148.7 ms | $0.000000 | 1.5B parameters, 4-bit |
| Qwen2.5-1.5B-Instruct + LoRA | 98.6% | 196.2 ms | $0.000000 | 1.5B parameters, 4-bit + LoRA adapter |

## When to use the fine-tuned model vs RAG vs a large API model

- **Fine-tuned classifier:** use for bounded intent routing when its held-out accuracy, latency, and cost are acceptable. It must not create factual answers or authorize order actions.
- **RAG:** use for company policies and product facts; retrieve approved sources and cite them. Return “I don't know” when evidence is insufficient.
- **Large API model:** use when language understanding or synthesis exceeds the classifier's scope, or as a monitored fallback. Keep tool execution behind server-side validation.

API cost uses the free-tier $0 default. Set the documented price environment variables in `finetune/benchmark_api.py` for paid-equivalent estimates.
