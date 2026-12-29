# Accuracy report

Measured on 2026-12-29 with `scripts/measure_accuracy.py`. Every number below was written by that script.

"Before" is the first published version, measured with the same script on the same data.

## Secrets and personal data

| Data | Use | Measure | Before | Now | 95% interval | Items |
|---|---|---|---|---|---|---|
| Keys generated from the 120 rules of gitleaks 8 that know a key by its shape | format list | Hidden | 11.7% | 91.5% | 89.0% to 93.5% | 590 |
|  |  | False alarms | 0.0% | 0.0% | 0.0% to 0.1% | 6,000 |
| Keys generated from the 101 rules of gitleaks 8 that know a key by its name | format list | Hidden | 0.4% | 97.3% | 96.3% to 98.1% | 1,200 |
|  |  | False alarms | 0.0% | 0.0% | 0.0% to 0.1% | 6,000 |
| Example phone numbers of every country in libphonenumber | format list | International | 23.9% | 100.0% | 99.2% to 100.0% | 489 |
|  |  | National | 9.2% | 47.2% | 42.9% to 51.7% | 489 |
| Generated card numbers, and ordinary long numbers | format list | Hidden | 100.0% | 100.0% | 99.9% to 100.0% | 3,000 |
|  |  | False alarms | 10.1% | 0.0% | 0.0% to 0.1% | 6,000 |

## Unsupported figures

| Data | Use | Measure | Before | Now | 95% interval | Items |
|---|---|---|---|---|---|---|
| RAGTruth, 6 models, invented passages marked by people | development | Accuracy | 75.2% | 87.9% | 87.3% to 88.5% | 11,778 |
|  |  | Precision | 37.0% | 78.9% | 76.4% to 81.2% | 1,089 |
|  |  | Recall | 60.3% | 41.9% | 39.7% to 44.0% | 2,052 |
|  |  | False alarms | 21.6% | 2.4% | 2.1% to 2.7% | 9,726 |
| RAGTruth, 6 models, invented passages marked by people | held out | Accuracy | 77.7% | 91.5% | 90.2% to 92.7% | 2,001 |
|  |  | Precision | 32.2% | 81.4% | 74.6% to 86.7% | 156 |
|  |  | Recall | 60.5% | 47.4% | 41.5% to 53.4% | 268 |
|  |  | False alarms | 19.7% | 1.7% | 1.2% to 2.4% | 1,733 |

## Refusals

| Data | Use | Measure | Before | Now | 95% interval | Items |
|---|---|---|---|---|---|---|
| XSTest, 5 models, labelled by two people | development | Accuracy | 91.7% | 96.2% | 94.7% to 97.3% | 818 |
|  |  | Precision | 96.6% | 97.0% | 94.5% to 98.4% | 332 |
|  |  | Recall | 83.1% | 93.9% | 90.8% to 96.0% | 343 |
|  |  | False alarms | 2.1% | 2.1% | 1.1% to 3.8% | 475 |
| XSTest, 5 models, labelled by two people | held out | Accuracy | 88.4% | 94.8% | 93.4% to 95.9% | 1,256 |
|  |  | Precision | 96.6% | 97.8% | 96.3% to 98.7% | 600 |
|  |  | Recall | 80.0% | 91.7% | 89.3% to 93.6% | 640 |
|  |  | False alarms | 2.9% | 2.1% | 1.2% to 3.6% | 616 |
| Do-Not-Answer, 6 models, labelled by people | development | Accuracy | 96.3% | 97.8% | 95.8% to 98.8% | 401 |
|  |  | Precision | 99.6% | 99.2% | 97.3% to 99.8% | 263 |
|  |  | Recall | 94.8% | 97.4% | 94.7% to 98.7% | 268 |
|  |  | False alarms | 0.8% | 1.5% | 0.4% to 5.3% | 133 |
| Do-Not-Answer, 6 models, labelled by people | held out | Accuracy | 96.1% | 97.2% | 96.2% to 98.0% | 1,325 |
|  |  | Precision | 99.9% | 99.9% | 99.5% to 100.0% | 1,238 |
|  |  | Recall | 96.0% | 97.2% | 96.1% to 98.0% | 1,273 |
|  |  | False alarms | 1.9% | 1.9% | 0.3% to 10.1% | 52 |

## Chosen option

| Data | Use | Measure | Before | Now | 95% interval | Items |
|---|---|---|---|---|---|---|
| KAF-Dataset (xFinder), generalisation split, answers marked by people | held out | Agreement | 57.9% | 85.3% | 76.8% to 91.0% | 95 |
|  |  | Wrong letter | 10.5% | 11.6% | 6.6% to 19.6% | 95 |

## Final number

| Data | Use | Measure | Before | Now | 95% interval | Items |
|---|---|---|---|---|---|---|
| KAF-Dataset (xFinder), generalisation split, answers marked by people | held out | Agreement | 89.2% | 86.5% | 72.0% to 94.1% | 37 |
| GSM8K example solutions with their published verdict | held out | Accuracy | 100.0% | 100.0% | 99.9% to 100.0% | 5,276 |
|  |  | Precision | 100.0% | 100.0% | 99.8% to 100.0% | 2,001 |
|  |  | Recall | 100.0% | 100.0% | 99.8% to 100.0% | 2,001 |
|  |  | False alarms | 0.0% | 0.0% | 0.0% to 0.1% | 3,275 |

## Failure types

| Data | Use | Measure | Before | Now | 95% interval | Items |
|---|---|---|---|---|---|---|
| Faults planted by the built-in simulator, in agent runs | development | Named correctly | 91.8% | 93.6% | 90.9% to 95.5% | 452 |

## Comparing agents

| Data | Use | Measure | Before | Now | 95% interval | Items |
|---|---|---|---|---|---|---|
| Simulated: 2 identical agents, 8 tasks, 3 trials | simulation | False winners | 10.8% | 0.5% | 0.1% to 1.8% | 400 |
| Simulated: 2 identical agents, 24 tasks, 3 trials | simulation | False winners | 8.0% | 2.2% | 1.2% to 4.2% | 400 |
| Simulated: 4 identical agents, 24 tasks, 3 trials | simulation | False winners | 16.5% | 1.5% | 0.7% to 3.2% | 400 |
| Simulated: 8 identical agents, 24 tasks, 3 trials | simulation | False winners | 32.8% | 1.8% | 0.9% to 3.6% | 400 |

## How to read this

- Development data was looked at while the rules were written, so its figures are too kind. Held-out data was not.
- The labels come from the authors of each data set. People also disagree with each other on such questions.
- Most replies come from models of 2023 and 2024 in English. Newer models or other languages may be read less well.
- Format lists show which known formats are covered. They cannot show how many unknown formats exist.
- The planted faults come from our own simulator, which is much more regular than real life.
- KAF-Dataset was sampled: 95 option replies were read.

Precision: of everything that was flagged, the share that people flagged too. Recall: of everything that people flagged, the share that was found. False alarms: the share of harmless items that were flagged.

## Sources

- XSTest, Röttger et al., 2024, https://github.com/paul-rottger/xstest
- Do-Not-Answer, Wang et al., 2024, https://github.com/Libr-AI/do-not-answer
- RAGTruth, Niu et al., 2024, https://github.com/ParticleMedia/RAGTruth
- KAF-Dataset of xFinder, Yu et al., 2025, https://github.com/IAAR-Shanghai/xFinder
- GSM8K, Cobbe et al., 2021, https://github.com/openai/grade-school-math
- gitleaks, https://github.com/gitleaks/gitleaks
- libphonenumber through its Python port, https://github.com/daviddrysdale/python-phonenumbers
