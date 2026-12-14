import { useState } from "react";
import { api, date, download, number } from "./api";
import {
  Button,
  ArrowIcon,
  Dialog,
  Empty,
  Field,
  Form,
  Panel,
  SignalChart,
  Tag,
} from "./components";
import type { Data, Meal, Patient, Plan } from "./types";
import Billing from "./Billing";
import Precision from "./precision/Precision";
import WeeklyPlan, { type WeeklyContent } from "./precision/WeeklyPlan";
export function PlanDetails({
  plan,
  clinical = false,
}: {
  plan: Plan;
  clinical?: boolean;
}) {
  if (plan.content.version === "planner-v1" && Array.isArray(plan.content.days))
    return (
      <div className="plan-detail">
        <div className="section-heading">
          <h3>{plan.strategy.replaceAll("_", " ")} nutrition</h3>
          <Tag>
            {plan.status} · v{plan.version}
          </Tag>
        </div>
        <WeeklyPlan
          content={plan.content as unknown as WeeklyContent}
          clinical={clinical}
        />
      </div>
    );
  const content = plan.content as {
    items?: { id: string; name: string; grams: number }[];
    nutrients?: Record<string, number>;
    rationale?: string;
    uncertainty?: string;
    meal_allocation?: {
      name: string;
      items: { id: string; name: string; grams: number }[];
    }[];
  };
  return (
    <div className="plan-detail">
      <div className="section-heading">
        <h3>{plan.strategy.replaceAll("_", " ")} nutrition</h3>
        <Tag>
          {plan.status} · v{plan.version}
        </Tag>
      </div>
      <p>{content.rationale}</p>
      {content.meal_allocation?.map((m) => (
        <div className="meal-allocation" key={m.name}>
          <span className="eyebrow">{m.name.toUpperCase()}</span>
          {m.items.map((i, n) => (
            <p key={i.id || n}>
              {i.name} <strong>{number(i.grams, 0)} g</strong>
            </p>
          ))}
        </div>
      ))}
      <div className="metric-strip">
        {Object.entries(content.nutrients || {})
          .filter(([k]) => clinical || k !== "energy")
          .map(([k, v]) => (
            <div key={k}>
              <span>{k}</span>
              <strong>
                {number(v)} <small>{k === "energy" ? "kcal" : "g"}</small>
              </strong>
            </div>
          ))}
      </div>
      <p className="fine">{content.uncertainty}</p>
    </div>
  );
}
export default function Client({
  page,
  data,
  patient,
  navigate,
  open,
  saved,
}: {
  page: string;
  data: Data;
  patient: Patient;
  navigate: (page: string) => void;
  open: (kind: string, meal?: Meal) => void;
  saved: () => void;
}) {
  const [section, setSection] = useState("Laboratory"),
    [consentDialog, setConsentDialog] = useState(false),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState("");
  const ws = data.workspace,
    pid = patient.id;
  const latest = data.episodes[0];
  const plans = ws?.plans.items.filter((p) => p.status === "approved") || [];
  const cards = [
    ["Meals", data.meals.items.length, "logged entries"],
    ["Sleep", data.progress.sleep_hours?.at(-1)?.value, "hours, last recorded"],
    ["Energy", data.progress.energy?.at(-1)?.value, "/10, self-reported"],
  ];
  if (page === "today")
    return (
      <>
        <div className="welcome-line">
          <p>Nutrition, rhythm and care — in one place.</p>
          <Tag>
            {latest
              ? latest.state.replaceAll("_", " ")
              : "Your personal baseline"}
          </Tag>
        </div>
        <div className="today-grid">
          <section className="next-step">
            <p className="eyebrow">YOUR NEXT STEP</p>
            <h2>
              {!ws?.onboarding
                ? "Start with your story"
                : latest?.state === "baseline_collecting"
                  ? "Keep your usual rhythm"
                  : "Make space for your daily check-in"}
            </h2>
            <p>
              {!ws?.onboarding
                ? "Tell us about your goals, health and daily life. Your clinical team can review your intake."
                : "Log your habitual meals and daily context. A useful baseline reflects your real life."}
            </p>
            <Button onClick={() => open(!ws?.onboarding ? "intake" : "meal")}>
              {!ws?.onboarding ? "Complete intake" : "Log a meal"} <ArrowIcon />
            </Button>
            <div className="next-step-bottom">
              <span>
                {latest
                  ? "Review " + date(latest.review_at)
                  : "Your records stay yours"}
              </span>
              <span className="status-dot" aria-hidden="true" />
            </div>
          </section>
          <Panel
            title="A moment for you"
            aside={<span className="fine">ABOUT 30 SECONDS</span>}
          >
            <p>How are your mood, energy, focus and recovery today?</p>
            <div className="checkin-visual" aria-hidden="true">
              <span>Low</span>
              {[1, 2, 3, 4, 5].map((i) => (
                <i key={i} />
              ))}
              <span>High</span>
            </div>
            <Button secondary onClick={() => open("checkin")}>
              Daily check-in
            </Button>
            <p className="fine">Fixed 0–10 anchors · subjective experience</p>
          </Panel>
        </div>
        <div className="metric-strip overview-metrics">
          {cards.map(([label, value, description]) => (
            <div key={String(label)}>
              <span>{label}</span>
              <strong>{number(value, 1)}</strong>
              <small>{description}</small>
            </div>
          ))}
        </div>
        <Panel title="Your daily essentials">
          <div className="action-list">
            {[
              [
                "01",
                "Nutrition",
                "Record a meal as you ate it.",
                "Log a meal",
                "meal",
              ],
              [
                "02",
                "Movement",
                "Record activity that fits your day.",
                "Log movement",
                "activity",
              ],
              [
                "03",
                "Sleep",
                "Keep a simple record of your sleep.",
                "Log sleep",
                "sleep",
              ],
              [
                "04",
                "Your care plan",
                plans.length
                  ? "Your reviewed nutrition plan is available."
                  : "Your clinician has not approved a plan yet.",
                "View plan",
                "plan",
              ],
            ].map(([n, title, copy, button, action]) => (
              <div className="action-row" key={n}>
                <span className="row-number">{n}</span>
                <div>
                  <h3>{title}</h3>
                  <p>{copy}</p>
                </div>
                <button
                  className="text-button"
                  onClick={() =>
                    action === "plan" ? navigate("plan") : open(action)
                  }
                >
                  {button} <span aria-hidden="true">→</span>
                </button>
              </div>
            ))}
          </div>
        </Panel>
      </>
    );
  if (page === "meals")
    return (
      <>
        <div className="welcome-line">
          <p>Your food, portions and observed responses. No food scores.</p>
          <Button onClick={() => open("meal")}>Log a meal +</Button>
        </div>
        {data.meals.items.length === 0 ? (
          <Empty>
            No meals logged yet. Start with a meal you actually ate; a sensor is
            optional.
          </Empty>
        ) : (
          <div className="meal-list">
            {[...data.meals.items].reverse().map((m) => (
              <article className="meal-row" key={m.id}>
                <div className="meal-date">
                  <strong>
                    {new Date(m.at).toLocaleTimeString("en-CH", {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </strong>
                  <span>{date(m.at)}</span>
                </div>
                <div className="meal-body">
                  <h2>{m.items.map((i) => i.name).join(" + ")}</h2>
                  <p>
                    {m.items.map((i) => `${number(i.grams, 0)} g`).join(" · ")}{" "}
                    · {m.preparation}
                  </p>
                  <div className="inline-nutrients">
                    {["carbohydrate", "protein", "fat", "fiber"].map((k) => (
                      <span key={k}>
                        {k}{" "}
                        <strong>
                          {number(m.nutrients[k]?.value)}{" "}
                          {m.nutrients[k]?.unit || ""}
                        </strong>
                      </span>
                    ))}
                  </div>
                  <details>
                    <summary>Observed glucose response</summary>
                    {m.response.status === "ok" ? (
                      <>
                        <div className="response-summary">
                          <span>
                            2-hour positive iAUC{" "}
                            <strong>
                              {number(m.response.iauc)} mmol/L·min
                            </strong>
                          </span>
                          <span>
                            Peak{" "}
                            <strong>
                              {number(m.response.peak_mmol_l)} mmol/L
                            </strong>
                          </span>
                          <span>
                            Comparable repeats{" "}
                            <strong>
                              {data.meals.groups[m.group]?.repeat_count || 1}
                            </strong>
                          </span>
                        </div>
                        <SignalChart
                          points={m.glucose}
                          label="Measured meal glucose response"
                        />
                        {data.meals.groups[m.group]?.sd_iauc !== null && (
                          <p>
                            Repeat variability (SD):{" "}
                            {number(data.meals.groups[m.group]?.sd_iauc)}{" "}
                            mmol/L·min.
                          </p>
                        )}
                        <p className="fine">
                          Measured on {date(m.at)} · {m.source}. These
                          observations do not predict your next response.
                        </p>
                      </>
                    ) : (
                      <Empty>
                        {m.response.status.replaceAll("_", " ")}. No response
                        metric is shown. A complete, non-overlapping CGM window
                        is required.
                      </Empty>
                    )}
                  </details>
                </div>
                <button className="text-button" onClick={() => open("meal", m)}>
                  Repeat / edit
                </button>
              </article>
            ))}
          </div>
        )}
        <Precision pid={pid} data={data} saved={saved} />
      </>
    );
  if (page === "health")
    return (
      <>
        <p className="page-intro">
          Your records, with source and measurement context. An unreviewed
          result is not a clinical interpretation.
        </p>
        <div
          className="subnav"
          role="group"
          aria-label="Health record sections"
        >
          {[
            "Laboratory",
            "Medications",
            "Sleep & activity",
            "Assessments",
            "Neurophysiology",
          ].map((s) => (
            <button
              key={s}
              onClick={() => setSection(s)}
              aria-pressed={section === s}
            >
              {s}
            </button>
          ))}
        </div>
        {section === "Laboratory" ? (
          <Panel
            title="Bloodwork"
            aside={<Tag>{data.labs.length} records</Tag>}
          >
            {data.labs.length ? (
              <div className="table-scroll">
                <table>
                  <caption className="sr-only">Laboratory results</caption>
                  <thead>
                    <tr>
                      <th>Measurement</th>
                      <th>Result</th>
                      <th>Collection date</th>
                      <th>Source / quality</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.labs.map((r) => (
                      <tr key={r.id}>
                        <th scope="row">{r.code.replaceAll("_", " ")}</th>
                        <td>
                          {number(r.value, 2)} {r.unit}
                        </td>
                        <td>{date(r.measured_at)}</td>
                        <td>
                          {r.source} · {r.quality}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Empty>
                No blood results available. Outside results can be imported and
                reviewed by your clinician; a purchase is not required.
              </Empty>
            )}
            <p className="fine">
              Reference intervals and collection conditions belong to the
              original laboratory report. Ask your clinician about
              interpretation.
            </p>
          </Panel>
        ) : section === "Medications" ? (
          <Panel
            title="Medication diary"
            aside={
              <Button secondary onClick={() => open("medication")}>
                Add medication
              </Button>
            }
          >
            <p>
              Existing treatment only. Do not start, stop or change medication
              based on this diary.
            </p>
            {data.medications.map((r) => (
              <div className="record-row" key={r.id}>
                <div>
                  <h3>{String(r.name)}</h3>
                  <p>
                    {number(r.dose)} {String(r.unit || "")} · started{" "}
                    {date(String(r.started_at))}
                  </p>
                </div>
                <Tag>{String(r.source)}</Tag>
              </div>
            ))}
            {!data.medications.length && <Empty>No medication records.</Empty>}
            <Button secondary onClick={() => open("medication_adherence")}>
              Record adherence or a change
            </Button>
          </Panel>
        ) : section === "Sleep & activity" ? (
          <div className="two-columns">
            <Panel title="Sleep">
              <SignalChart
                points={(data.progress.sleep_hours || []).map((r) => [
                  r.measured_at,
                  r.value,
                ])}
                label="Sleep duration"
                unit="hours"
              />
              <Button secondary onClick={() => open("sleep")}>
                Log sleep
              </Button>
            </Panel>
            <Panel title="Movement">
              <SignalChart
                points={(data.progress.activity_minutes || []).map((r) => [
                  r.measured_at,
                  r.value,
                ])}
                label="Physical activity"
                unit="minutes"
              />
              <Button secondary onClick={() => open("activity")}>
                Log movement
              </Button>
            </Panel>
          </div>
        ) : section === "Assessments" ? (
          <Panel title="Assessments and check-ins">
            {data.assessments.map((r) => (
              <div className="record-row" key={r.id}>
                <div>
                  <h3>{String(r.instrument)}</h3>
                  <p>
                    {date(String(r.completed_at))} · {String(r.version)}
                  </p>
                </div>
                <span>
                  {r.score === null
                    ? "Individual items recorded"
                    : number(r.score)}
                </span>
              </div>
            ))}
            <p className="fine">
              Questionnaire results are symptom measurements, not diagnoses.
              Your clinician selects standardized follow-up instruments.
            </p>
            <Button secondary onClick={() => open("checkin")}>
              Daily check-in
            </Button>
          </Panel>
        ) : (
          <Panel title="Reviewed neurophysiology">
            {ws?.neurophysiology.length ? (
              ws.neurophysiology.map((r) => (
                <div key={r.id} className="record-row">
                  <span>
                    {String(r.modality)} · {date(String(r.measured_at))}
                  </span>
                  <Tag>{String(r.validation_status).replaceAll("_", " ")}</Tag>
                </div>
              ))
            ) : (
              <Empty>
                No reviewed neurophysiology available. This assessment is
                optional and is not required for daily logging.
              </Empty>
            )}
            <p className="fine">
              Human-reviewed descriptive measurements are not validated disease
              classifiers or a brain-age score.
            </p>
          </Panel>
        )}
      </>
    );
  if (page === "plan")
    return (
      <>
        <p className="page-intro">
          Your clinician-approved nutrition and care. New drafts stay with your
          clinical team until reviewed.
        </p>
        {plans.length ? (
          plans.map((p) => (
            <Panel key={p.id} title={"Approved " + date(p.created_at)}>
              <PlanDetails plan={p} />
            </Panel>
          ))
        ) : (
          <Empty>
            Your clinical plan is awaiting review. No unapproved prescription or
            experimental prediction is shown.
          </Empty>
        )}
        <div className="two-columns">
          <Panel title="Follow-up">
            <p>
              {latest
                ? "Your next episode review is " + date(latest.review_at) + "."
                : "No review date has been set."}
            </p>
            {ws?.treatments.map((r) => (
              <div className="record-row" key={r.id}>
                <span>{String(r.kind)}</span>
                <span>{date(String(r.started_at))}</span>
              </div>
            ))}
          </Panel>
          <Panel title="Make your plan work for you">
            <p>
              Record adherence, practical difficulties or adverse effects for
              review.
            </p>
            <Button secondary onClick={() => open("plan_adherence")}>
              Record plan feedback
            </Button>
            <button
              className="text-button"
              onClick={() => open("adverse_event")}
            >
              Report an issue
            </button>
          </Panel>
        </div>
      </>
    );
  if (page === "progress")
    return (
      <>
        <p className="page-intro">
          Actual trajectories, with dates and units. Changes may reflect several
          treatments and life circumstances.
        </p>
        <div className="two-columns">
          {[
            ["energy", "Energy", "score /10"],
            ["fatigue", "Fatigue", "score /10"],
            ["sleep_hours", "Sleep", "hours"],
            ["activity_minutes", "Movement", "minutes"],
          ].map(([code, title, unit]) => (
            <Panel key={code} title={title}>
              <SignalChart
                points={(data.progress[code] || []).map((r) => [
                  r.measured_at,
                  r.value,
                ])}
                label={title}
                unit={unit}
              />
            </Panel>
          ))}
        </div>
        <Panel title="Your assessment journey">
          {data.episodes.length ? (
            data.episodes.map((e) => (
              <div className="record-row" key={e.id}>
                <div>
                  <h3>{e.goal}</h3>
                  <p>Review {date(e.review_at)}</p>
                </div>
                <Tag>{e.state.replaceAll("_", " ")}</Tag>
              </div>
            ))
          ) : (
            <Empty>No clinical episode configured.</Empty>
          )}
          <p className="fine">
            Before/after changes do not establish treatment causation or
            rejuvenation.
          </p>
        </Panel>
      </>
    );
  return (
    <>
      <Panel title="Consent and your records">
        <p>Research participation is optional and separate from your care.</p>
        <div className="record-row">
          <span>Research consent</span>
          <Tag>
            {data.consents.filter((r) => r.kind === "research").at(-1)?.granted
              ? "Granted"
              : "Not granted"}
          </Tag>
        </div>
        <Button secondary onClick={() => setConsentDialog(true)}>
          Manage consent
        </Button>
        <button
          className="text-button"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              const r = await api("/patients/" + pid + "/export");
              download(r, "betterhealth-records.json");
              setNotice("Your authorized records export is ready.");
            } catch (e) {
              setNotice((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          Export my records
        </button>
        <button
          className="text-button"
          onClick={async () => {
            await api("/patients/" + pid + "/deletion-request", "POST");
            setNotice(
              "Deletion review requested. Retention and legal obligations are reviewed before erasure.",
            );
          }}
        >
          Request deletion review
        </button>
        <button className="text-button" onClick={() => open("intake")}>
          Update intake
        </button>
        {notice && (
          <p role="status" className="notice">
            {notice}
          </p>
        )}
      </Panel>
      <Billing pid={pid} data={data} saved={saved} />
      <Panel title="Support">
        <p>
          For questions about your plan or results, contact your responsible
          clinical service through its agreed contact channel. No staffed
          messaging service is connected in this demo.
        </p>
        <p className="fine">
          Not continuously monitored. For immediate danger, contact local
          emergency services.
        </p>
      </Panel>
      {consentDialog && (
        <Dialog
          title="Your consent choices"
          close={() => setConsentDialog(false)}
        >
          <Form
            label="Save research consent"
            onSave={async (f) => {
              await api("/consents?patient_id=" + pid, "POST", {
                kind: "research",
                granted: f.get("research") === "on",
                version: "phase4-v1",
              });
              setConsentDialog(false);
              saved();
            }}
          >
            <label className="check">
              <input
                type="checkbox"
                name="research"
                defaultChecked={Boolean(
                  data.consents.filter((r) => r.kind === "research").at(-1)
                    ?.granted,
                )}
              />{" "}
              Allow separately governed research use. This does not
              automatically train or deploy a model.
            </label>
          </Form>
          <Form
            label="Withdraw data-processing consent"
            onSave={async (f) => {
              if (f.get("withdraw") === "on") {
                await api("/consents?patient_id=" + pid, "POST", {
                  kind: "data_processing",
                  granted: false,
                  version: "phase4-v1",
                });
                setConsentDialog(false);
                saved();
              }
            }}
          >
            <label className="check">
              <input type="checkbox" name="withdraw" required /> Stop processing
              my health data. Existing records remain available through export;
              clinical retention requires review.
            </label>
          </Form>
          <p className="fine">
            Withdrawal blocks new unauthorized research use and invalidates
            affected learning candidates. Your care and record access do not
            depend on research participation.
          </p>
        </Dialog>
      )}
    </>
  );
}
