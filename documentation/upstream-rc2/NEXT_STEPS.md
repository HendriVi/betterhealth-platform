# NEXT STEPS

0. **Integration.** Merge with the Phase 5 implementation following
   `documentation/phase5-integration-guide.md`. Phase 5 was not available here, so its conflicts
   are not yet known. Resolve Alembic heads with a merge revision, and keep the release tests
   passing. Integrate from `backend-v0.2.0-rc2`.
   - Push the local tags `backend-v0.2.0-rc1` and `-rc2` from an environment that is allowed to create tags, or restore them from the backup's git bundle.
   - The retired fixed demo passwords are still in the public Git history. They protected only synthetic local accounts and no longer work on the development database. Rewriting history is a decision for the repository owner.

1. **Prospective pilot.** Obtain ethics approval, a medical-device/regulatory assessment, registry
   entry and a DPIA for `documentation/prospective-validation-protocol.md` (draft v0.2), and have it
   reviewed by clinicians and a biostatistician. Nothing may start before then. See
   `documentation/backend-readiness-assessment.md` for the full list of external dependencies.
2. **Replace the remaining protocol assumption with data.** The structured (0.85, Hall 2018) and
   habitual-without-spacing (0.30, BUT) fractions are now measured. The spacing-instruction value
   (0.45) remains an assumption; take it from pilot data (`ASSUMPTION_BASIS` in
   `ml/individual/protocol.py`).
   - v0.2 adopts ≥12 test meals and a low-fat reference meal; reviewers should confirm both.
   - Decide whether to keep the optional randomisation of the `recommended` versus `default`
     calibration preset (results §15: information versus burden).
3. **Population prior decision.** `population-prior-duke-but-v1` is commercially licensable but
   validates weakly; keep it uninstalled unless a research comparison needs it
   (`build_commercial_prior.py --install`). The better route is the organisation's own consented
   data. CGMacros stays research-only unless written commercial permission is obtained.
4. **Individual learning.** Re-evaluate on BetterHealth pilot data, especially beyond 40 meals
   (not evaluable in public data), and check interval calibration prospectively before any
   clinician-facing use.
5. **Timestamp quality.** quality-v2 (opt-in) and v1 trade specificity against late-logging
   sensitivity, and neither dominates (results §13). Keep v1 as the default. Start-of-meal
   confirmations now exist (`meal-timing-v1`); validate both rule sets against verified
   structured-meal start times from the pilot.
6. **Sensor switching.** Decide a policy for patients who change sensor type (recalibration is
   recommended; cross-sensor conversion failed).
7. **Literature still owed.** Full text of Ben-Yacov 2021, Howard 2020 and Wolever 2025; a complete
   PMC retrieval of Mendes-Soares 2019; update `weizmann_review` access statuses honestly.
8. **Shanghai:** re-check only if the figshare record gains an explicit licence.
9. **HPP:** pursue access only through a pheno.ai data-access agreement; keep data outside this
   repository.
10. **Allergen metadata:** complete the manual review for the Swiss V7.1 foods used in planning.
   Automatic planning stays blocked until that is done.
11. **Full stack:** re-verify the full Compose stack (Redis, object storage, frontend) against the
    new API. Add frontend views only if clinicians request them.
12. **Planning thresholds.** The reliability criterion for observed responses (CV ≤ 35%) is a
    design choice. Re-examine it with pilot reference-meal repeats before changing it.
