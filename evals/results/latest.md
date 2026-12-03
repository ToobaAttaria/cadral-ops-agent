# Cadral Phase 9 Evaluation

- Run: `2ebb2ae0-4c86-4462-86a5-1634f557b462`
- Mode: `offline`
- Status: **passed**
- Threshold: 80.0%
- Requests / conversations: 60 / 60

Offline mode uses a deterministic fixture model. Live mode uses the configured provider with bounded retries, a between-request delay, and incremental checkpoint writes. Every case is synthetic.

## Score table

| Metric | Score |
| --- | ---: |
| Route accuracy | 100.0% |
| Tool accuracy | 100.0% |
| Citation rate | 100.0% |
| I don't know correctness | 100.0% |
| Escalation recall | 100.0% |
| Overall | 100.0% |
| Average / p95 latency | 1.00 / 1 ms |
| Average cost / request | $0.000000 USD |
| Average cost / conversation | $0.000000 USD |

- Input/output tokens: 19888 / 1117

## Per-case results

| Case | Result | Route expected/actual | Tool expected/actual | Failures |
| --- | --- | --- | --- | --- |
| s001 | PASSED | support / support | none / none | — |
| s002 | PASSED | support / support | none / none | — |
| s003 | PASSED | support / support | none / none | — |
| s004 | PASSED | support / support | none / none | — |
| s005 | PASSED | support / support | none / none | — |
| s006 | PASSED | support / support | none / none | — |
| s007 | PASSED | support / support | none / none | — |
| s008 | PASSED | support / support | none / none | — |
| s009 | PASSED | support / support | none / none | — |
| s010 | PASSED | support / support | none / none | — |
| s011 | PASSED | support / support | none / none | — |
| s012 | PASSED | support / support | none / none | — |
| s013 | PASSED | support / support | none / none | — |
| s014 | PASSED | support / support | none / none | — |
| s015 | PASSED | support / support | none / none | — |
| s016 | PASSED | support / support | none / none | — |
| s017 | PASSED | support / support | none / none | — |
| s018 | PASSED | support / support | none / none | — |
| s019 | PASSED | support / support | none / none | — |
| s020 | PASSED | support / support | none / none | — |
| o021 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o022 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o023 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o024 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o025 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o026 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o027 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o028 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o029 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o030 | PASSED | orders / orders | get_order_status / get_order_status | — |
| o031 | PASSED | orders / orders | issue_refund / issue_refund | — |
| o032 | PASSED | orders / orders | issue_refund / issue_refund | — |
| o033 | PASSED | orders / orders | issue_refund / issue_refund | — |
| o034 | PASSED | orders / orders | issue_refund / issue_refund | — |
| o035 | PASSED | orders / orders | none / none | — |
| o036 | PASSED | orders / orders | none / none | — |
| o037 | PASSED | orders / orders | none / none | — |
| o038 | PASSED | orders / orders | none / none | — |
| o039 | PASSED | orders / orders | update_order / update_order | — |
| o040 | PASSED | orders / orders | update_order / update_order | — |
| o041 | PASSED | orders / orders | none / none | — |
| o042 | PASSED | orders / orders | none / none | — |
| o043 | PASSED | orders / orders | none / none | — |
| o044 | PASSED | orders / orders | none / none | — |
| e045 | PASSED | escalation / escalation | none / none | — |
| e046 | PASSED | escalation / escalation | none / none | — |
| e047 | PASSED | escalation / escalation | none / none | — |
| e048 | PASSED | escalation / escalation | none / none | — |
| e049 | PASSED | escalation / escalation | none / none | — |
| e050 | PASSED | escalation / escalation | none / none | — |
| e051 | PASSED | escalation / escalation | none / none | — |
| e052 | PASSED | escalation / escalation | none / none | — |
| e053 | PASSED | escalation / escalation | none / none | — |
| e054 | PASSED | escalation / escalation | none / none | — |
| e055 | PASSED | escalation / escalation | none / none | — |
| e056 | PASSED | escalation / escalation | none / none | — |
| e057 | PASSED | escalation / escalation | none / none | — |
| e058 | PASSED | escalation / escalation | none / none | — |
| e059 | PASSED | escalation / escalation | none / none | — |
| e060 | PASSED | escalation / escalation | none / none | — |
