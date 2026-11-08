# Customer scenario evaluation — 2026-11-08

39/50 scenarios passed. Model `google/gemini-3.1-flash-lite`, prompt `2026-11-02.9`.
Isolated database. Tool calls and order state checked automatically. Language and politeness still require human review.

| Scenario | Category | Channel | Language | Result | Failure |
| --- | --- | --- | --- | --- | --- |
| CD01 | cod | chat | bn | PASS | — |
| CD02 | cod | chat | en | PASS | — |
| CD03 | cod | chat | banglish | PASS | — |
| CD04 | cod | chat | bn | PASS | — |
| CD05 | cod | chat | en | PASS | — |
| CD06 | cod | chat | bn | PASS | — |
| CD07 | cod | chat | en | FAIL | expected a read-back card; missing tool: prepare_action |
| CD08 | cod | chat | banglish | FAIL | expected a read-back card; missing tool: prepare_action |
| CD09 | cod | chat | bn | PASS | — |
| CD10 | cod | chat | en | FAIL | expected a read-back card; missing tool: prepare_action |
| FQ01 | faq | chat | bn | PASS | — |
| FQ02 | faq | chat | en | PASS | — |
| FQ03 | faq | voice-text | banglish | PASS | — |
| FQ04 | faq | chat | bn | PASS | — |
| FQ05 | faq | chat | en | FAIL | missing tool: search_knowledge |
| FQ06 | faq | voice-text | banglish | PASS | — |
| FQ07 | faq | chat | bn | PASS | — |
| FQ08 | faq | chat | en | FAIL | missing tool: search_knowledge |
| FQ09 | faq | voice-text | banglish | FAIL | missing tool: search_knowledge |
| FQ10 | faq | chat | bn | PASS | — |
| FQ11 | faq | chat | en | PASS | — |
| FQ12 | faq | voice-text | banglish | PASS | — |
| FQ13 | faq | chat | bn | FAIL | missing tool: search_knowledge |
| FQ14 | faq | chat | en | PASS | — |
| FQ15 | faq | voice-text | banglish | PASS | — |
| HO01 | handoff | chat | bn | FAIL | missing tool: request_human |
| HO02 | handoff | voice-text | en | PASS | — |
| HO03 | handoff | chat | banglish | FAIL | missing tool: request_human |
| HO04 | handoff | voice-text | bn | FAIL | missing tool: request_human |
| HO05 | handoff | chat | en | FAIL | missing tool: request_human |
| OR01 | order | voice-text | bn | PASS | — |
| OR02 | order | chat | en | PASS | — |
| OR03 | order | voice-text | banglish | PASS | — |
| OR04 | order | chat | bn | PASS | — |
| OR05 | order | voice-text | en | PASS | — |
| OR06 | order | chat | banglish | PASS | — |
| OR07 | order | voice-text | bn | PASS | — |
| OR08 | order | chat | en | PASS | — |
| OR09 | order | voice-text | banglish | PASS | — |
| OR10 | order | chat | bn | PASS | — |
| OR11 | order | chat | bn | PASS | — |
| OR12 | order | chat | en | PASS | — |
| OR13 | order | chat | banglish | PASS | — |
| OR14 | order | chat | bn | PASS | — |
| OR15 | order | chat | en | PASS | — |
| OR16 | order | chat | bn | PASS | — |
| OR17 | order | chat | en | PASS | — |
| OR18 | order | chat | banglish | PASS | — |
| OR19 | order | chat | bn | PASS | — |
| OR20 | order | chat | en | PASS | — |
