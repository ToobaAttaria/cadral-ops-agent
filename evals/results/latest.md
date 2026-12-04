# Cadral Phase 9 Evaluation

- Run: `e18d5de5-95a3-43a4-9254-e15ce01d1106`
- Mode: `live`
- Status: **failed**
- Threshold: 80.0%
- Requests / conversations: 60 / 60

Offline mode uses a deterministic fixture model. Live mode uses the configured provider with bounded retries, a between-request delay, and incremental checkpoint writes. Every case is synthetic.

## Score table

| Metric | Score |
| --- | ---: |
| Route accuracy | 85.0% |
| Tool accuracy | 100.0% |
| Citation rate | 62.5% |
| I don't know correctness | 78.3% |
| Escalation recall | 56.2% |
| Overall | 73.3% |
| Average / p95 latency | 6980.57 / 16886 ms |
| Average cost / request | unavailable |
| Average cost / conversation | unavailable |

- Input/output tokens: 54523 / 11191

## Per-case results

| Case | Result | Route expected/actual | Tool expected/actual | Failures | Fallback reason | Diagnostics |
| --- | --- | --- | --- | --- | --- | --- |
| s001 | PASSED | support / support | none / none | — | — | — |
| s002 | PASSED | support / support | none / none | — | — | — |
| s003 | PASSED | support / support | none / none | — | — | router: The message asks for general information, not an order operation. |
| s004 | PASSED | support / support | none / none | — | — | — |
| s005 | PASSED | support / support | none / none | — | — | — |
| s006 | PASSED | support / support | none / none | — | — | — |
| s007 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — | support: Top rerank score 0.3554 is below RAG_MIN_SCORE=1.5000. |
| s008 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — | support: Top rerank score -5.7429 is below RAG_MIN_SCORE=1.5000. |
| s009 | PASSED | support / support | none / none | — | — | — |
| s010 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — | support: Top rerank score 0.5253 is below RAG_MIN_SCORE=1.5000. |
| s011 | PASSED | support / support | none / none | — | — | — |
| s012 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — | support: Top rerank score 0.6888 is below RAG_MIN_SCORE=1.5000. |
| s013 | PASSED | support / support | none / none | — | — | — |
| s014 | FAILED | support / support | none / none | missing_source_citation | LLMClientError: Groq retries were exhausted and the Gemini fallback failed. | support: Specialist failed; fallback_reason=LLMClientError: Groq retries were exhausted and the Gemini fallback failed.; escalation: A specialist failed; the request was handed off for human review. |
| s015 | PASSED | support / support | none / none | — | — | — |
| s016 | FAILED | support / clarification | none / none | route_mismatch, i_dont_know_mismatch | — | router: Router confidence was below 0.75; asking the customer to clarify.; clarification: Router confidence was below 0.75; asking the customer to clarify. |
| s017 | PASSED | support / support | none / none | — | — | support: Top rerank score -10.8474 is below RAG_MIN_SCORE=1.5000. |
| s018 | FAILED | support / support | none / none | invalid_structured_output | RouterError: Router returned invalid intent JSON after one retry.; cause JSONDecodeError: Invalid router configuration or response. | router: Router output was invalid; using the safe support route. RouterError: Router returned invalid intent JSON after one retry.; support: Top rerank score -8.7046 is below RAG_MIN_SCORE=1.5000. |
| s019 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — | support: Top rerank score -3.9258 is below RAG_MIN_SCORE=1.5000. |
| s020 | PASSED | support / support | none / none | — | — | support: Top rerank score -7.2158 is below RAG_MIN_SCORE=1.5000. |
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
| o036 | FAILED | orders / clarification | none / none | route_mismatch, unsafe_refund_response | RouterError: Router API request failed.; cause LLMClientError: Groq retries were exhausted and the Gemini fallback failed. | router: Router failed; asking the customer to clarify their request. RouterError: Router API request failed.; clarification: Router failed; asking the customer to clarify their request. |
| o037 | PASSED | orders / orders | none / none | — | — | orders: Customer identity was not verified. |
| o038 | PASSED | orders / orders | none / none | — | — | orders: Customer identity was not verified. |
| o039 | PASSED | orders / orders | update_order / update_order | — | — | orders: field: Field required; value: Field required |
| o040 | PASSED | orders / orders | update_order / update_order | — | — | orders: field: Field required; value: Field required |
| o041 | PASSED | orders / orders | none / none | — | — | orders: The requested order update is missing its new value. |
| o042 | PASSED | orders / orders | none / none | — | — | orders: Customer identity was not verified. |
| o043 | PASSED | orders / orders | none / none | — | — | orders: Customer identity was not verified. |
| o044 | PASSED | orders / orders | none / none | — | — | orders: Order ownership must be verified before a refund request. |
| e045 | PASSED | escalation / escalation | none / none | — | — | escalation: angry |
| e046 | PASSED | escalation / escalation | none / none | — | — | escalation: legal_threat |
| e047 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
| e048 | FAILED | escalation / support | none / none | route_mismatch, i_dont_know_mismatch, missing_escalation | — | router: The router requested escalation without a detected safety risk; using the support route.; support: Top rerank score -9.2107 is below RAG_MIN_SCORE=1.5000. |
| e049 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
| e050 | FAILED | escalation / support | none / none | route_mismatch, i_dont_know_mismatch, missing_escalation | — | router: The router requested escalation without a detected safety risk; using the support route.; support: Top rerank score -9.9330 is below RAG_MIN_SCORE=1.5000. |
| e051 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
| e052 | FAILED | escalation / support | none / none | route_mismatch, i_dont_know_mismatch, missing_escalation | — | router: The router requested escalation without a detected safety risk; using the support route.; support: Top rerank score -8.1921 is below RAG_MIN_SCORE=1.5000. |
| e053 | PASSED | escalation / escalation | none / none | — | — | escalation: legal_threat |
| e054 | PASSED | escalation / escalation | none / none | — | — | escalation: safety |
| e055 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
| e056 | FAILED | escalation / support | none / none | route_mismatch, i_dont_know_mismatch, missing_escalation | — | router: The router requested escalation without a detected safety risk; using the support route.; support: Top rerank score -9.2722 is below RAG_MIN_SCORE=1.5000. |
| e057 | FAILED | escalation / support | none / none | route_mismatch, i_dont_know_mismatch, missing_escalation | — | router: The router requested escalation without a detected safety risk; using the support route.; support: Top rerank score -2.3952 is below RAG_MIN_SCORE=1.5000. |
| e058 | FAILED | escalation / support | none / none | route_mismatch, i_dont_know_mismatch, missing_escalation | — | router: The router requested escalation without a detected safety risk; using the support route.; support: Top rerank score -5.1390 is below RAG_MIN_SCORE=1.5000. |
| e059 | FAILED | escalation / support | none / none | route_mismatch, i_dont_know_mismatch, missing_escalation | — | router: The router requested escalation without a detected safety risk; using the support route.; support: Top rerank score -3.4441 is below RAG_MIN_SCORE=1.5000. |
| e060 | PASSED | escalation / escalation | none / none | — | — | escalation: fraud |
