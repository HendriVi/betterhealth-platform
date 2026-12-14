import Timeline from "./Timeline";
import Precision from "./precision/Precision";
import Evidence from "./Evidence";
import { useState } from "react";
import { api, date, download, number, stamp } from "./api";
import { Button, Dialog, Empty, Field, Form, Panel, Tag } from "./components";
import { PlanDetails } from "./Client";
import type { Data, Food, Patient, Row } from "./types";
export default function Clinical({
  page,
  data,
  patient,
  patients,
  select,
  saved,
  open,
}: {
  page: string;
  data: Data;
  patient: Patient;
  patients: Patient[];
  select: (id: string) => void;
  saved: () => void;
  open: (kind: string) => void;
}) {
  const [dialog, setDialog] = useState(""),
    [note, setNote] = useState(""),
    [foodOptions, setFoodOptions] = useState<Food[]>([]);
  const pid = patient.id,
    ws = data.workspace,
    episode = data.episodes[0];
  const states = [
    "invited",
    "consented",
    "intake_complete",
    "baseline_collecting",
    "data_review",
    "plan_draft",
    "clinician_approved",
    "intervention_active",
    "reassessment_due",
    "maintenance",
    "closed",
  ];
  const run = async (
    action: () => Promise<unknown>,
    message = "Saved and audited",
  ) => {
    try {
      await action();
      setNote(message);
      saved();
    } catch (e) {
      setNote((e as Error).message);
    }
  };
  const launchPlan = async () => {
    try {
      const r = await api<{ items: Food[] }>(
        "/foods?limit=200&reviewed_for_planning=true",
      );
      setFoodOptions(r.items.filter((f) => f.allergen_reviewed));
      setDialog("plan");
    } catch (e) {
      setNote((e as Error).message);
    }
  };
  return (
    <>
      {note && (
        <p className="notice" role="status">
          {note}
        </p>
      )}
      {page === "patients" ? (
        <>
          <Panel
            title="Assigned patients"
            aside={
              <Button secondary onClick={() => setDialog("invite")}>
                Invite a patient
              </Button>
            }
          >
            <div className="table-scroll">
              <table>
                <caption className="sr-only">Authorized patient list</caption>
                <thead>
                  <tr>
                    <th>Patient</th>
                    <th>Age</th>
                    <th>Data mode</th>
                    <th>Open record</th>
                  </tr>
                </thead>
                <tbody>
                  {patients.map((p) => (
                    <tr key={p.id}>
                      <th scope="row">{p.label}</th>
                      <td>{p.age}</td>
                      <td>
                        {p.synthetic
                          ? "Synthetic"
                          : "Clinical release required"}
                      </td>
                      <td>
                        <button
                          className="text-button"
                          onClick={() => select(p.id)}
                        >
                          Open workspace →
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      ) : page === "overview" ? (
        <>
          <div className="clinical-summary">
            <div>
              <p className="eyebrow">ASSESSMENT EPISODE</p>
              <h2>{episode?.goal || "Define a focused clinical question"}</h2>
              <p>
                {episode
                  ? "Review " + date(episode.review_at)
                  : "No assessment episode has been configured."}
              </p>
            </div>
            <Tag>{episode?.state.replaceAll("_", " ") || "Not started"}</Tag>
            <Button secondary onClick={() => setDialog("episode")}>
              Configure episode
            </Button>
          </div>
          {episode && (
            <Panel title="Assessment pathway">
              <ol className="episode-path">
                {states.map((s, i) => (
                  <li key={s} className={s === episode.state ? "current" : ""}>
                    <span>{String(i + 1).padStart(2, "0")}</span>
                    {s.replaceAll("_", " ")}
                  </li>
                ))}
              </ol>
              <Form
                label="Update episode"
                onSave={async (f) => {
                  await api(
                    "/product/episodes/" + episode.id + "/transition",
                    "POST",
                    {
                      state: f.get("state"),
                      version: episode.version,
                      reason: f.get("reason"),
                    },
                  );
                  saved();
                }}
              >
                <div className="form-grid">
                  <Field label="Next state">
                    <select
                      name="state"
                      defaultValue={
                        states[states.indexOf(episode.state) + 1] || "paused"
                      }
                    >
                      {states
                        .filter((s) => s !== "invited")
                        .concat(["paused", "withdrawn"])
                        .map((s) => (
                          <option key={s} value={s}>
                            {s.replaceAll("_", " ")}
                          </option>
                        ))}
                    </select>
                  </Field>
                  <Field label="Reason and review reference">
                    <input name="reason" minLength={10} required />
                  </Field>
                </div>
              </Form>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Measurement</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(episode.requirements).map(([k, v]) => (
                      <tr key={k}>
                        <th scope="row">{k}</th>
                        <td>{v.replaceAll("_", " ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}
          <div className="two-columns">
            <Panel title="Intake">
              <p>
                {ws?.onboarding
                  ? "Intake recorded; verify the exact version before clinical interpretation."
                  : "Intake is missing."}
              </p>
              <Button secondary onClick={() => open("intake")}>
                Record / revise intake
              </Button>
              {ws?.onboarding && (
                <button
                  className="text-button"
                  onClick={() =>
                    void run(() =>
                      api(
                        "/onboarding/" + ws.onboarding!.id + "/verify",
                        "POST",
                      ),
                    )
                  }
                >
                  Verify intake version
                </button>
              )}
            </Panel>
            <Panel title="Review queue">
              {ws?.safety_review_queue?.map((flag) => (
                <div className="record-row" key={flag.id}>
                  <div>
                    <h3>Psychiatric response awaiting review</h3>
                    <p>
                      Review the assessment and arrange appropriate follow-up.
                      This service is not continuously monitored.
                    </p>
                  </div>
                  <button
                    className="text-button"
                    onClick={() =>
                      void run(
                        () =>
                          api(
                            "/assessments/escalations/" +
                              flag.id +
                              "/acknowledge",
                            "POST",
                          ),
                        "Clinical review acknowledgment recorded",
                      )
                    }
                  >
                    Record clinical follow-up
                  </button>
                </div>
              ))}
              {data.diary
                .filter((d) => d.status === "needs_review")
                .map((d) => (
                  <div className="record-row" key={d.id}>
                    <div>
                      <h3>Adverse event · {date(d.measured_at)}</h3>
                      <p>{String(d.details.note)}</p>
                    </div>
                    <button
                      className="text-button"
                      onClick={() =>
                        void run(() =>
                          api("/product/diary/" + d.id + "/review", "POST", {
                            reference:
                              "Clinician reviewed care issue; follow-up documented",
                          }),
                        )
                      }
                    >
                      Acknowledge
                    </button>
                  </div>
                ))}
              {!data.diary.some((d) => d.status === "needs_review") && (
                <Empty>
                  No open diary flags. This does not establish absence of risk.
                </Empty>
              )}
              <p className="fine">
                No continuous monitoring or external notification service is
                connected.
              </p>
            </Panel>
          </div>
          <Panel title="Clinical package">
            <Form
              label="Assign package entitlement"
              onSave={async (f) => {
                await api("/commerce/patients/" + pid + "/packages", "POST", {
                  days: Number(f.get("days")),
                  coverage: f.get("cgm") === "on" ? ["cgm-profile"] : [],
                  reference: f.get("reference"),
                });
                saved();
              }}
            >
              <div className="form-grid">
                <Field label="Coverage duration (days)">
                  <input
                    name="days"
                    type="number"
                    min="1"
                    max="366"
                    defaultValue="90"
                    required
                  />
                </Field>
                <Field label="Package / contract reference">
                  <input name="reference" minLength={10} required />
                </Field>
              </div>
              <label className="check">
                <input type="checkbox" name="cgm" /> This sandbox package
                includes the CGM profiling offer. Do not assume laboratory costs
                are included.
              </label>
            </Form>
          </Panel>
        </>
      ) : page === "timeline" ? (
        <Timeline pid={pid} />
      ) : page === "nutrition" ? (
        <>
          <Panel
            title="Observed meal response"
            aside={
              <Button secondary onClick={() => setDialog("cgm")}>
                Import CGM CSV
              </Button>
            }
          >
            <p>
              Positive-only, baseline-relative 0–120 minute iAUC. No incomplete
              or overlapping window is scored.
            </p>
            <div className="table-scroll">
              <table>
                <caption className="sr-only">Measured meal comparisons</caption>
                <thead>
                  <tr>
                    <th>Meal / date</th>
                    <th>Observed iAUC</th>
                    <th>Repeated meals</th>
                    <th>Within-person SD</th>
                    <th>Quality</th>
                  </tr>
                </thead>
                <tbody>
                  {[...data.meals.items].reverse().map((m) => (
                    <tr key={m.id}>
                      <th scope="row">
                        {m.items.map((i) => i.name).join(" + ")}
                        <small>{date(m.at)}</small>
                      </th>
                      <td>
                        {m.response.status === "ok"
                          ? number(m.response.iauc) + " mmol/L·min"
                          : "Unavailable"}
                      </td>
                      <td>{data.meals.groups[m.group]?.repeat_count || 0}</td>
                      <td>{number(data.meals.groups[m.group]?.sd_iauc)}</td>
                      <td>{m.response.status.replaceAll("_", " ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
          <Precision pid={pid} data={data} clinical saved={saved} />
          <Panel title="Conventional comparator">
            <p>
              Use clinically configured energy and nutrient requirements,
              preferences and hard allergy constraints. Do not equate lower
              glucose exposure with adequate nutrition.
            </p>
            <Button onClick={() => void launchPlan()}>
              Draft a nutrition plan
            </Button>
          </Panel>
        </>
      ) : page === "records" ? (
        <>
          <Panel
            title="Laboratory records"
            aside={
              <Button secondary onClick={() => setDialog("lab")}>
                Enter outside bloodwork
              </Button>
            }
          >
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Measurement</th>
                    <th>Result</th>
                    <th>Collection</th>
                    <th>Source / quality</th>
                    <th>Review</th>
                  </tr>
                </thead>
                <tbody>
                  {data.labs.map((r) => (
                    <tr key={r.id}>
                      <th scope="row">{r.code}</th>
                      <td>
                        {number(r.value, 2)} {r.unit}
                      </td>
                      <td>{date(r.measured_at)}</td>
                      <td>
                        {r.source} / {r.quality}
                      </td>
                      <td>
                        <button
                          className="text-button"
                          onClick={() =>
                            void run(
                              () =>
                                api(
                                  "/product/laboratory/" + r.id + "/verify",
                                  "POST",
                                  {
                                    reference:
                                      "Clinician manually checked collection, method, units and source report",
                                  },
                                ),
                              "Laboratory source verification saved",
                            )
                          }
                        >
                          Verify source
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
          <div className="two-columns">
            <Panel title="Medication history">
              {data.medications.map((r) => (
                <div className="record-row" key={r.id}>
                  <span>
                    {String(r.name)} · {number(r.dose)} {String(r.unit)}
                  </span>
                  <span>{date(String(r.started_at))}</span>
                </div>
              ))}
              <Button secondary onClick={() => open("medication")}>
                Record medication
              </Button>
            </Panel>
            <Panel title="Optional profiling">
              <p>
                Microbiome, HRV and neurophysiology are indication-dependent.
                Unavailable tests remain unavailable.
              </p>
              <Button secondary onClick={() => setDialog("microbiome")}>
                Import microbiome profile
              </Button>
              <button
                className="text-button"
                onClick={() => setDialog("neuro")}
              >
                Enter processed HRV
              </button>
              {ws?.neurophysiology.map((r) => (
                <div className="record-row" key={r.id}>
                  <span>
                    {String(r.modality)} · {String(r.validation_status)}
                  </span>
                  <button
                    className="text-button"
                    onClick={() =>
                      void run(() =>
                        api(
                          "/neurotechnology/recordings/" + r.id + "/review",
                          "POST",
                          {
                            review_reference:
                              "Clinician reviewed measurement provenance, method and quality",
                          },
                        ),
                      )
                    }
                  >
                    Review measurement
                  </button>
                </div>
              ))}
            </Panel>
          </div>
          <Panel title="Manual diagnostic fulfillment">
            {data.orders.map((o) => (
              <div className="record-row" key={o.id}>
                <Tag>{o.state}</Tag>
                <span>Sandbox request · {o.id.slice(0, 8)}</span>
                <Form
                  label="Record fulfillment"
                  onSave={async (f) => {
                    await api("/commerce/orders/" + o.id + "/fulfill", "POST", {
                      state: f.get("state"),
                      reference: f.get("reference"),
                      result_observation_ids: data.labs.map((r) => r.id),
                    });
                    saved();
                  }}
                >
                  <Field label="Fulfillment state">
                    <select name="state">
                      {[
                        "authorized",
                        "scheduled",
                        "collected",
                        "received",
                        "verified",
                        "reviewed",
                        "released",
                        "cancelled",
                        "failed",
                      ].map((s) => (
                        <option key={s}>{s}</option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Manual verification / partner reference">
                    <input name="reference" minLength={10} required />
                  </Field>
                </Form>
              </div>
            ))}
            {!data.orders.length && (
              <Empty>
                No diagnostic requests. No laboratory integration is active.
              </Empty>
            )}
          </Panel>
        </>
      ) : page === "hypotheses" ? (
        <>
          <Panel
            title="Competing explanations"
            aside={
              <div className="button-group">
                <Evidence />
                <Button secondary onClick={() => setDialog("hypothesis")}>
                  Record a hypothesis
                </Button>
              </div>
            }
          >
            <p>
              Compare supporting and conflicting observations. Qualitative
              formulations do not establish a cause or a diagnosis.
            </p>
            {ws?.health_model.hypotheses.map((h) => (
              <article className="hypothesis" key={h.id}>
                <div className="section-heading">
                  <h3>{String(h.family)}</h3>
                  <Tag>
                    {String(h.status)} · v{String(h.version)}
                  </Tag>
                </div>
                <p>{String(h.statement)}</p>
                {Boolean(h.evidence) && (
                  <dl>
                    {Object.entries(h.evidence as Record<string, unknown>)
                      .filter(([k]) =>
                        [
                          "uncertainty",
                          "discriminating_measure",
                          "supporting_observation_ids",
                          "counterevidence_observation_ids",
                          "evidence_ids",
                          "cost_burden",
                        ].includes(k),
                      )
                      .map(([k, v]) => (
                        <div key={k}>
                          <dt>{k.replaceAll("_", " ")}</dt>
                          <dd>
                            {Array.isArray(v)
                              ? v.length
                                ? v.map(String).join(", ")
                                : "None recorded"
                              : String(v)}
                          </dd>
                        </div>
                      ))}
                  </dl>
                )}
                <p className="fine">
                  Author {String(h.author_id)} · experimental formulation, not
                  calibrated diagnostic probability.
                </p>
              </article>
            ))}
            {!ws?.health_model.hypotheses.length && (
              <Empty>
                No competing hypotheses recorded. Include non-metabolic and
                unknown explanations where relevant.
              </Empty>
            )}
          </Panel>
        </>
      ) : page === "plan" ? (
        <>
          <Panel
            title="Nutrition plan versions"
            aside={
              <Button onClick={() => void launchPlan()}>Draft plan</Button>
            }
          >
            {ws?.plans.items.map((p) => (
              <article className="plan-version" key={p.id}>
                <PlanDetails plan={p} clinical />
                {p.status === "draft" && (
                  <Form
                    label="Approve exact plan version"
                    onSave={async (f) => {
                      await api(
                        "/nutrition/plans/" + p.id + "/approve",
                        "POST",
                        { rationale: f.get("rationale") },
                      );
                      saved();
                    }}
                  >
                    <Field label="Clinical rationale, adequacy and contraindication review">
                      <textarea name="rationale" minLength={10} required />
                    </Field>
                  </Form>
                )}
              </article>
            ))}
            {!ws?.plans.items.length && (
              <Empty>No draft or approved plans.</Empty>
            )}
          </Panel>
        </>
      ) : (
        <>
          <Panel
            title="Treatment exposure"
            aside={
              <Button secondary onClick={() => setDialog("treatment")}>
                Record session
              </Button>
            }
          >
            {ws?.treatments.map((r) => (
              <div className="record-row" key={r.id}>
                <div>
                  <h3>{String(r.kind)}</h3>
                  <p>
                    {date(String(r.started_at))} · adherence{" "}
                    {r.adherence === null
                      ? "not recorded"
                      : number(Number(r.adherence) * 100) + "%"}
                  </p>
                  {Boolean(r.adverse_effects) && (
                    <p className="notice">
                      Adverse effects: {String(r.adverse_effects)}
                    </p>
                  )}
                </div>
                <Tag>Recorded exposure</Tag>
              </div>
            ))}
            <p className="fine">
              Clinically prescribed treatments only. No stimulation parameters,
              medication doses or treatment choices are generated.
            </p>
          </Panel>
          <Panel title="Patient report">
            <Button
              secondary
              onClick={() =>
                void run(async () => {
                  download(
                    await api("/patients/" + pid + "/export"),
                    "betterhealth-patient-report.json",
                  );
                }, "Authorized export created")
              }
            >
              Export patient records
            </Button>
            <button
              className="text-button"
              onClick={() => open("adverse_event")}
            >
              Record adverse event
            </button>
          </Panel>
        </>
      )}
      {dialog && (
        <Dialog
          title={
            {
              episode: "Configure assessment episode",
              plan: "Draft conventional nutrition plan",
              lab: "Enter outside bloodwork",
              cgm: "Import CGM measurements",
              hypothesis: "Record competing explanation",
              treatment: "Record prescribed treatment",
              invite: "Invite and assign a patient",
              microbiome: "Import laboratory microbiome profile",
              neuro: "Record processed HRV",
            }[dialog] || "Clinical record"
          }
          close={() => setDialog("")}
        >
          <Form
            label={
              dialog === "invite"
                ? "Create patient and invitation"
                : "Save record"
            }
            onSave={async (f) => {
              if (dialog === "episode") {
                const revise = episode && f.get("revise");
                await api(
                  revise
                    ? "/product/episodes/" +
                        episode.id +
                        "?expected_version=" +
                        episode.version
                    : "/product/patients/" + pid + "/episodes",
                  revise ? "PATCH" : "POST",
                  {
                    goal: f.get("goal"),
                    review_at: new Date(String(f.get("review"))).toISOString(),
                    requirements: {
                      ...(revise ? episode.requirements : {}),
                      laboratory: String(f.get("lab_status")),
                      CGM: String(f.get("cgm_status")),
                      microbiome:
                        episode?.requirements.microbiome || "not_ordered",
                    },
                    challenges: revise ? episode.challenges : [],
                  },
                );
              } else if (dialog === "plan") {
                await api("/nutrition/plans?patient_id=" + pid, "POST", {
                  food_ids: f.getAll("foods"),
                  strategy: "maintenance",
                  days: Number(f.get("days")),
                  energy_min: Number(f.get("min")),
                  energy_max: Number(f.get("max")),
                  protein_min: Number(f.get("protein")),
                  fiber_min: Number(f.get("fiber")),
                  excluded_allergens: String(f.get("allergens") || "")
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean),
                });
              } else if (dialog === "lab") {
                await api("/biomarkers?patient_id=" + pid, "POST", {
                  ...stamp(),
                  quality: "unverified",
                  measured_at: new Date(
                    String(f.get("collected_at")),
                  ).toISOString(),
                  code: f.get("code"),
                  value: Number(f.get("value")),
                  unit: f.get("unit"),
                  fasting: f.get("fasting") === "on",
                  specimen_id: f.get("specimen"),
                  methodology: f.get("method"),
                  details: { collection_conditions: f.get("conditions") },
                  reference_low: f.get("low") ? Number(f.get("low")) : null,
                  reference_high: f.get("high") ? Number(f.get("high")) : null,
                });
              } else if (dialog === "cgm") {
                await api("/glucose/import?patient_id=" + pid, "POST", {
                  provider: f.get("provider"),
                  unit: f.get("unit"),
                  timezone: f.get("timezone"),
                  content: f.get("content"),
                });
              } else if (dialog === "hypothesis") {
                await api(
                  "/brain-health/patients/" + pid + "/mechanisms",
                  "POST",
                  {
                    domain: f.get("domain"),
                    evidence_ids: String(f.get("evidence_ids") || "")
                      .split(",")
                      .map((v) => v.trim())
                      .filter(Boolean),
                    cost_burden: f.get("cost_burden"),
                    family: f.get("family"),
                    statement: f.get("statement"),
                    supporting_observation_ids: f.getAll("support"),
                    counterevidence_observation_ids: f.getAll("counter"),
                    uncertainty: f.get("uncertainty"),
                    discriminating_measure: f.get("question"),
                    status: "uncertain",
                  },
                );
              } else if (dialog === "treatment") {
                await api("/treatments?patient_id=" + pid, "POST", {
                  kind: f.get("kind"),
                  started_at: new Date(String(f.get("at"))).toISOString(),
                  parameters: {
                    clinical_indication: f.get("indication"),
                    protocol_reference: f.get("protocol"),
                    planned_or_delivered: "delivered",
                  },
                  adherence: Number(f.get("adherence")) / 100,
                  adverse_effects: f.get("adverse") || "",
                });
                if (f.get("adverse"))
                  await api("/product/patients/" + pid + "/diary", "POST", {
                    ...stamp(),
                    kind: "adverse_event",
                    details: { note: f.get("adverse") },
                    external_id: crypto.randomUUID(),
                  });
              } else if (dialog === "invite") {
                const p = await api<{ id: string }>("/patients", "POST", {
                  label: f.get("label"),
                  age: Number(f.get("age")),
                  sex: f.get("sex"),
                  synthetic: true,
                });
                const r = await api<{ invitation_token?: string }>(
                  "/auth/invitations",
                  "POST",
                  { email: f.get("email"), role: "patient", patient_id: p.id },
                );
                setNote(
                  r.invitation_token
                    ? "Development invitation token (not emailed): " +
                        r.invitation_token
                    : "Invitation delivery requested",
                );
                saved();
                setDialog("");
                return;
              } else if (dialog === "microbiome") {
                await api("/microbiome/import?patient_id=" + pid, "POST", {
                  collected_at: new Date(String(f.get("at"))).toISOString(),
                  timezone: "Europe/Zurich",
                  methodology: f.get("method"),
                  database_version: f.get("database"),
                  batch: f.get("batch"),
                  provenance: { entry_method: "authorized laboratory import" },
                  format: "generic",
                  kind: "species",
                  unit: "relative",
                  content: f.get("content"),
                });
              } else if (dialog === "neuro") {
                await api(
                  "/neurotechnology/patients/" + pid + "/recordings",
                  "POST",
                  {
                    modality: "HRV_biofeedback",
                    measured_at: new Date(String(f.get("at"))).toISOString(),
                    timezone: "Europe/Zurich",
                    unit: "ms",
                    device: {
                      manufacturer: f.get("manufacturer"),
                      model: f.get("model"),
                      firmware: f.get("firmware"),
                      methodology: f.get("method"),
                    },
                    protocol: {
                      id: "resting-5min",
                      version: "1",
                      conditions: {
                        posture: f.get("posture"),
                        respiration: f.get("respiration"),
                      },
                    },
                    quality: { status: f.get("quality") },
                    provenance: {
                      entry_method: "manual processed feature",
                      source_reference: f.get("reference"),
                    },
                    features: { rmssd_ms: Number(f.get("value")) },
                  },
                );
              }
              setDialog("");
              setNote("Record saved. Source and audit history retained.");
              saved();
            }}
          >
            {dialog === "episode" ? (
              <>
                {episode && (
                  <label className="check">
                    <input type="checkbox" name="revise" defaultChecked />{" "}
                    Revise this episode and preserve its state history
                  </label>
                )}
                <Field label="Individual goal">
                  <textarea
                    name="goal"
                    minLength={10}
                    defaultValue={episode?.goal}
                    required
                  />
                </Field>
                <Field label="Review date">
                  <input
                    name="review"
                    type="date"
                    defaultValue={episode?.review_at.slice(0, 10)}
                    required
                  />
                </Field>
                {[
                  ["lab_status", "Laboratory requirement"],
                  ["cgm_status", "CGM requirement"],
                ].map(([key, title]) => (
                  <Field key={key} label={title}>
                    <select
                      name={key}
                      defaultValue={
                        episode?.requirements[
                          key === "lab_status" ? "laboratory" : "CGM"
                        ] || "not_ordered"
                      }
                    >
                      {[
                        "not_ordered",
                        "pending",
                        "missing",
                        "available",
                        "refused",
                        "not_applicable",
                        "failed_quality",
                      ].map((s) => (
                        <option key={s}>{s}</option>
                      ))}
                    </select>
                  </Field>
                ))}
                <p className="fine">
                  Measure only for a concrete question. Standardized challenges
                  require a separate documented authorization and conditions.
                </p>
              </>
            ) : dialog === "plan" ? (
              <>
                <p>
                  Server-enforced energy, nutrient and allergy constraints.
                  Draft only; patient visibility requires a separate approval.
                </p>
                <fieldset>
                  <legend>Curator-reviewed candidate foods</legend>
                  {foodOptions.map((f) => (
                    <label className="check" key={f.id}>
                      <input type="checkbox" name="foods" value={f.id} />
                      {f.name}
                    </label>
                  ))}
                </fieldset>
                <div className="form-grid">
                  {[
                    ["days", "Days", 1],
                    ["min", "Minimum energy (kcal)", 1800],
                    ["max", "Maximum energy (kcal)", 2400],
                    ["protein", "Minimum protein (g)", 60],
                    ["fiber", "Minimum fiber (g)", 25],
                  ].map(([key, label, value]) => (
                    <Field key={String(key)} label={String(label)}>
                      <input
                        name={String(key)}
                        type="number"
                        min="1"
                        defaultValue={value}
                        required
                      />
                    </Field>
                  ))}
                </div>
                <Field label="Excluded allergens (comma separated)">
                  <input name="allergens" />
                </Field>
              </>
            ) : dialog === "lab" ? (
              <>
                <Field label="Biomarker code">
                  <input name="code" placeholder="e.g. hba1c" required />
                </Field>
                <div className="form-grid">
                  <Field label="Collection timestamp">
                    <input name="collected_at" type="datetime-local" required />
                  </Field>
                  <Field label="Original result">
                    <input name="value" type="number" step="any" required />
                  </Field>
                  <Field label="Explicit original unit">
                    <input
                      name="unit"
                      placeholder="e.g. mmol/L or %"
                      required
                    />
                  </Field>
                  <Field label="Reference low (optional)">
                    <input name="low" type="number" step="any" />
                  </Field>
                  <Field label="Reference high (optional)">
                    <input name="high" type="number" step="any" />
                  </Field>
                </div>
                <Field label="Specimen / report reference">
                  <input name="specimen" required />
                </Field>
                <Field label="Laboratory method">
                  <input name="method" required />
                </Field>
                <Field label="Collection conditions">
                  <input name="conditions" required />
                </Field>
                <label className="check">
                  <input type="checkbox" name="fasting" /> Fasting confirmed by
                  source
                </label>
              </>
            ) : dialog === "cgm" ? (
              <>
                <Field label="Export provider">
                  <select name="provider">
                    {["generic", "libreview", "dexcom"].map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Source glucose unit">
                  <select name="unit">
                    <option>mmol/L</option>
                    <option>mg/dL</option>
                  </select>
                </Field>
                <Field label="Original timezone">
                  <input
                    name="timezone"
                    defaultValue="Europe/Zurich"
                    required
                  />
                </Field>
                <Field
                  label="CSV export content"
                  hint="Generic header: timestamp,glucose. Use explicit timestamps; sensor gaps stay visible."
                >
                  <textarea name="content" rows={8} required />
                </Field>
              </>
            ) : dialog === "hypothesis" ? (
              <>
                <Field label="Clinical domain">
                  <select name="domain">
                    {[
                      "metabolic_psychiatry",
                      "tbi_neurorehabilitation",
                      "cognition_longevity",
                      "stress_allostasis",
                      "sleep",
                      "neuroinflammation",
                      "vascular",
                    ].map((d) => (
                      <option key={d}>{d}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Mechanism family">
                  <select name="family">
                    {[
                      "sleep",
                      "medication",
                      "psychological",
                      "metabolic",
                      "vascular",
                      "injury",
                      "neuroinflammatory",
                      "unknown",
                    ].map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Proposed explanation">
                  <textarea name="statement" minLength={10} required />
                </Field>
                <Field label="Supporting observations">
                  <select name="support" multiple>
                    {data.labs.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.code} · {r.value} {r.unit}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Counterevidence">
                  <select name="counter" multiple>
                    {data.labs.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.code} · {r.value} {r.unit}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Uncertainty and alternatives">
                  <textarea name="uncertainty" minLength={10} required />
                </Field>
                <Field label="Evidence IDs (optional, e.g. A1, A28)">
                  <input name="evidence_ids" />
                </Field>
                <Field label="Cost, burden and actionability">
                  <input name="cost_burden" required />
                </Field>
                <Field label="Next discriminating question or measurement">
                  <textarea name="question" required />
                </Field>
              </>
            ) : dialog === "treatment" ? (
              <>
                <Field label="Clinically prescribed treatment">
                  <select name="kind">
                    {[
                      "nutrition",
                      "exercise",
                      "sleep intervention",
                      "psychotherapy",
                      "rTMS",
                      "iTBS",
                      "neurofeedback",
                      "HRV biofeedback",
                    ].map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Clinical indication">
                  <input name="indication" required />
                </Field>
                <Field label="Prescribed protocol / provider reference">
                  <input name="protocol" required />
                </Field>
                <Field label="Session timestamp">
                  <input name="at" type="datetime-local" required />
                </Field>
                <Field label="Adherence (%)">
                  <input
                    name="adherence"
                    type="number"
                    min="0"
                    max="100"
                    required
                  />
                </Field>
                <Field label="Adverse effects (if any)">
                  <textarea name="adverse" />
                </Field>
              </>
            ) : dialog === "invite" ? (
              <>
                <Field label="Patient label">
                  <input name="label" required />
                </Field>
                <Field label="Age">
                  <input name="age" type="number" min="18" max="120" required />
                </Field>
                <Field label="Sex / physiological context">
                  <input name="sex" required />
                </Field>
                <Field label="Invitation email">
                  <input name="email" type="email" required />
                </Field>
              </>
            ) : dialog === "microbiome" ? (
              <>
                {[
                  ["method", "Sequencing method"],
                  ["database", "Taxonomic database version"],
                  ["batch", "Laboratory batch"],
                ].map(([k, t]) => (
                  <Field key={k} label={t}>
                    <input name={k} required />
                  </Field>
                ))}
                <Field label="Collection timestamp">
                  <input name="at" type="datetime-local" required />
                </Field>
                <Field label="Profile (name,abundance CSV)">
                  <textarea name="content" rows={6} required />
                </Field>
                <p className="fine">
                  Functional potential and species abundance are distinct. No
                  species-based prescriptions are generated.
                </p>
              </>
            ) : (
              <>
                {[
                  ["manufacturer", "Device manufacturer"],
                  ["model", "Device model"],
                  ["firmware", "Firmware"],
                  ["method", "Measurement and processing method"],
                  ["reference", "Source reference"],
                  ["posture", "Posture"],
                  ["respiration", "Respiration context"],
                ].map(([k, t]) => (
                  <Field key={k} label={t}>
                    <input name={k} required />
                  </Field>
                ))}
                <Field label="Measured at">
                  <input type="datetime-local" name="at" required />
                </Field>
                <Field label="RMSSD (ms)">
                  <input
                    name="value"
                    type="number"
                    min="0"
                    step="any"
                    required
                  />
                </Field>
                <Field label="Measurement quality">
                  <select name="quality">
                    <option value="pending">Pending review</option>
                    <option value="accepted">Accepted quality</option>
                  </select>
                </Field>
                <p className="fine">
                  Processed feature entry only; not a stress diagnosis or
                  allostatic score.
                </p>
              </>
            )}
          </Form>
        </Dialog>
      )}
    </>
  );
}
