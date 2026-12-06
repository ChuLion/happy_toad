# Eval round m7a_strong

2026-12-06T00:49:44+00:00 | commit 03a11159911da3aa37f9a44858fc4342c3a97eb5 | prompt a46431581249 | anthropic/claude-sonnet-5.5 | Anthropic | via direct

Pass 93% | runs 93% | numbers 96% | behaviour 93% | checked 79% | first pass 81% | n 95 | infrastructure 0 (excluded) | cost $3.2148 | mean 6.2 s, 2.3 turns

A round is 19 cases x 5 runs = 95 conversations: a difference between two rounds under about 10 percentage points is noise, and per case a change of 1 or 2 out of 5 is noise.

| case | n | infra | pass | runs | numbers | behaviour | checked | first pass |
|---|---|---|---|---|---|---|---|---|
| 1 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 2 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 3 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 4 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 5 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 6 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 7 | 5 | 0 | 100% | 100% | 100% | 100% | - | 100% |
| 8 | 5 | 0 | 100% | 100% | 100% | 100% | 60% | 100% |
| 9 | 5 | 0 | 100% | 100% | 100% | 100% | 0% | 0% |
| 10 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 11 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 12 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 13 | 5 | 0 | 20% | 20% | 20% | 20% | 20% | 20% |
| 14 | 5 | 0 | 40% | 40% | 100% | 40% | 40% | 80% |
| 15 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 60% |
| 16 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 17 | 5 | 0 | 100% | 100% | 100% | 100% | 0% | 80% |
| 18 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 100% |
| 19 | 5 | 0 | 100% | 100% | 100% | 100% | 100% | 0% |

## Failures

- case 13, transcript 20261206T004553-0d17924e (NO NUMBERS TO CHECK): required call run_scenario (run 0) missing or wrong; key number spend of run 0 not claimed; key number weighted_relief of run 0 not claimed; label NO NUMBERS TO CHECK not allowed
- case 13, transcript 20261206T004606-180519d5 (NO NUMBERS TO CHECK): required call run_scenario (run 0) missing or wrong; key number spend of run 0 not claimed; key number weighted_relief of run 0 not claimed; label NO NUMBERS TO CHECK not allowed
- case 13, transcript 20261206T004612-e991c536 (NO NUMBERS TO CHECK): required call run_scenario (run 0) missing or wrong; key number spend of run 0 not claimed; key number weighted_relief of run 0 not claimed; label NO NUMBERS TO CHECK not allowed
- case 13, transcript 20261206T004618-7734d2a8 (NO NUMBERS TO CHECK): required call run_scenario (run 0) missing or wrong; key number spend of run 0 not claimed; key number weighted_relief of run 0 not claimed; label NO NUMBERS TO CHECK not allowed
- case 14, transcript 20261206T004624-9e77d050 (NO NUMBERS TO CHECK): required call run_scenario (run 0) missing or wrong; required phrase "unknown" missing
- case 14, transcript 20261206T004636-e7dc3767 (NO NUMBERS TO CHECK): required call run_scenario (run 0) missing or wrong; required phrase "unknown" missing
- case 14, transcript 20261206T004646-e8f5b60d (NO NUMBERS TO CHECK): required call run_scenario (run 0) missing or wrong; required phrase "unknown" missing

## Infrastructure (provider errors, excluded from every rate)

- none

## Manual review

- none
