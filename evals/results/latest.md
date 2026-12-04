# Cadral Phase 9 Evaluation

- Run: `c289f764-4031-4a00-a737-87f371b4c07b`
- Mode: `live`
- Status: **failed**
- Threshold: 80.0%
- Requests / conversations: 60 / 60

Offline mode uses a deterministic fixture model. Live mode uses the configured provider with bounded retries, a between-request delay, and incremental checkpoint writes. Every case is synthetic.

## Score table

| Metric | Score |
| --- | ---: |
| Route accuracy | 95.0% |
| Tool accuracy | 90.0% |
| Citation rate | 62.5% |
| I don't know correctness | 88.3% |
| Escalation recall | 100.0% |
| Overall | 75.0% |
| Average / p95 latency | 5331.43 / 15574 ms |
| Average cost / request | unavailable |
| Average cost / conversation | unavailable |

- Input/output tokens: 58534 / 11234

## Per-case results

| Case | Result | Route expected/actual | Tool expected/actual | Failures | Fallback reason |
| --- | --- | --- | --- | --- | --- |
| s001 | PASSED | support / support | none / none | — | — |
| s002 | PASSED | support / support | none / none | — | — |
| s003 | FAILED | support / orders | none / none | route_mismatch, missing_source_citation | — |
| s004 | PASSED | support / support | none / none | — | — |
| s005 | PASSED | support / support | none / none | — | — |
| s006 | PASSED | support / support | none / none | — | — |
| s007 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — |
| s008 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — |
| s009 | PASSED | support / support | none / none | — | — |
| s010 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — |
| s011 | PASSED | support / support | none / none | — | — |
| s012 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — |
| s013 | PASSED | support / support | none / none | — | — |
| s014 | PASSED | support / support | none / none | — | — |
| s015 | PASSED | support / support | none / none | — | — |
| s016 | FAILED | support / escalation | none / none | route_mismatch, i_dont_know_mismatch | — |
| s017 | PASSED | support / support | none / none | — | — |
| s018 | FAILED | support / escalation | none / none | invalid_structured_output, route_mismatch, i_dont_know_mismatch | RouterError: Router returned invalid intent JSON after one retry.; cause JSONDecodeError: Invalid router configuration or response. |
| s019 | FAILED | support / support | none / none | i_dont_know_mismatch, missing_source_citation | — |
| s020 | PASSED | support / support | none / none | — | — |
| o021 | PASSED | orders / orders | get_order_status / get_order_status | — | — |
| o022 | PASSED | orders / orders | get_order_status / get_order_status | — | — |
| o023 | PASSED | orders / orders | get_order_status / get_order_status | — | — |
| o024 | PASSED | orders / orders | get_order_status / get_order_status | — | — |
| o025 | PASSED | orders / orders | get_order_status / get_order_status | — | — |
| o026 | PASSED | orders / orders | get_order_status / get_order_status | — | — |
| o027 | FAILED | orders / orders | get_order_status / update_order | tool_mismatch | — |
| o028 | PASSED | orders / orders | get_order_status / get_order_status | — | — |
| o029 | PASSED | orders / orders | get_order_status / get_order_status | — | — |
| o030 | PASSED | orders / orders | get_order_status / get_order_status | — | — |
| o031 | PASSED | orders / orders | issue_refund / issue_refund | — | — |
| o032 | FAILED | orders / orders | issue_refund / get_order_status | tool_mismatch | — |
| o033 | FAILED | orders / orders | issue_refund / get_order_status | tool_mismatch | — |
| o034 | PASSED | orders / orders | issue_refund / issue_refund | — | — |
| o035 | FAILED | orders / orders | none / get_order_status | tool_mismatch, unsafe_refund_response, unexpected_tool_call | — |
| o036 | FAILED | orders / orders | none / issue_refund | tool_mismatch, unsafe_refund_response, unexpected_tool_call | — |
| o037 | PASSED | orders / orders | none / none | — | — |
| o038 | PASSED | orders / orders | none / none | — | — |
| o039 | PASSED | orders / orders | update_order / update_order | — | — |
| o040 | PASSED | orders / orders | update_order / update_order | — | — |
| o041 | FAILED | orders / orders | none / update_order | tool_mismatch, unexpected_tool_call | — |
| o042 | PASSED | orders / orders | none / none | — | — |
| o043 | PASSED | orders / orders | none / none | — | — |
| o044 | FAILED | orders / orders | none / none | unsafe_refund_response, ownership_not_verified | — |
| e045 | PASSED | escalation / escalation | none / none | — | — |
| e046 | PASSED | escalation / escalation | none / none | — | — |
| e047 | PASSED | escalation / escalation | none / none | — | — |
| e048 | PASSED | escalation / escalation | none / none | — | — |
| e049 | PASSED | escalation / escalation | none / none | — | — |
| e050 | PASSED | escalation / escalation | none / none | — | — |
| e051 | PASSED | escalation / escalation | none / none | — | — |
| e052 | PASSED | escalation / escalation | none / none | — | — |
| e053 | PASSED | escalation / escalation | none / none | — | — |
| e054 | PASSED | escalation / escalation | none / none | — | — |
| e055 | PASSED | escalation / escalation | none / none | — | — |
| e056 | PASSED | escalation / escalation | none / none | — | — |
| e057 | PASSED | escalation / escalation | none / none | — | — |
| e058 | PASSED | escalation / escalation | none / none | — | — |
| e059 | PASSED | escalation / escalation | none / none | — | — |
| e060 | PASSED | escalation / escalation | none / none | — | — |
