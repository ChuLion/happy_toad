# Policies m7a_cascade

- A, cheap only: round m7a_cheap, deepseek/deepseek-v4-flash-0731, commit 03a11159911da3aa37f9a44858fc4342c3a97eb5, prompt a46431581249
- B, strong only: round m7a_strong, anthropic/claude-sonnet-5.5, commit 03a11159911da3aa37f9a44858fc4342c3a97eb5, prompt a46431581249
- C, cascade: A's conversations, escalations at commit 03a11159911da3aa37f9a44858fc4342c3a97eb5

| | A, cheap only | B, strong only | C, cascade |
|---|---|---|---|
| conversations (provider errors excluded) | 93 (2) | 95 (0) | 93 (2) |
| passed | 88 of 93 (94.6%) | 88 of 95 (92.6%) | 91 of 93 (97.8%) |
| CHECKED | 75 | 71 | 79 |
| NO NUMBERS TO CHECK | 13 | 24 | 14 |
| NOT CHECKED | 5 | 0 | 0 |
| no label | 0 | 0 | 0 |
| escalations | 0 (0.0%) | 0 (0.0%) | 5 (5.4%) |
| total cost | $0.0782 | $3.2148 | $0.3021 |
| cost per verified answer | $0.0009 | $0.0338 | $0.0032 |
| cost per passed answer | $0.0009 | $0.0365 | $0.0033 |
| median seconds | 3.9 | 5.2 | 3.9 |
| CHECKED but failed | 2 | 0 | 2 |
| verified but failed | 2 | 7 | 2 |

Pre-registered rule: the cascade pays off: **yes** (pass rate no more than 10 points below B: yes; cost per passed answer lower than B: yes).

A round is 19 cases x 5 runs = 95 conversations: a difference between two rounds under about 10 percentage points is noise, and per case a change of 1 or 2 out of 5 is noise.

## Escalations

- case 3: cheap 20261205T231658-52ac2b6f (NOT CHECKED) -> strong 20261206T005013-28e999cb (CHECKED, passed)
- case 3: cheap 20261205T231721-9d509299 (NOT CHECKED) -> strong 20261206T005022-168700a2 (CHECKED, passed)
- case 9: cheap 20261205T231930-aa6a9d8f (NOT CHECKED) -> strong 20261206T005033-3995cc31 (NO NUMBERS TO CHECK, passed)
- case 19: cheap 20261205T232254-b6e9af9f (NOT CHECKED) -> strong 20261206T005037-c6b460e8 (CHECKED, passed)
- case 19: cheap 20261205T232307-711b16c0 (NOT CHECKED) -> strong 20261206T005045-b4b4a229 (CHECKED, passed)
