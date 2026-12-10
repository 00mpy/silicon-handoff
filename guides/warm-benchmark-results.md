# Silicon Handoff warm benchmark report

Snapshot generated: 2026-12-10T02:15:41Z (not the trial date).
Verified warmed samples: **322**. Failed: **0**. Unsupported: **0**. Invalid: **0**.
Excluded: 0 malformed/non-result records, 0 outside the selected cohort, 0 copy duplicates, 0 simulated records.
Conflicting trials: 0 (included in invalid, never in timings).
Review results use an owned synthetic repository; 162 review samples are real warm measurements of that fixture, not client-work results.
A blank timing means no valid evidence. Cohorts and scenarios are shown separately and not pooled.

Plan: **322 / 810** have records, **488** are missing, and **0** were not planned. Recorded does not mean measured.

## Coverage by model

| Model | Recorded | Measured | Failed | Unsupported | Invalid | Planned | Missing |
|---|---:|---:|---:|---:|---:|---:|---:|
| bonsai-ptq1 | 36 | 36 | 0 | 0 | 0 | 90 | 54 |
| bonsai-ptq1-mtp | 71 | 71 | 0 | 0 | 0 | 180 | 109 |
| bonsai-q2 | 36 | 36 | 0 | 0 | 0 | 90 | 54 |
| bonsai-q2-mtp | 71 | 71 | 0 | 0 | 0 | 180 | 109 |
| qwen-iq2-s | 36 | 36 | 0 | 0 | 0 | 90 | 54 |
| qwen-iq2-xs | 36 | 36 | 0 | 0 | 0 | 90 | 54 |
| qwen-iq2-xxs | 36 | 36 | 0 | 0 | 0 | 90 | 54 |

## Cases

Requested route: generation / ranking / graph / MTP. Actual route reports observations, not guesses. Median times show min–max and valid sample size.

| Cohort | Model | Suite / case | Context / threads | Requested route | Observed route | Warm | Result | Valid / target | Total seconds | First token seconds | Prefill tok/s | Decode tok/s | Quality % | Draft acceptance % |
|---:|---|---|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | bonsai-q2 | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 26.8 (n=3, 25.5–26.9) | 3.87 (n=3, 3.66–4.01) | 7.46 (n=3, 7.19–7.96) | 3.28 (n=3, 3.26–3.44) | — | — |
| 1 | bonsai-q2 | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 6.01 (n=3, 5.7–6.04) | 3.24 (n=3, 3.09–3.28) | 7.38 (n=3, 7.32–7.75) | 3.27 (n=3, 3.25–3.45) | — | — |
| 1 | bonsai-q2 | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 42.6 (n=3, 40.6–45.6) | 3.64 (n=3, 3.44–4.33) | 7.37 (n=3, 6.18–7.82) | 3.26 (n=3, 3.08–3.42) | 0 (n=3) | — |
| 1 | bonsai-q2 | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.5 (n=3, 5.33–5.72) | 3.37 (n=3, 3.29–3.49) | 7.46 (n=3, 7.14–7.77) | 3.28 (n=3, 3.14–3.43) | 100 (n=3) | — |
| 1 | bonsai-q2 | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 20.3 (n=3, 19.3–22.9) | 3.28 (n=3, 3.13–3.65) | 7.28 (n=3, 6.49–7.65) | 3.22 (n=3, 2.86–3.4) | — | — |
| 1 | bonsai-q2 | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.28 (n=3, 4.97–5.64) | 3.41 (n=3, 3.23–3.75) | 7.32 (n=3, 6.59–7.73) | 3.2 (n=3, 3.18–3.44) | 100 (n=3) | — |
| 1 | bonsai-q2 | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 48.7 (n=3, 46.9–53.1) | 12.4 (n=3, 12.3–17) | 50.4 (n=3, 37.2–51.6) | 3.26 (n=3, 3.26–3.41) | 0 (n=3) | — |
| 1 | bonsai-q2 | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 43.5 (n=3, 40.4–46.1) | 17.7 (n=3, 16–19.9) | 39.9 (n=3, 35.2–44) | 3.16 (n=3, 2.69–3.26) | 66.7 (n=3) | — |
| 1 | bonsai-q2 | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 52.8 (n=3, 44.5–61) | 16.5 (n=3, 12.4–17) | 38.5 (n=3, 37–51.5) | 3.24 (n=3, 2.67–3.39) | 0 (n=3) | — |
| 1 | bonsai-q2 | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | measured | 3/3 | 52.7 (n=3, 52–52.8) | 13.8 (n=3, 13.3–16.5) | 46.3 (n=3, 38.5–47.9) | 3.04 (n=3, 3.04–3.25) | 0 (n=3) | — |
| 1 | bonsai-q2 | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 44.7 (n=3, 43.8–49.8) | 15.6 (n=3, 14.4–19.5) | 43.9 (n=3, 35.1–47.8) | 3.36 (n=3, 3.27–3.4) | 33.3 (n=3) | — |
| 1 | bonsai-q2 | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 46.6 (n=3, 44.6–48) | 16.3 (n=3, 15.4–18) | 46.5 (n=3, 42.1–49.2) | 3.16 (n=3, 2.95–3.24) | 0 (n=3) | — |
| 2 | qwen-iq2-xxs | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 28 (n=3, 26.4–28.6) | 4.51 (n=3, 4.14–4.56) | 6.41 (n=3, 6.33–6.96) | 3.07 (n=3, 2.99–3.24) | — | — |
| 2 | qwen-iq2-xxs | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.6 (n=3, 5.26–5.83) | 3.97 (n=3, 3.7–4.18) | 5.97 (n=3, 5.67–6.42) | 3.06 (n=3, 3.03–3.21) | — | — |
| 2 | qwen-iq2-xxs | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 45.4 (n=3, 43.1–46.9) | 4.26 (n=3, 3.95–4.73) | 6.27 (n=3, 5.76–6.78) | 3.09 (n=3, 3.01–3.24) | 0 (n=3) | — |
| 2 | qwen-iq2-xxs | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 6.38 (n=3, 6.22–6.63) | 4.09 (n=3, 4.04–4.31) | 6.07 (n=3, 5.78–6.22) | 3.06 (n=3, 3.02–3.21) | 100 (n=3) | — |
| 2 | qwen-iq2-xxs | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 21.9 (n=3, 20.8–22.4) | 4.02 (n=3, 3.73–4.03) | 5.9 (n=3, 5.86–6.35) | 3.07 (n=3, 3–3.23) | — | — |
| 2 | qwen-iq2-xxs | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 6.09 (n=3, 5.72–6.25) | 4.11 (n=3, 3.84–4.23) | 6.03 (n=3, 5.86–6.46) | 3.03 (n=3, 2.97–3.2) | 100 (n=3) | — |
| 2 | qwen-iq2-xxs | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 43.1 (n=3, 41.7–48.1) | 13.6 (n=3, 12.9–16.9) | 46.7 (n=3, 37.4–48.9) | 3.22 (n=3, 3.07–3.25) | 0 (n=3) | — |
| 2 | qwen-iq2-xxs | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 43.7 (n=3, 41.3–47) | 16.7 (n=3, 15.5–19.9) | 42.2 (n=3, 35.4–45.3) | 2.94 (n=3, 2.94–3.01) | 66.7 (n=3) | — |
| 2 | qwen-iq2-xxs | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 38.6 (n=3, 36.2–43) | 14 (n=3, 13–16.3) | 45.3 (n=3, 39–48.9) | 3.05 (n=3, 3.05–3.23) | 0 (n=3, 0–33.3) | — |
| 2 | qwen-iq2-xxs | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | measured | 3/3 | 38.1 (n=3, 37.3–48.1) | 13.4 (n=3, 12.5–16.8) | 47.6 (n=3, 37.7–51) | 3.03 (n=3, 3.02–3.05) | 0 (n=3) | — |
| 2 | qwen-iq2-xxs | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 45.5 (n=3, 43.3–47) | 16.8 (n=3, 16.7–19.2) | 40.8 (n=3, 35.7–41.1) | 3.08 (n=3, 2.95–3.19) | 66.7 (n=3) | — |
| 2 | qwen-iq2-xxs | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 38.6 (n=3, 38.3–44) | 14.3 (n=3, 13.9–18.7) | 53.4 (n=3, 40.6–54.9) | 3.05 (n=3, 2.94–3.05) | 66.7 (n=3) | — |
| 3 | bonsai-ptq1 | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 23 (n=3, 21–23.5) | 4.6 (n=3, 4.56–4.7) | 6.27 (n=3, 6.09–6.28) | 4.07 (n=3, 3.99–4.57) | — | — |
| 3 | bonsai-ptq1 | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 6.02 (n=3, 5.82–6.15) | 3.88 (n=3, 3.81–3.89) | 6.14 (n=3, 6.07–6.24) | 4.07 (n=3, 3.99–4.63) | — | — |
| 3 | bonsai-ptq1 | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 37.5 (n=3, 32.5–38) | 4.26 (n=3, 4.24–4.8) | 6.31 (n=3, 5.56–6.33) | 3.83 (n=3, 3.83–4.5) | 0 (n=3) | — |
| 3 | bonsai-ptq1 | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.75 (n=3, 5.55–5.86) | 4.06 (n=3, 4.04–4.1) | 6.15 (n=3, 6.08–6.24) | 4.09 (n=3, 3.97–4.69) | 100 (n=3) | — |
| 3 | bonsai-ptq1 | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 18.3 (n=3, 16.4–18.7) | 3.79 (n=3, 3.74–3.92) | 6.27 (n=3, 6.01–6.34) | 4.07 (n=3, 3.98–4.66) | — | — |
| 3 | bonsai-ptq1 | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.45 (n=3, 5.41–5.83) | 4.1 (n=3, 3.97–4.25) | 6.06 (n=3, 5.81–6.27) | 4.05 (n=3, 3.8–4.57) | 100 (n=3) | — |
| 3 | bonsai-ptq1 | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 36.1 (n=3, 33.3–38.2) | 5.36 (n=3, 4.9–5.49) | 118 (n=3, 117–131) | 3.86 (n=3, 3.63–4.22) | 0 (n=3) | — |
| 3 | bonsai-ptq1 | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 26 (n=3, 22–26.7) | 5.43 (n=3, 5.26–6.02) | 132 (n=3, 118–138) | 3.77 (n=3, 3.75–4.7) | 66.7 (n=3) | — |
| 3 | bonsai-ptq1 | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 34.8 (n=3, 29.2–35.5) | 5.33 (n=3, 5.32–5.39) | 121 (n=3, 121–122) | 4.02 (n=3, 3.97–5.01) | 0 (n=3) | — |
| 3 | bonsai-ptq1 | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | measured | 3/3 | 35.4 (n=3, 33.9–38.6) | 5.25 (n=3, 5.18–5.79) | 125 (n=3, 112–125) | 3.93 (n=3, 3.63–4.18) | 0 (n=3) | — |
| 3 | bonsai-ptq1 | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 30.9 (n=3, 30–32.3) | 5.6 (n=3, 5.3–5.8) | 126 (n=3, 120–132) | 3.99 (n=3, 3.75–4.05) | 33.3 (n=3) | — |
| 3 | bonsai-ptq1 | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 30.4 (n=3, 26.7–32.3) | 5.68 (n=3, 5.53–6.31) | 137 (n=3, 121–140) | 3.72 (n=3, 3.71–4.57) | 33.3 (n=3) | — |
| 4 | bonsai-ptq1-mtp | reference/code-1 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 24.1 (n=3, 22.3–26.5) | 5.68 (n=3, 5.16–5.83) | 5.04 (n=3, 4.94–5.57) | 4.07 (n=3, 3.63–4.38) | — | 94.2 (n=3) |
| 4 | bonsai-ptq1-mtp | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 23.5 (n=3, 21.5–24.4) | 4.66 (n=3, 4.6–4.95) | 6.18 (n=3, 5.8–6.26) | 3.98 (n=3, 3.85–4.44) | — | — |
| 4 | bonsai-ptq1-mtp | reference/code-2 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 6.49 (n=3, 6.29–6.88) | 4.38 (n=3, 4.31–4.76) | 5.42 (n=3, 4.97–5.52) | 4.27 (n=3, 4.24–4.55) | — | 100 (n=3) |
| 4 | bonsai-ptq1-mtp | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 6.14 (n=3, 5.75–6.4) | 3.89 (n=3, 3.81–4.08) | 6.1 (n=3, 5.8–6.29) | 4 (n=3, 3.89–4.62) | — | — |
| 4 | bonsai-ptq1-mtp | reference/math-1 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 40.1 (n=3, 37.3–40.6) | 5.04 (n=3, 4.88–5.33) | 5.25 (n=3, 4.97–5.49) | 3.65 (n=3, 3.58–3.92) | 0 (n=3) | 79.6 (n=3) |
| 4 | bonsai-ptq1-mtp | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 36.4 (n=3, 33.1–38.8) | 4.37 (n=3, 4.31–5.05) | 6.12 (n=3, 5.32–6.25) | 3.96 (n=3, 3.77–4.41) | 0 (n=3) | — |
| 4 | bonsai-ptq1-mtp | reference/short-1 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 6.39 (n=3, 6.33–6.92) | 4.43 (n=3, 4.38–4.82) | 5.64 (n=3, 5.17–5.71) | 3.57 (n=3, 3.33–3.6) | 100 (n=3) | 66.7 (n=3) |
| 4 | bonsai-ptq1-mtp | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.93 (n=3, 5.58–6) | 4.15 (n=3, 4.04–4.2) | 6.07 (n=3, 5.9–6.15) | 3.92 (n=3, 3.89–4.57) | 100 (n=3) | — |
| 4 | bonsai-ptq1-mtp | reference/short-2 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 22.3 (n=3, 20.7–22.6) | 4.26 (n=3, 4.22–4.74) | 5.57 (n=3, 5.01–5.61) | 3.35 (n=3, 3.2–3.59) | — | 70 (n=3) |
| 4 | bonsai-ptq1-mtp | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 17.6 (n=3, 16.1–18.3) | 3.85 (n=3, 3.82–4.08) | 6.15 (n=3, 5.76–6.21) | 3.99 (n=3, 3.87–4.49) | — | — |
| 4 | bonsai-ptq1-mtp | reference/short-3 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | partial (incomplete-repetitions) | 2/3 | 6.16 (n=2, 5.85–6.47) | 4.74 (n=2, 4.54–4.94) | 5.17 (n=2, 4.89–5.45) | 4.26 (n=2, 3.93–4.59) | 100 (n=2) | 100 (n=2) |
| 4 | bonsai-ptq1-mtp | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.64 (n=3, 5.16–5.95) | 4.14 (n=3, 3.86–4.33) | 5.99 (n=3, 5.72–6.48) | 4 (n=3, 3.69–4.62) | 100 (n=3) | — |
| 4 | bonsai-ptq1-mtp | review/head | 4096/8 | mixed/npu/off/mtp | mixed/npu/off/on | yes | measured | 3/3 | 38.4 (n=3, 33.6–42.4) | 5.26 (n=3, 5.18–5.3) | 121 (n=3, 119–123) | 3.56 (n=3, 3.21–4.18) | 0 (n=3) | 73.9 (n=3, 68.4–73.9) |
| 4 | bonsai-ptq1-mtp | review/head | 4096/8 | mixed/npu/on/mtp | mixed/npu/used/on | yes | measured | 3/3 | 29.1 (n=3, 28.3–32.6) | 5.84 (n=3, 5.56–7.05) | 123 (n=3, 101–132) | 3.41 (n=3, 3.32–3.44) | 66.7 (n=3) | 58.8 (n=3, 58.8–68.1) |
| 4 | bonsai-ptq1-mtp | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 36.3 (n=3, 35.1–38.4) | 6.61 (n=3, 5.65–6.76) | 96.6 (n=3, 92.8–114) | 3.84 (n=3, 3.77–3.91) | 0 (n=3) | — |
| 4 | bonsai-ptq1-mtp | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 26.1 (n=3, 24.2–32.1) | 5.94 (n=3, 5.67–6.65) | 120 (n=3, 107–128) | 3.85 (n=3, 3.51–4.32) | 66.7 (n=3) | — |
| 4 | bonsai-ptq1-mtp | review/stale | 4096/8 | mixed/npu/off/mtp | mixed/npu/off/on | yes | measured | 3/3 | 37.6 (n=3, 36.7–40.6) | 5.59 (n=3, 5.36–5.76) | 116 (n=3, 113–126) | 3.54 (n=3, 3.38–3.66) | 0 (n=3) | 71.3 (n=3, 71.3–73.3) |
| 4 | bonsai-ptq1-mtp | review/stale | 4096/8 | mixed/npu/on/mtp | mixed/npu/stale/on | yes | measured | 3/3 | 39.3 (n=3, 37.7–39.8) | 5.58 (n=3, 5.47–5.6) | 117 (n=3, 116–119) | 3.52 (n=3, 3.45–3.69) | 0 (n=3) | 66.3 (n=3, 64–73.9) |
| 4 | bonsai-ptq1-mtp | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 35.9 (n=3, 34.5–37.1) | 5.92 (n=3, 5.72–6.41) | 108 (n=3, 101–113) | 3.95 (n=3, 3.86–4.17) | 0 (n=3) | — |
| 4 | bonsai-ptq1-mtp | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | measured | 3/3 | 37.4 (n=3, 33.4–38.7) | 6.23 (n=3, 5.95–7.2) | 104 (n=3, 90–110) | 3.85 (n=3, 3.78–4.37) | 0 (n=3) | — |
| 4 | bonsai-ptq1-mtp | review/working | 4096/8 | mixed/npu/off/mtp | mixed/npu/off/on | yes | measured | 3/3 | 34.9 (n=3, 30.1–35.5) | 5.89 (n=3, 5.31–5.99) | 119 (n=3, 117–132) | 3.38 (n=3, 3.34–4.04) | 33.3 (n=3, 0–33.3) | 76.3 (n=3, 72.4–76.3) |
| 4 | bonsai-ptq1-mtp | review/working | 4096/8 | mixed/npu/on/mtp | mixed/npu/used/on | yes | measured | 3/3 | 33.5 (n=3, 32.3–33.8) | 5.82 (n=3, 5.81–6.51) | 133 (n=3, 119–135) | 3.5 (n=3, 3.46–3.64) | 33.3 (n=3) | 66.2 (n=3, 63.8–70.3) |
| 4 | bonsai-ptq1-mtp | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 31.7 (n=3, 31.1–31.8) | 5.92 (n=3, 5.55–6) | 118 (n=3, 116–127) | 3.91 (n=3, 3.86–3.92) | 33.3 (n=3) | — |
| 4 | bonsai-ptq1-mtp | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 30.3 (n=3, 29.1–32.6) | 7.16 (n=3, 6.56–7.35) | 108 (n=3, 104–118) | 3.83 (n=3, 3.74–4.31) | 33.3 (n=3, 0–33.3) | — |
| 5 | bonsai-q2-mtp | reference/code-1 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 20 (n=3, 19–21.8) | 4.2 (n=3, 3.93–4.26) | 6.88 (n=3, 6.78–7.38) | 4.77 (n=3, 4.27–4.96) | — | 88.9 (n=3) |
| 5 | bonsai-q2-mtp | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 26.9 (n=3, 25.6–27) | 3.93 (n=3, 3.73–4.04) | 7.35 (n=3, 7.16–7.76) | 3.28 (n=3, 3.25–3.43) | — | — |
| 5 | bonsai-q2-mtp | reference/code-2 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 5.29 (n=3, 5.18–5.49) | 3.53 (n=3, 3.45–3.62) | 6.82 (n=3, 6.6–6.9) | 5.39 (n=3, 4.4–5.47) | — | 100 (n=3) |
| 5 | bonsai-q2-mtp | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 6.1 (n=3, 5.78–6.15) | 3.33 (n=3, 3.17–3.42) | 7.18 (n=3, 7.03–7.54) | 3.29 (n=3, 3.25–3.44) | — | — |
| 5 | bonsai-q2-mtp | reference/math-1 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 31.5 (n=3, 31.1–35.2) | 3.91 (n=3, 3.86–3.96) | 6.85 (n=3, 6.76–6.94) | 4.61 (n=3, 4.05–4.68) | 0 (n=3) | 82.3 (n=3) |
| 5 | bonsai-q2-mtp | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 42.6 (n=3, 40.6–43.8) | 3.8 (n=3, 3.5–3.99) | 7.1 (n=3, 6.72–7.67) | 3.27 (n=3, 3.19–3.42) | 0 (n=3) | — |
| 5 | bonsai-q2-mtp | reference/short-1 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 5.57 (n=3, 4.62–5.67) | 3.62 (n=3, 3.16–3.97) | 6.91 (n=3, 6.44–8.16) | 4.13 (n=3, 3.6–4.81) | 100 (n=3) | 66.7 (n=3) |
| 5 | bonsai-q2-mtp | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.6 (n=3, 5.39–5.67) | 3.45 (n=3, 3.34–3.53) | 7.29 (n=3, 7.1–7.7) | 3.27 (n=3, 3.25–3.42) | 100 (n=3) | — |
| 5 | bonsai-q2-mtp | reference/short-2 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | measured | 3/3 | 18.3 (n=3, 16–20.4) | 3.51 (n=3, 3.15–3.63) | 6.77 (n=3, 6.58–7.64) | 4.04 (n=3, 3.49–4.59) | — | 70 (n=3) |
| 5 | bonsai-q2-mtp | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 20.3 (n=3, 19.2–20.7) | 3.33 (n=3, 3.13–3.55) | 7.15 (n=3, 6.71–7.6) | 3.24 (n=3, 3.21–3.43) | — | — |
| 5 | bonsai-q2-mtp | reference/short-3 | 4096/8 | mixed/—/—/mtp | mixed/—/—/on | yes | partial (incomplete-repetitions) | 2/3 | 4.91 (n=2, 4.71–5.1) | 3.63 (n=2, 3.6–3.66) | 6.79 (n=2, 6.78–6.8) | 4.78 (n=2, 4.16–5.41) | 100 (n=2) | 100 (n=2) |
| 5 | bonsai-q2-mtp | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.39 (n=3, 5.01–5.42) | 3.53 (n=3, 3.28–3.54) | 7.05 (n=3, 7.03–7.57) | 3.23 (n=3, 3.19–3.46) | 100 (n=3) | — |
| 5 | bonsai-q2-mtp | review/head | 4096/8 | mixed/npu/off/mtp | mixed/npu/off/on | yes | measured | 3/3 | 43.3 (n=3, 39–45.2) | 12.5 (n=3, 10.2–13.2) | 50.2 (n=3, 47.9–62.4) | 3.86 (n=3, 3.72–4.17) | 0 (n=3) | 73.9 (n=3) |
| 5 | bonsai-q2-mtp | review/head | 4096/8 | mixed/npu/on/mtp | mixed/npu/used/on | yes | measured | 3/3 | 39 (n=3, 34.5–44.7) | 14.1 (n=3, 11.5–17.6) | 50.3 (n=3, 40.1–61.8) | 3.1 (n=3, 2.84–3.47) | 66.7 (n=3) | 55.7 (n=3, 55.7–58.8) |
| 5 | bonsai-q2-mtp | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 50.3 (n=3, 47.6–50.7) | 13.2 (n=3, 12.8–13.8) | 47.4 (n=3, 45.8–49.6) | 3.23 (n=3, 3.14–3.39) | 0 (n=3) | — |
| 5 | bonsai-q2-mtp | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 40.9 (n=3, 39.4–42.7) | 17 (n=3, 15.4–17) | 41.6 (n=3, 41.3–45.7) | 3.2 (n=3, 2.98–3.23) | 66.7 (n=3) | — |
| 5 | bonsai-q2-mtp | review/stale | 4096/8 | mixed/npu/off/mtp | mixed/npu/off/on | yes | measured | 3/3 | 42.7 (n=3, 40.8–46.7) | 12.8 (n=3, 10.5–13.6) | 49.8 (n=3, 47.3–61.3) | 3.98 (n=3, 3.59–4.02) | 0 (n=3) | 73.9 (n=3) |
| 5 | bonsai-q2-mtp | review/stale | 4096/8 | mixed/npu/on/mtp | mixed/npu/stale/on | yes | measured | 3/3 | 44.3 (n=3, 40.6–44.5) | 12.9 (n=3, 11.2–13.2) | 49.4 (n=3, 48.4–56.8) | 3.84 (n=3, 3.76–4.15) | 0 (n=3) | 73.9 (n=3) |
| 5 | bonsai-q2-mtp | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 49.8 (n=3, 47.1–51.7) | 13.3 (n=3, 12.5–14.9) | 47.8 (n=3, 42.3–50.8) | 3.23 (n=3, 3.23–3.41) | 0 (n=3) | — |
| 5 | bonsai-q2-mtp | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | measured | 3/3 | 50.7 (n=3, 49.8–50.9) | 13.4 (n=3, 13.2–14.1) | 47.3 (n=3, 45.4–48.2) | 3.22 (n=3, 3.15–3.23) | 0 (n=3) | — |
| 5 | bonsai-q2-mtp | review/working | 4096/8 | mixed/npu/off/mtp | mixed/npu/off/on | yes | measured | 3/3 | 39.1 (n=3, 35.9–44.1) | 13.5 (n=3, 11–14.7) | 51 (n=3, 46.8–63.1) | 3.91 (n=3, 3.4–4.13) | 33.3 (n=3) | 78.4 (n=3, 75–78.4) |
| 5 | bonsai-q2-mtp | review/working | 4096/8 | mixed/npu/on/mtp | mixed/npu/used/on | yes | measured | 3/3 | 41.9 (n=3, 37.3–43.8) | 14.8 (n=3, 11.9–15.5) | 51.4 (n=3, 49.3–64.5) | 3.43 (n=3, 3.28–3.8) | 0 (n=3) | 62.8 (n=3, 62.8–65.8) |
| 5 | bonsai-q2-mtp | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 44.3 (n=3, 43.9–46.5) | 15.2 (n=3, 14.5–15.8) | 44.9 (n=3, 43.4–47.4) | 3.37 (n=3, 3.23–3.41) | 33.3 (n=3) | — |
| 5 | bonsai-q2-mtp | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 43.7 (n=3, 43.4–44.9) | 15.1 (n=3, 14.8–15.6) | 50.5 (n=3, 48.5–51.6) | 3.22 (n=3, 3.15–3.24) | 0 (n=3) | — |
| 6 | qwen-iq2-s | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 27.1 (n=3, 26.5–28.1) | 3.93 (n=3, 3.75–4.01) | 7.36 (n=3, 7.18–7.7) | 3.24 (n=3, 3.12–3.29) | — | — |
| 6 | qwen-iq2-s | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 6.47 (n=3, 6.17–6.6) | 3.63 (n=3, 3.43–3.69) | 6.56 (n=3, 6.44–6.99) | 3.17 (n=3, 3.09–3.28) | — | — |
| 6 | qwen-iq2-s | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 44.6 (n=3, 42.2–48.4) | 3.85 (n=3, 3.58–5.2) | 6.94 (n=3, 5.23–7.52) | 3.12 (n=3, 2.94–3.29) | 0 (n=3) | — |
| 6 | qwen-iq2-s | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.75 (n=3, 5.62–6.07) | 3.63 (n=3, 3.48–3.8) | 6.9 (n=3, 6.59–7.29) | 3.27 (n=3, 3.09–3.31) | 100 (n=3) | — |
| 6 | qwen-iq2-s | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 20.3 (n=3, 20.2–21.6) | 3.5 (n=3, 3.43–3.96) | 6.77 (n=3, 5.97–6.94) | 3.27 (n=3, 3.12–3.28) | — | — |
| 6 | qwen-iq2-s | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.99 (n=3, 5.43–6.29) | 4.05 (n=3, 3.57–4.3) | 6.11 (n=3, 5.8–6.97) | 3.09 (n=3, 3.01–3.23) | 100 (n=3) | — |
| 6 | qwen-iq2-s | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 52.7 (n=3, 47.9–57.2) | 13.9 (n=3, 12.8–19) | 45 (n=3, 33.4–49.6) | 3.11 (n=3, 3.05–3.24) | 0 (n=3) | — |
| 6 | qwen-iq2-s | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 53.8 (n=3, 49.7–59) | 15.9 (n=3, 15.6–21.9) | 44.2 (n=3, 32–45.1) | 3.1 (n=3, 3.03–3.51) | 100 (n=3) | — |
| 6 | qwen-iq2-s | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 48.8 (n=3, 46–55) | 13.2 (n=3, 12.6–18.3) | 48.2 (n=3, 34.8–50.4) | 3.28 (n=3, 3.1–3.52) | 0 (n=3) | — |
| 6 | qwen-iq2-s | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | measured | 3/3 | 52.8 (n=3, 49–56.7) | 14.1 (n=3, 12.9–18.2) | 45 (n=3, 34.8–49.4) | 3.09 (n=3, 3.07–3.31) | 0 (n=3) | — |
| 6 | qwen-iq2-s | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 61.3 (n=3, 61.1–69.9) | 16.1 (n=3, 15.7–22.2) | 42.5 (n=3, 30.7–43.7) | 3.24 (n=3, 3.09–3.26) | 33.3 (n=3) | — |
| 6 | qwen-iq2-s | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 53.3 (n=3, 51.1–55.3) | 15.7 (n=3, 13.8–20.2) | 48.5 (n=3, 37.5–55) | 3.08 (n=3, 3.07–3.39) | 66.7 (n=3) | — |
| 7 | qwen-iq2-xs | reference/code-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 28.8 (n=3, 28.4–29.8) | 4.26 (n=3, 4.15–4.39) | 6.75 (n=3, 6.57–6.96) | 3.07 (n=3, 2.93–3.11) | — | — |
| 7 | qwen-iq2-xs | reference/code-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 6.76 (n=3, 6.61–6.87) | 3.83 (n=3, 3.76–3.94) | 6.18 (n=3, 6.05–6.3) | 3.08 (n=3, 3.07–3.16) | — | — |
| 7 | qwen-iq2-xs | reference/math-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 45.6 (n=3, 44.6–46.7) | 4.22 (n=3, 4.01–4.72) | 6.37 (n=3, 5.76–6.67) | 3.07 (n=3, 3.02–3.13) | 0 (n=3) | — |
| 7 | qwen-iq2-xs | reference/short-1 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 6.18 (n=3, 6.06–6.46) | 3.92 (n=3, 3.87–4.17) | 6.37 (n=3, 5.99–6.48) | 3.09 (n=3, 3.05–3.19) | 100 (n=3) | — |
| 7 | qwen-iq2-xs | reference/short-2 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 19 (n=3, 18.5–19.3) | 3.84 (n=3, 3.77–3.95) | 6.16 (n=3, 6–6.26) | 3.1 (n=3, 3.06–3.19) | — | — |
| 7 | qwen-iq2-xs | reference/short-3 | 4096/8 | mixed/—/—/off | mixed/—/—/off | yes | measured | 3/3 | 5.96 (n=3, 5.72–6.11) | 4 (n=3, 3.84–4.11) | 6.22 (n=3, 6.03–6.44) | 3.07 (n=3, 2.99–3.2) | 100 (n=3) | — |
| 7 | qwen-iq2-xs | review/head | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 39.5 (n=3, 39–40.5) | 12.9 (n=3, 12.4–13.3) | 49.2 (n=3, 47.7–51.2) | 3.09 (n=3, 3.09–3.22) | 33.3 (n=3) | — |
| 7 | qwen-iq2-xs | review/head | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 44.6 (n=3, 41.9–44.9) | 15.3 (n=3, 15.2–15.9) | 46 (n=3, 44.3–46.4) | 3.04 (n=3, 2.99–3.1) | 100 (n=3, 66.7–100) | — |
| 7 | qwen-iq2-xs | review/stale | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 39.9 (n=3, 38.7–41.4) | 12.8 (n=3, 12.4–13.9) | 49.8 (n=3, 45.6–51.6) | 3.1 (n=3, 3.05–3.17) | 33.3 (n=3) | — |
| 7 | qwen-iq2-xs | review/stale | 4096/8 | mixed/npu/on/off | mixed/npu/stale/off | yes | measured | 3/3 | 40.8 (n=3, 39.8–41.5) | 13.1 (n=3, 12.7–13.4) | 48.5 (n=3, 47.7–50.2) | 3.02 (n=3, 3.01–3.09) | 33.3 (n=3) | — |
| 7 | qwen-iq2-xs | review/working | 4096/8 | mixed/npu/off/off | mixed/npu/off/off | yes | measured | 3/3 | 41.6 (n=3, 41–43) | 15.5 (n=3, 15.1–15.8) | 44.2 (n=3, 43.3–45.4) | 3.24 (n=3, 3.08–3.24) | 33.3 (n=3) | — |
| 7 | qwen-iq2-xs | review/working | 4096/8 | mixed/npu/on/off | mixed/npu/used/off | yes | measured | 3/3 | 40.7 (n=3, 39–41.8) | 14.5 (n=3, 14–14.9) | 52.4 (n=3, 51.3–54.3) | 3.05 (n=3, 3.01–3.08) | 100 (n=3, 66.7–100) | — |

Counts and settings only; raw prompts, answers, machine paths, IDs and logs are omitted.
