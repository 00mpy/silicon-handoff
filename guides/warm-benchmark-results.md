# Silicon Handoff warm benchmark report

Snapshot generated: 2026-12-10T00:42:42Z (not the trial date).
Verified warmed samples: **182**. Failed: **0**. Unsupported: **0**. Invalid: **0**.
Excluded: 0 malformed/non-result records, 0 outside the selected cohort, 0 copy duplicates, 0 simulated records.
Conflicting trials: 0 (included in invalid, never in timings).
Review results use an owned synthetic repository; 98 review samples are real warm measurements of that fixture, not client-work results.
A blank timing means no valid evidence. Cohorts and scenarios are shown separately and not pooled.

Plan: **182 / 810** have records, **628** are missing, and **0** were not planned. Recorded does not mean measured.

[Interactive chart](https://00mpy.github.io/silicon-handoff/benchmark-comparison.html) · [Test method and commands](warm-benchmarks.md) · [Aggregate JSON](../docs/assets/benchmark-results.json)

## Coverage by model

| Model | Recorded | Measured | Failed | Unsupported | Invalid | Planned | Missing |
|---|---:|---:|---:|---:|---:|---:|---:|
| bonsai-ptq1 | 26 | 26 | 0 | 0 | 0 | 90 | 64 |
| bonsai-ptq1-mtp | 26 | 26 | 0 | 0 | 0 | 180 | 154 |
| bonsai-q2 | 26 | 26 | 0 | 0 | 0 | 90 | 64 |
| bonsai-q2-mtp | 26 | 26 | 0 | 0 | 0 | 180 | 154 |
| qwen-iq2-s | 26 | 26 | 0 | 0 | 0 | 90 | 64 |
| qwen-iq2-xs | 26 | 26 | 0 | 0 | 0 | 90 | 64 |
| qwen-iq2-xxs | 26 | 26 | 0 | 0 | 0 | 90 | 64 |

## Cases

Requested route: generation / ranking / graph / MTP. Actual route reports observations, not guesses. Median times show min–max and valid sample size.

| Cohort | Model | Suite / case | Context / threads | Requested route | Observed route | Warm | Result | Valid / target | Total seconds | First token seconds | Prefill tok/s | Decode tok/s | Quality % | Draft acceptance % |
|---:|---|---|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | bonsai-q2 | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 26.2 (n=2, 25.5–26.8) | 3.76 (n=2, 3.66–3.87) | 7.71 (n=2, 7.46–7.96) | 3.35 (n=2, 3.26–3.44) | — | — |
| 1 | bonsai-q2 | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.87 (n=2, 5.7–6.04) | 3.18 (n=2, 3.09–3.28) | 7.54 (n=2, 7.32–7.75) | 3.36 (n=2, 3.27–3.45) | — | — |
| 1 | bonsai-q2 | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 43.1 (n=2, 40.6–45.6) | 3.89 (n=2, 3.44–4.33) | 7 (n=2, 6.18–7.82) | 3.25 (n=2, 3.08–3.42) | 0 (n=2) | — |
| 1 | bonsai-q2 | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.42 (n=2, 5.33–5.5) | 3.33 (n=2, 3.29–3.37) | 7.62 (n=2, 7.46–7.77) | 3.36 (n=2, 3.28–3.43) | 100 (n=2) | — |
| 1 | bonsai-q2 | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 19.8 (n=2, 19.3–20.3) | 3.2 (n=2, 3.13–3.28) | 7.46 (n=2, 7.28–7.65) | 3.31 (n=2, 3.22–3.4) | — | — |
| 1 | bonsai-q2 | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.31 (n=2, 4.97–5.64) | 3.49 (n=2, 3.23–3.75) | 7.16 (n=2, 6.59–7.73) | 3.31 (n=2, 3.18–3.44) | 100 (n=2) | — |
| 1 | bonsai-q2 | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 48.7 (n=3, 46.9–53.1) | 12.4 (n=3, 12.3–17) | 50.4 (n=3, 37.2–51.6) | 3.26 (n=3, 3.26–3.41) | 0 (n=3) | — |
| 1 | bonsai-q2 | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 42 (n=2, 40.4–43.5) | 17.9 (n=2, 16–19.9) | 39.6 (n=2, 35.2–44) | 3.21 (n=2, 3.16–3.26) | 66.7 (n=2) | — |
| 1 | bonsai-q2 | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | partial (incomplete-repetitions) | 2/3 | 48.7 (n=2, 44.5–52.8) | 14.4 (n=2, 12.4–16.5) | 45 (n=2, 38.5–51.5) | 3.32 (n=2, 3.24–3.39) | 0 (n=2) | — |
| 1 | bonsai-q2 | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | partial (incomplete-repetitions) | 2/3 | 52.4 (n=2, 52–52.8) | 14.9 (n=2, 13.3–16.5) | 43.2 (n=2, 38.5–47.9) | 3.15 (n=2, 3.04–3.25) | 0 (n=2) | — |
| 1 | bonsai-q2 | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 44.7 (n=3, 43.8–49.8) | 15.6 (n=3, 14.4–19.5) | 43.9 (n=3, 35.1–47.8) | 3.36 (n=3, 3.27–3.4) | 33.3 (n=3) | — |
| 1 | bonsai-q2 | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 45.6 (n=2, 44.6–46.6) | 16.7 (n=2, 15.4–18) | 45.7 (n=2, 42.1–49.2) | 3.2 (n=2, 3.16–3.24) | 0 (n=2) | — |
| 2 | qwen-iq2-xxs | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 27.5 (n=2, 26.4–28.6) | 4.35 (n=2, 4.14–4.56) | 6.65 (n=2, 6.33–6.96) | 3.12 (n=2, 2.99–3.24) | — | — |
| 2 | qwen-iq2-xxs | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.54 (n=2, 5.26–5.83) | 3.94 (n=2, 3.7–4.18) | 6.04 (n=2, 5.67–6.42) | 3.12 (n=2, 3.03–3.21) | — | — |
| 2 | qwen-iq2-xxs | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 45 (n=2, 43.1–46.9) | 4.34 (n=2, 3.95–4.73) | 6.27 (n=2, 5.76–6.78) | 3.13 (n=2, 3.01–3.24) | 0 (n=2) | — |
| 2 | qwen-iq2-xxs | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 6.42 (n=2, 6.22–6.63) | 4.17 (n=2, 4.04–4.31) | 6 (n=2, 5.78–6.22) | 3.12 (n=2, 3.02–3.21) | 100 (n=2) | — |
| 2 | qwen-iq2-xxs | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 21.6 (n=2, 20.8–22.4) | 3.88 (n=2, 3.73–4.03) | 6.1 (n=2, 5.86–6.35) | 3.11 (n=2, 3–3.23) | — | — |
| 2 | qwen-iq2-xxs | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.98 (n=2, 5.72–6.25) | 4.04 (n=2, 3.84–4.23) | 6.16 (n=2, 5.86–6.46) | 3.09 (n=2, 2.97–3.2) | 100 (n=2) | — |
| 2 | qwen-iq2-xxs | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 43.1 (n=3, 41.7–48.1) | 13.6 (n=3, 12.9–16.9) | 46.7 (n=3, 37.4–48.9) | 3.22 (n=3, 3.07–3.25) | 0 (n=3) | — |
| 2 | qwen-iq2-xxs | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 45.3 (n=2, 43.7–47) | 17.7 (n=2, 15.5–19.9) | 40.4 (n=2, 35.4–45.3) | 2.94 (n=2, 2.94–2.94) | 66.7 (n=2) | — |
| 2 | qwen-iq2-xxs | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | partial (incomplete-repetitions) | 2/3 | 39.6 (n=2, 36.2–43) | 14.7 (n=2, 13–16.3) | 44 (n=2, 39–48.9) | 3.14 (n=2, 3.05–3.23) | 16.7 (n=2, 0–33.3) | — |
| 2 | qwen-iq2-xxs | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | partial (incomplete-repetitions) | 2/3 | 42.7 (n=2, 37.3–48.1) | 14.7 (n=2, 12.5–16.8) | 44.4 (n=2, 37.7–51) | 3.03 (n=2, 3.02–3.03) | 0 (n=2) | — |
| 2 | qwen-iq2-xxs | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 45.5 (n=3, 43.3–47) | 16.8 (n=3, 16.7–19.2) | 40.8 (n=3, 35.7–41.1) | 3.08 (n=3, 2.95–3.19) | 66.7 (n=3) | — |
| 2 | qwen-iq2-xxs | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 41.2 (n=2, 38.3–44) | 16.3 (n=2, 13.9–18.7) | 47.8 (n=2, 40.6–54.9) | 3 (n=2, 2.94–3.05) | 66.7 (n=2) | — |
| 3 | bonsai-ptq1 | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 23.3 (n=2, 23–23.5) | 4.65 (n=2, 4.6–4.7) | 6.18 (n=2, 6.09–6.27) | 4.03 (n=2, 3.99–4.07) | — | — |
| 3 | bonsai-ptq1 | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 6.08 (n=2, 6.02–6.15) | 3.85 (n=2, 3.81–3.89) | 6.15 (n=2, 6.07–6.24) | 4.03 (n=2, 3.99–4.07) | — | — |
| 3 | bonsai-ptq1 | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 37.7 (n=2, 37.5–38) | 4.53 (n=2, 4.26–4.8) | 5.94 (n=2, 5.56–6.31) | 3.83 (n=2, 3.83–3.83) | 0 (n=2) | — |
| 3 | bonsai-ptq1 | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.81 (n=2, 5.75–5.86) | 4.07 (n=2, 4.04–4.1) | 6.16 (n=2, 6.08–6.24) | 4.03 (n=2, 3.97–4.09) | 100 (n=2) | — |
| 3 | bonsai-ptq1 | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 18.5 (n=2, 18.3–18.7) | 3.86 (n=2, 3.79–3.92) | 6.14 (n=2, 6.01–6.27) | 4.03 (n=2, 3.98–4.07) | — | — |
| 3 | bonsai-ptq1 | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.64 (n=2, 5.45–5.83) | 4.11 (n=2, 3.97–4.25) | 6.04 (n=2, 5.81–6.27) | 3.93 (n=2, 3.8–4.05) | 100 (n=2) | — |
| 3 | bonsai-ptq1 | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 36.1 (n=3, 33.3–38.2) | 5.36 (n=3, 4.9–5.49) | 118 (n=3, 117–131) | 3.86 (n=3, 3.63–4.22) | 0 (n=3) | — |
| 3 | bonsai-ptq1 | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 26.4 (n=2, 26–26.7) | 5.72 (n=2, 5.43–6.02) | 125 (n=2, 118–132) | 3.76 (n=2, 3.75–3.77) | 66.7 (n=2) | — |
| 3 | bonsai-ptq1 | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | partial (incomplete-repetitions) | 2/3 | 35.2 (n=2, 34.8–35.5) | 5.36 (n=2, 5.33–5.39) | 122 (n=2, 121–122) | 3.99 (n=2, 3.97–4.02) | 0 (n=2) | — |
| 3 | bonsai-ptq1 | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | partial (incomplete-repetitions) | 2/3 | 37 (n=2, 35.4–38.6) | 5.48 (n=2, 5.18–5.79) | 119 (n=2, 112–125) | 3.78 (n=2, 3.63–3.93) | 0 (n=2) | — |
| 3 | bonsai-ptq1 | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 30.9 (n=3, 30–32.3) | 5.6 (n=3, 5.3–5.8) | 126 (n=3, 120–132) | 3.99 (n=3, 3.75–4.05) | 33.3 (n=3) | — |
| 3 | bonsai-ptq1 | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 31.3 (n=2, 30.4–32.3) | 5.99 (n=2, 5.68–6.31) | 129 (n=2, 121–137) | 3.72 (n=2, 3.71–3.72) | 33.3 (n=2) | — |
| 4 | bonsai-ptq1-mtp | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 23.9 (n=2, 23.5–24.4) | 4.8 (n=2, 4.66–4.95) | 5.99 (n=2, 5.8–6.18) | 3.92 (n=2, 3.85–3.98) | — | — |
| 4 | bonsai-ptq1-mtp | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 6.27 (n=2, 6.14–6.4) | 3.99 (n=2, 3.89–4.08) | 5.95 (n=2, 5.8–6.1) | 3.94 (n=2, 3.89–4) | — | — |
| 4 | bonsai-ptq1-mtp | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 37.6 (n=2, 36.4–38.8) | 4.71 (n=2, 4.37–5.05) | 5.72 (n=2, 5.32–6.12) | 3.86 (n=2, 3.77–3.96) | 0 (n=2) | — |
| 4 | bonsai-ptq1-mtp | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.97 (n=2, 5.93–6) | 4.17 (n=2, 4.15–4.2) | 5.98 (n=2, 5.9–6.07) | 3.91 (n=2, 3.89–3.92) | 100 (n=2) | — |
| 4 | bonsai-ptq1-mtp | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 18 (n=2, 17.6–18.3) | 3.97 (n=2, 3.85–4.08) | 5.95 (n=2, 5.76–6.15) | 3.93 (n=2, 3.87–3.99) | — | — |
| 4 | bonsai-ptq1-mtp | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.8 (n=2, 5.64–5.95) | 4.23 (n=2, 4.14–4.33) | 5.86 (n=2, 5.72–5.99) | 3.84 (n=2, 3.69–4) | 100 (n=2) | — |
| 4 | bonsai-ptq1-mtp | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 36.3 (n=3, 35.1–38.4) | 6.61 (n=3, 5.65–6.76) | 96.6 (n=3, 92.8–114) | 3.84 (n=3, 3.77–3.91) | 0 (n=3) | — |
| 4 | bonsai-ptq1-mtp | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 29.1 (n=2, 26.1–32.1) | 6.29 (n=2, 5.94–6.65) | 114 (n=2, 107–120) | 3.68 (n=2, 3.51–3.85) | 66.7 (n=2) | — |
| 4 | bonsai-ptq1-mtp | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | partial (incomplete-repetitions) | 2/3 | 36.5 (n=2, 35.9–37.1) | 6.06 (n=2, 5.72–6.41) | 107 (n=2, 101–113) | 3.9 (n=2, 3.86–3.95) | 0 (n=2) | — |
| 4 | bonsai-ptq1-mtp | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | partial (incomplete-repetitions) | 2/3 | 38 (n=2, 37.4–38.7) | 6.72 (n=2, 6.23–7.2) | 96.9 (n=2, 90–104) | 3.81 (n=2, 3.78–3.85) | 0 (n=2) | — |
| 4 | bonsai-ptq1-mtp | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 31.7 (n=3, 31.1–31.8) | 5.92 (n=3, 5.55–6) | 118 (n=3, 116–127) | 3.91 (n=3, 3.86–3.92) | 33.3 (n=3) | — |
| 4 | bonsai-ptq1-mtp | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 31.4 (n=2, 30.3–32.6) | 6.95 (n=2, 6.56–7.35) | 111 (n=2, 104–118) | 3.78 (n=2, 3.74–3.83) | 33.3 (n=2) | — |
| 5 | bonsai-q2-mtp | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 26.3 (n=2, 25.6–27) | 3.83 (n=2, 3.73–3.93) | 7.55 (n=2, 7.35–7.76) | 3.34 (n=2, 3.25–3.43) | — | — |
| 5 | bonsai-q2-mtp | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.94 (n=2, 5.78–6.1) | 3.25 (n=2, 3.17–3.33) | 7.36 (n=2, 7.18–7.54) | 3.35 (n=2, 3.25–3.44) | — | — |
| 5 | bonsai-q2-mtp | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 42.2 (n=2, 40.6–43.8) | 3.75 (n=2, 3.5–3.99) | 7.2 (n=2, 6.72–7.67) | 3.31 (n=2, 3.19–3.42) | 0 (n=2) | — |
| 5 | bonsai-q2-mtp | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.5 (n=2, 5.39–5.6) | 3.39 (n=2, 3.34–3.45) | 7.49 (n=2, 7.29–7.7) | 3.33 (n=2, 3.25–3.42) | 100 (n=2) | — |
| 5 | bonsai-q2-mtp | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 19.7 (n=2, 19.2–20.3) | 3.23 (n=2, 3.13–3.33) | 7.38 (n=2, 7.15–7.6) | 3.33 (n=2, 3.24–3.43) | — | — |
| 5 | bonsai-q2-mtp | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.21 (n=2, 5.01–5.42) | 3.41 (n=2, 3.28–3.54) | 7.3 (n=2, 7.03–7.57) | 3.32 (n=2, 3.19–3.46) | 100 (n=2) | — |
| 5 | bonsai-q2-mtp | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 50.3 (n=3, 47.6–50.7) | 13.2 (n=3, 12.8–13.8) | 47.4 (n=3, 45.8–49.6) | 3.23 (n=3, 3.14–3.39) | 0 (n=3) | — |
| 5 | bonsai-q2-mtp | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 41.1 (n=2, 39.4–42.7) | 16.2 (n=2, 15.4–17) | 43.5 (n=2, 41.3–45.7) | 3.09 (n=2, 2.98–3.2) | 66.7 (n=2) | — |
| 5 | bonsai-q2-mtp | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | partial (incomplete-repetitions) | 2/3 | 48.5 (n=2, 47.1–49.8) | 12.9 (n=2, 12.5–13.3) | 49.3 (n=2, 47.8–50.8) | 3.32 (n=2, 3.23–3.41) | 0 (n=2) | — |
| 5 | bonsai-q2-mtp | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | partial (incomplete-repetitions) | 2/3 | 50.3 (n=2, 49.8–50.9) | 13.3 (n=2, 13.2–13.4) | 47.7 (n=2, 47.3–48.2) | 3.19 (n=2, 3.15–3.22) | 0 (n=2) | — |
| 5 | bonsai-q2-mtp | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 44.3 (n=3, 43.9–46.5) | 15.2 (n=3, 14.5–15.8) | 44.9 (n=3, 43.4–47.4) | 3.37 (n=3, 3.23–3.41) | 33.3 (n=3) | — |
| 5 | bonsai-q2-mtp | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 44.2 (n=2, 43.4–44.9) | 15.2 (n=2, 14.8–15.6) | 50 (n=2, 48.5–51.6) | 3.19 (n=2, 3.15–3.22) | 0 (n=2) | — |
| 6 | qwen-iq2-s | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 27.3 (n=2, 26.5–28.1) | 3.88 (n=2, 3.75–4.01) | 7.44 (n=2, 7.18–7.7) | 3.21 (n=2, 3.12–3.29) | — | — |
| 6 | qwen-iq2-s | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 6.39 (n=2, 6.17–6.6) | 3.56 (n=2, 3.43–3.69) | 6.71 (n=2, 6.44–6.99) | 3.19 (n=2, 3.09–3.28) | — | — |
| 6 | qwen-iq2-s | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 45.3 (n=2, 42.2–48.4) | 4.39 (n=2, 3.58–5.2) | 6.37 (n=2, 5.23–7.52) | 3.11 (n=2, 2.94–3.29) | 0 (n=2) | — |
| 6 | qwen-iq2-s | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.84 (n=2, 5.62–6.07) | 3.64 (n=2, 3.48–3.8) | 6.94 (n=2, 6.59–7.29) | 3.18 (n=2, 3.09–3.27) | 100 (n=2) | — |
| 6 | qwen-iq2-s | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 20.9 (n=2, 20.2–21.6) | 3.69 (n=2, 3.43–3.96) | 6.46 (n=2, 5.97–6.94) | 3.2 (n=2, 3.12–3.27) | — | — |
| 6 | qwen-iq2-s | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.86 (n=2, 5.43–6.29) | 3.94 (n=2, 3.57–4.3) | 6.39 (n=2, 5.8–6.97) | 3.12 (n=2, 3.01–3.23) | 100 (n=2) | — |
| 6 | qwen-iq2-s | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 52.7 (n=3, 47.9–57.2) | 13.9 (n=3, 12.8–19) | 45 (n=3, 33.4–49.6) | 3.11 (n=3, 3.05–3.24) | 0 (n=3) | — |
| 6 | qwen-iq2-s | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 56.4 (n=2, 53.8–59) | 18.9 (n=2, 15.9–21.9) | 38.1 (n=2, 32–44.2) | 3.06 (n=2, 3.03–3.1) | 100 (n=2) | — |
| 6 | qwen-iq2-s | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | partial (incomplete-repetitions) | 2/3 | 51.9 (n=2, 48.8–55) | 15.4 (n=2, 12.6–18.3) | 42.6 (n=2, 34.8–50.4) | 3.19 (n=2, 3.1–3.28) | 0 (n=2) | — |
| 6 | qwen-iq2-s | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | partial (incomplete-repetitions) | 2/3 | 54.8 (n=2, 52.8–56.7) | 16.1 (n=2, 14.1–18.2) | 39.9 (n=2, 34.8–45) | 3.08 (n=2, 3.07–3.09) | 0 (n=2) | — |
| 6 | qwen-iq2-s | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 61.3 (n=3, 61.1–69.9) | 16.1 (n=3, 15.7–22.2) | 42.5 (n=3, 30.7–43.7) | 3.24 (n=3, 3.09–3.26) | 33.3 (n=3) | — |
| 6 | qwen-iq2-s | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 53.2 (n=2, 51.1–55.3) | 17.9 (n=2, 15.7–20.2) | 43 (n=2, 37.5–48.5) | 3.08 (n=2, 3.07–3.08) | 66.7 (n=2) | — |
| 7 | qwen-iq2-xs | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 29.1 (n=2, 28.4–29.8) | 4.21 (n=2, 4.15–4.26) | 6.86 (n=2, 6.75–6.96) | 3.02 (n=2, 2.93–3.11) | — | — |
| 7 | qwen-iq2-xs | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 6.69 (n=2, 6.61–6.76) | 3.8 (n=2, 3.76–3.83) | 6.24 (n=2, 6.18–6.3) | 3.12 (n=2, 3.08–3.16) | — | — |
| 7 | qwen-iq2-xs | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 45.7 (n=2, 44.6–46.7) | 4.36 (n=2, 4.01–4.72) | 6.22 (n=2, 5.76–6.67) | 3.08 (n=2, 3.02–3.13) | 0 (n=2) | — |
| 7 | qwen-iq2-xs | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 6.12 (n=2, 6.06–6.18) | 3.89 (n=2, 3.87–3.92) | 6.42 (n=2, 6.37–6.48) | 3.14 (n=2, 3.09–3.19) | 100 (n=2) | — |
| 7 | qwen-iq2-xs | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 18.8 (n=2, 18.5–19) | 3.81 (n=2, 3.77–3.84) | 6.21 (n=2, 6.16–6.26) | 3.14 (n=2, 3.1–3.19) | — | — |
| 7 | qwen-iq2-xs | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | partial (incomplete-repetitions) | 2/3 | 5.92 (n=2, 5.72–6.11) | 3.98 (n=2, 3.84–4.11) | 6.24 (n=2, 6.03–6.44) | 3.1 (n=2, 2.99–3.2) | 100 (n=2) | — |
| 7 | qwen-iq2-xs | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 39.5 (n=3, 39–40.5) | 12.9 (n=3, 12.4–13.3) | 49.2 (n=3, 47.7–51.2) | 3.09 (n=3, 3.09–3.22) | 33.3 (n=3) | — |
| 7 | qwen-iq2-xs | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 43.3 (n=2, 41.9–44.6) | 15.2 (n=2, 15.2–15.3) | 46.2 (n=2, 46–46.4) | 3.04 (n=2, 2.99–3.1) | 83.3 (n=2, 66.7–100) | — |
| 7 | qwen-iq2-xs | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | partial (incomplete-repetitions) | 2/3 | 39.3 (n=2, 38.7–39.9) | 12.6 (n=2, 12.4–12.8) | 50.7 (n=2, 49.8–51.6) | 3.13 (n=2, 3.1–3.17) | 33.3 (n=2) | — |
| 7 | qwen-iq2-xs | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | partial (incomplete-repetitions) | 2/3 | 40.3 (n=2, 39.8–40.8) | 12.9 (n=2, 12.7–13.1) | 49.4 (n=2, 48.5–50.2) | 3.06 (n=2, 3.02–3.09) | 33.3 (n=2) | — |
| 7 | qwen-iq2-xs | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 41.6 (n=3, 41–43) | 15.5 (n=3, 15.1–15.8) | 44.2 (n=3, 43.3–45.4) | 3.24 (n=3, 3.08–3.24) | 33.3 (n=3) | — |
| 7 | qwen-iq2-xs | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | partial (incomplete-repetitions) | 2/3 | 39.8 (n=2, 39–40.7) | 14.4 (n=2, 14–14.9) | 52.8 (n=2, 51.3–54.3) | 3.04 (n=2, 3.01–3.08) | 83.3 (n=2, 66.7–100) | — |

Counts and settings only; raw prompts, answers, machine paths, IDs and logs are omitted.
