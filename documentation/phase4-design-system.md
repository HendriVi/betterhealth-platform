# BetterHealth interface system

Reference: the complete supplied Phase 4 visual specification. Named approved PNG/PDF mockups were not present in the attachment or repository; pixel matching is not claimed. No BEIDS archive was supplied in this phase. The input file is preserved as phase4-master-specification.md.

Tokens: warm off-white #F1ECE6; charcoal #2E2E2E; olive #3F411C; lichen #B8B799; dividers #B6A697/#DDD5CD; paper #FAF8F4. Upright system grotesk typography; Inter when available, Arial/Helvetica fallback. No externally loaded font, photography, generated anatomical illustration, gradient, decorative health score or commercial AI service. Bundled React notices are in frontend/public/third-party-notices.txt.

One React/TypeScript application supplies both interfaces. Client navigation: Today, Meals, Health, Plan, Progress, Settings. Clinician navigation: Patients, Overview, Timeline, Nutrition & CGM, Records, Hypotheses, Plan, Treatments. Identity/permissions come from the API, not a local role toggle. Mobile uses a fixed, horizontally scrollable navigation strip. Desktop uses a restrained side rail, aligned tables, dividers and two-column detail areas.

Components: Brand, Button, Field (explicit label/control association), Dialog (native focus trap/Escape), Form (pending/error state), Panel, Empty, Tag and SignalChart with a readable data table. Charts break at CGM gaps over 15 minutes and daily-series gaps over 36 hours. These are display conventions, not data imputation or clinical thresholds. Numerical missingness is shown as unavailable, never zero. Font sizes, layout and focus are centralized in frontend/src/styles.css. Reduced-motion preferences are respected.

English is the complete initial interface. German navigation and a locale preference establish an i18n foundation; clinical copy and instrument translations are not fully localized or licensed. This is not a claim of full German-language readiness.

Production assets are built by npm run build and served from the same FastAPI origin. Access/refresh credentials are HttpOnly cookies; clinical records and tokens are not stored in localStorage. Only the language preference is stored there. The manifest supplies a standalone mobile shell; offline health-record storage, push notifications and native HealthKit/Health Connect clients are not implemented.

Actual desktop/mobile screenshots are in documentation/screenshots. Automated axe checks passed for the tested screens, including client desktop/mobile, clinician overview and external membership. This is not a complete manual WCAG audit or a pixel-comparison against missing assets.
