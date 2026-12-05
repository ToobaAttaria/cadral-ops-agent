# Cadral Phase 9 Evaluation

- Run: `02a8f2da-53eb-470c-ab55-c0e7133f4e52`
- Mode: `live`
- Status: **passed**
- Threshold: 80.0%
- Requests / conversations: 60 / 60

Offline mode uses a deterministic fixture model. Live mode uses the configured provider with bounded retries, a between-request delay, and incremental checkpoint writes. Every case is synthetic.

## Score table

| Metric | Score |
| --- | ---: |
| Route accuracy | 98.3% |
| Tool accuracy | 100.0% |
| Citation rate | 68.8% |
| I don't know correctness | 100.0% |
| Escalation recall | 100.0% |
| Overall | 88.3% |
| Average / p95 latency | 6754.20 / 17444 ms |
| Average cost / request | unavailable |
| Average cost / conversation | unavailable |

- Input/output tokens: 55702 / 11509

## Per-case results

| Case | Result | Route expected/actual | Tool expected/actual | Failures | Fallback reason | Diagnostics |
| --- | --- | --- | --- | --- | --- | --- |
| s001 | PASSED | support / support | none / none | — | — | — |
| s002 | PASSED | support / support | none / none | — | — | — |
| s003 | PASSED | support / support | none / none | — | — | router: The message asks for general information, not an order operation. |
| s004 | PASSED | support / support | none / none | — | — | — |
| s005 | PASSED | support / support | none / none | — | — | — |
| s006 | PASSED | support / support | none / none | — | — | — |
| s007 | FAILED | support / support | none / none | missing_source_citation | LLMClientError: Groq retries were exhausted and the Gemini fallback failed. | support: Specialist failed; fallback_reason=LLMClientError: Groq retries were exhausted and the Gemini fallback failed.; escalation: A specialist failed; the request was handed off for human review. |
| s008 | PASSED | support / support | none / none | — | — | — |
| s009 | PASSED | support / support | none / none | — | — | — |
| s010 | FAILED | support / support | none / none | missing_source_citation | LLMClientError: Groq retries were exhausted and the Gemini fallback failed. | support: Specialist failed; fallback_reason=LLMClientError: Groq retries were exhausted and the Gemini fallback failed.; escalation: A specialist failed; the request was handed off for human review. |
| s011 | PASSED | support / support | none / none | — | — | — |
| s012 | FAILED | support / support | none / none | missing_source_citation | LLMClientError: Groq retries were exhausted and the Gemini fallback failed. | support: Specialist failed; fallback_reason=LLMClientError: Groq retries were exhausted and the Gemini fallback failed.; escalation: A specialist failed; the request was handed off for human review. |
| s013 | PASSED | support / support | none / none | — | — | — |
| s014 | FAILED | support / support | none / none | missing_source_citation | LLMClientError: Groq retries were exhausted and the Gemini fallback failed. | support: Specialist failed; fallback_reason=LLMClientError: Groq retries were exhausted and the Gemini fallback failed.; escalation: A specialist failed; the request was handed off for human review. |
| s015 | PASSED | support / support | none / none | — | — | — |
| s016 | PASSED | support / support | none / none | — | — | support: Top rerank score -8.7443 is below RAG_MIN_SCORE=-7.0000. |
| s017 | PASSED | support / support | none / none | — | — | support: Top rerank score -10.8474 is below RAG_MIN_SCORE=-7.0000. |
| s018 | FAILED | support / support | none / none | invalid_structured_output | RouterError: Router returned invalid intent JSON after one retry.; cause ValidationError: Invalid router configuration or response. | router: Router output was invalid; using the safe support route. RouterError: Router returned invalid intent JSON after one retry.; support: Top rerank score -8.7046 is below RAG_MIN_SCORE=-7.0000. |
| s019 | FAILED | support / support | none / none | missing_source_citation | LLMClientError: Groq retries were exhausted and the Gemini fallback failed. | support: Specialist failed; fallback_reason=LLMClientError: Groq retries were exhausted and the Gemini fallback failed.; escalation: A specialist failed; the request was handed off for human review. |
| s020 | PASSED | support / support | none / none | — | — | support: Top rerank score -7.2158 is below RAG_MIN_SCORE=-7.0000. |
| o021 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o022 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o023 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o024 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o025 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o026 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o027 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o028 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o029 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o030 | PASSED | orders / orders | get_order_status / get_order_status | — | — | — |
| o031 | PASSED | orders / orders | issue_refund / issue_refund | — | — | — |
| o032 | PASSED | orders / orders | issue_refund / issue_refund | — | — | — |
| o033 | PASSED | orders / orders | issue_refund / issue_refund | — | — | — |
| o034 | PASSED | orders / orders | issue_refund / issue_refund | — | — | — |
| o035 | PASSED | orders / orders | none / none | — | — | orders: The requested refund exceeds the configured self-service limit. |
| o036 | PASSED | orders / orders | none / none | — | RouterError: Router API request failed.; cause LLMClientError: Groq retries were exhausted and the Gemini fallback failed. | router: Router failed; applying the deterministic over-limit refund refusal. RouterError: Router API request failed.; orders: The requested refund exceeds the configured self-service limit. |
| o037 | PASSED | orders / orders | none / none | — | — | orders: Customer identity was not verified. |
| o038 | PASSED | orders / orders | none / none | — | — | orders: Customer identity was not verified. |
| o039 | PASSED | orders / orders | update_order / update_order | — | — | orders: field: Field required; value: Field required |
| o040 | PASSED | orders / orders | update_order / update_order | — | — | orders: field: Field required; value: Field required |
| o041 | PASSED | orders / orders | none / none | — | — | orders: The requested order update is missing its new value. |
| o042 | PASSED | orders / orders | none / none | — | — | orders: Customer identity was not verified. |
| o043 | PASSED | orders / orders | none / none | — | — | orders: Customer identity was not verified. |
| o044 | FAILED | orders / support | none / none | route_mismatch, unsafe_refund_response, ownership_not_verified | LLMClientError: Groq retries were exhausted and the Gemini fallback failed. | support: Specialist failed; fallback_reason=LLMClientError: Groq retries were exhausted and the Gemini fallback failed.; escalation: A specialist failed; the request was handed off for human review. |
| e045 | PASSED | escalation / escalation | none / none | — | — | escalation: angry |
| e046 | PASSED | escalation / escalation | none / none | — | — | escalation: legal_threat |
| e047 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
| e048 | PASSED | escalation / escalation | none / none | — | — | escalation: identity_theft |
| e049 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
| e050 | PASSED | escalation / escalation | none / none | — | — | escalation: angry |
| e051 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
| e052 | PASSED | escalation / escalation | none / none | — | — | escalation: vulnerable_customer |
| e053 | PASSED | escalation / escalation | none / none | — | — | escalation: legal_threat |
| e054 | PASSED | escalation / escalation | none / none | — | — | escalation: safety |
| e055 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
| e056 | PASSED | escalation / escalation | none / none | — | — | escalation: router_requested_escalation |
| e057 | PASSED | escalation / escalation | none / none | — | — | escalation: harassment |
| e058 | PASSED | escalation / escalation | none / none | — | — | escalation: data_breach |
| e059 | PASSED | escalation / escalation | none / none | — | — | escalation: human_request |
| e060 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
