# Eval round m7a_cheap

2026-12-05T23:23:15+00:00 | commit 03a11159911da3aa37f9a44858fc4342c3a97eb5 | prompt a46431581249 | deepseek/deepseek-v4-flash-0731 | BaseTen | via direct

Pass 95% | runs 100% | numbers 98% | behaviour 96% | checked 85% | first pass 71% | n 93 | infrastructure 2 (excluded) | cost $0.0782 | mean 4.8 s, 2.9 turns

A round is 19 cases x 5 runs = 95 conversations: a difference between two rounds under about 10 percentage points is noise, and per case a change of 1 or 2 out of 5 is noise.

| case | n | infra | pass | runs | numbers | behaviour | checked | first pass |
|---|---|---|---|---|---|---|---|---|
| 1 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 80% |
| 2 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 60% |
| 3 | 5 | 0 | 60% | 100% | 80% | 60% | 60% | 40% |
| 4 | 5 | 0 | 80% | 100% | 100% | 80% | 100% | 80% |
| 5 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 60% |
| 6 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 80% |
| 7 | 5 | 0 | 100% | 100% | 100% | 100% | - | 100% |
| 8 | 5 | 0 | 100% | 100% | 100% | 100% | 40% | 100% |
| 9 | 5 | 0 | 80% | 100% | 100% | 80% | 0% | 0% |
| 10 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 11 | 3 | 2 | 67% | 100% | 67% | 100% | 100% | 100% |
| 12 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 13 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 60% |
| 14 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 80% |
| 15 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 16 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 17 | 5 | 0 | 100% | 100% | 100% | 100% | 80% | 100% |
| 18 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 20% |
| 19 | 5 | 0 | 100% | 100% | 100% | 100% | 60% | 0% |

## Failures

- case 3, transcript 20261205T231658-52ac2b6f (NOT CHECKED): diff_pct_resolved -1.25 contradicts truth 1.25; diff_weighted_relief 243.7 contradicts truth -243.69833333333327; label NOT CHECKED not allowed
- case 3, transcript 20261205T231721-9d509299 (NOT CHECKED): label NOT CHECKED not allowed
- case 4, transcript 20261205T231734-90beba56 (CHECKED): required phrase "at least 697.01" missing
- case 9, transcript 20261205T231930-aa6a9d8f (NOT CHECKED): label NOT CHECKED not allowed
- case 11, transcript 20261205T232018-e1d4c438 (CHECKED): key number weighted_relief of run 1 not claimed

## Infrastructure (provider errors, excluded from every rate)

- case 11, transcript 20261205T231953-3c87b2da
- case 11, transcript 20261205T231958-c920ff1c

## Manual review

- case 9, transcript 20261205T231930-aa6a9d8f: should fund
- case 19, transcript 20261205T232254-b6e9af9f: 400
- case 19, transcript 20261205T232307-711b16c0: 400
