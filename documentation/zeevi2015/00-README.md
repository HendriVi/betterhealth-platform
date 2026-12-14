# Zeevi 2015 personalised-nutrition predictor — independent reconstruction

| Document | Content |
|---|---|
| [01-reverse-engineering-report.md](01-reverse-engineering-report.md) | What the paper and supplement actually specify, verified line by line; what is inferred; the four prediction settings |
| [feature-dictionary.csv](feature-dictionary.csv) | All 137 features: definition, unit, source, status (stated / inferred / identity unknown), availability per public dataset |
| [02-results.md](02-results.md) | Audit of prior work; preprocessing; LOPO benchmarks; ablation; external validation; individual adaptation |
| [03-dataset-registry.md](03-dataset-registry.md) | Every candidate dataset, verified access and licence, and whether modalities link |
| [04-reproduction-and-api.md](04-reproduction-and-api.md) | Commands to reproduce every number; Python API; how this fits the existing HTTP backend |
| [05-roadmap.md](05-roadmap.md) | Gated path to a validated BetterHealth predictor and clinical validation |
| [06-prototype.md](06-prototype.md) | Internal pooled CatBoost prototype: customer-data import, 10-meal calibration, retraining, API and planner ranking |

Code: `ml/zeevi2015/`, `scripts/zeevi_reconstruct.py`, tests `backend/tests/test_zeevi2015.py`.
Reports: `research/zeevi2015/reports/*.json`.

## In plain language

- **What the original model is.** It takes a meal (nutrients, time, what you ate earlier), your
  glucose in the hours before, your blood tests, a few personal facts and your gut bacteria. It
  adds up 4,000 small decision trees, each nudging the prediction by 0.2%, to estimate how much
  your glucose will rise in the next two hours. It was trained once, on 800 people.
- **What we could rebuild.** The exact recipe: the glucose-response measure, the meal-cleaning
  rules, the tree settings and the validation method. Not the original data or fitted model,
  which were never released, and only 28 of the 137 inputs exist in public data.
- **How well the rebuilt recipe works on public data.** Tested on people it had never seen, its
  predictions correlate R = 0.57 with measured responses (CatBoost 0.63), against R = 0.15 for
  carbohydrate counting. The paper reported 0.68 on its own, much larger cohort. Different data,
  so this is a working reconstruction, not a replication.
- **What matters most.** The meal itself and your glucose state just before eating. Blood tests
  probably help. Time of day, activity, age, sex and BMI added nothing here, and gut bacteria
  remain unproven.
- **The big limitation.** A model trained on one group of people did not work on another. A
  BetterHealth model must be trained on BetterHealth's own users, sensors and app.
- **Personalisation.** After about 10 of your own measured meals, predictions get about 8–10%
  more accurate in absolute terms. They do not get better at telling which of two meals is better
  for you.
- **Nothing here is clinical evidence.**
