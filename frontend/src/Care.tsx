import { useEffect, useState } from "react";
import { api, attachment, date, number, stamp, upload } from "./api";
import { Button, Empty, Field, Form, Panel, Tag } from "./components";
import type { Row } from "./types";

type Items = { items: Row[] };
function PilotSummary({ summary }: { summary: Record<string, unknown> }) {
  const totals = (summary.recorded_totals || {}) as Record<
    string,
    number | null
  >;
  const missing = (summary.cost_missingness || {}) as Record<string, number>;
  return (
    <section aria-label="Pilot operations summary">
      <h3>
        {summary.research_only ? "Consented research" : "Care operations"}
      </h3>
      <p>
        {number(summary.enrolled_in_authorized_scope, 0)} clients in your
        authorized scope; cohort target {number(summary.target_size, 0)}.
      </p>
      <ul>
        <li>Baseline records: {number(summary.baseline_records, 0)}</li>
        <li>Weekly records: {number(summary.weekly_records, 0)}</li>
        <li>Final reassessments: {number(summary.final_records, 0)}</li>
        <li>
          Adverse event references:{" "}
          {number(summary.adverse_event_references, 0)}
        </li>
      </ul>
      <p>
        Recorded clinician time: {number(totals.clinician_minutes, 0)} minutes.
        Diagnostic costs:{" "}
        {totals.diagnostic_cost_centimes == null
          ? "Not available"
          : "CHF " + number(totals.diagnostic_cost_centimes / 100, 2)}
        . Acquisition costs:{" "}
        {totals.acquisition_cost_centimes == null
          ? "Not available"
          : "CHF " + number(totals.acquisition_cost_centimes / 100, 2)}
        .
      </p>
      <p className="fine">
        Missing entries: clinician time {number(missing.clinician_minutes, 0)},
        diagnostic costs {number(missing.diagnostic_cost_centimes, 0)},
        acquisition costs {number(missing.acquisition_cost_centimes, 0)}. Totals
        include recorded values only. Missing values are not zero costs.
      </p>
      <p>{String(summary.analysis_status || "")}</p>
      <p className="fine">
        Component comparisons remain unestimated until matched observations and
        independent prospective validation are available. This summary makes no
        efficacy claim.
      </p>
    </section>
  );
}
export function AccountSecurity({ completed }: { completed?: () => void }) {
  const [uri, setUri] = useState(""),
    [message, setMessage] = useState("");
  return (
    <Panel title="Account security">
      <p>
        Use a trusted authenticator. Configuration remains in this browser
        session; do not share its secret.
      </p>
      <Form
        label="Set up authenticator"
        onSave={async (f) => {
          const r = await api<{ provisioning_uri: string }>(
            "/auth/mfa/setup",
            "POST",
            { password: f.get("password") },
          );
          setUri(r.provisioning_uri);
        }}
      >
        <Field label="Current password to protect authenticator enrollment">
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            minLength={12}
            required
          />
        </Field>
      </Form>
      {uri && (
        <>
          <details>
            <summary>Authenticator configuration</summary>
            <code style={{ overflowWrap: "anywhere" }}>{uri}</code>
          </details>
          <Form
            label="Enable two-factor authentication"
            onSave={async (f) => {
              await api("/auth/mfa/enable", "POST", { token: f.get("otp") });
              setUri("");
              setMessage(
                "Two-factor authentication enabled. Sign in again with your authenticator code.",
              );
              if (completed) completed();
              else window.location.assign("/");
            }}
          >
            <Field label="Current authenticator code">
              <input
                name="otp"
                inputMode="numeric"
                autoComplete="one-time-code"
                required
                pattern="[0-9]{6}"
              />
            </Field>
          </Form>
        </>
      )}
      {message && <p role="status">{message}</p>}
      <p className="fine">
        Lost-device recovery requires a verified account recovery process
        through the clinical service; password reset does not bypass two-factor
        protection.
      </p>
    </Panel>
  );
}

export default function Care({
  pid,
  clinical = false,
  pilotOnly = false,
  saved,
}: {
  pid: string;
  clinical?: boolean;
  pilotOnly?: boolean;
  saved?: () => void;
}) {
  const [revision, setRevision] = useState(0),
    [busy, setBusy] = useState(true),
    [error, setError] = useState(""),
    [appointments, setAppointments] = useState<Row[]>([]),
    [invoices, setInvoices] = useState<Row[]>([]),
    [uploads, setUploads] = useState<Row[]>([]),
    [enrollments, setEnrollments] = useState<Row[]>([]),
    [protocols, setProtocols] = useState<Row[]>([]),
    [sites, setSites] = useState<Row[]>([]),
    [referrals, setReferrals] = useState<Row[]>([]),
    [summary, setSummary] = useState<Record<string, unknown> | null>(null),
    [message, setMessage] = useState("");
  const refreshed = () => setRevision((v) => v + 1);
  useEffect(() => {
    let active = true;
    setBusy(true);
    setError("");
    const paths = [
      `/operations/patients/${pid}/appointments`,
      `/operations/patients/${pid}/invoices`,
      `/operations/patients/${pid}/uploads`,
      `/pilot/patients/${pid}/enrollments`,
      clinical ? "/pilot/protocols" : "/operations/care-directory",
      "/operations/referrals",
    ];
    Promise.all(paths.map((p) => api<Items>(p)))
      .then((r) => {
        if (!active) return;
        setAppointments(r[0].items);
        setInvoices(r[1].items);
        setUploads(r[2].items);
        setEnrollments(r[3].items);
        if (clinical) setProtocols(r[4].items);
        else setSites(r[4].items);
        setReferrals(r[5].items);
      })
      .catch((e) => active && setError(e.message))
      .finally(() => active && setBusy(false));
    return () => {
      active = false;
    };
  }, [pid, clinical, revision]);
  const action = async (fn: () => Promise<unknown>) => {
    setError("");
    try {
      await fn();
      refreshed();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <>
      {busy && <p role="status">Loading care operations…</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {message && <p role="status">{message}</p>}
      {!pilotOnly && (
        <>
          <Panel title="Appointments and requests">
            <p>
              Requests need service confirmation. This is a manual scheduling
              workflow; no external calendar or laboratory booking is implied.
            </p>
            {appointments.map((a) => (
              <article className="record-row" key={a.id}>
                <div>
                  <h3>
                    {String(a.kind)} · {String(a.status)}
                  </h3>
                  <p>
                    {date(String(a.confirmed_at || a.preferred_at))} ·{" "}
                    {String(a.timezone)}
                  </p>
                </div>
                {["requested", "confirmed"].includes(String(a.status)) && (
                  <>
                    <Button
                      secondary
                      onClick={() =>
                        void action(() =>
                          api("/operations/appointments/" + a.id, "PATCH", {
                            status: "cancelled",
                            expected_version: a.version,
                          }),
                        )
                      }
                    >
                      Cancel request
                    </Button>
                    {clinical && a.status === "requested" && (
                      <Form
                        label="Confirm appointment"
                        onSave={async (f) => {
                          await api(
                            "/operations/appointments/" + a.id,
                            "PATCH",
                            {
                              status: "confirmed",
                              expected_version: a.version,
                              confirmed_at: new Date(
                                String(f.get("confirmed")),
                              ).toISOString(),
                            },
                          );
                          refreshed();
                        }}
                      >
                        <Field label="Confirmed appointment time">
                          <input
                            name="confirmed"
                            type="datetime-local"
                            required
                          />
                        </Field>
                      </Form>
                    )}
                  </>
                )}
              </article>
            ))}
            {!appointments.length && <Empty>No appointment requests.</Empty>}
            <details>
              <summary>Request an appointment</summary>
              <Form
                label="Send appointment request"
                onSave={async (f) => {
                  await api(
                    `/operations/patients/${pid}/appointments`,
                    "POST",
                    {
                      kind: f.get("kind"),
                      preferred_at: new Date(
                        String(f.get("when")),
                      ).toISOString(),
                      timezone: stamp().timezone,
                      note: f.get("note"),
                    },
                  );
                  refreshed();
                }}
              >
                <Field label="Appointment type">
                  <select name="kind">
                    {[
                      "consultation",
                      "bloodwork",
                      "CGM",
                      "microbiome",
                      "neurophysiology",
                      "rTMS",
                    ].map((k) => (
                      <option key={k}>{k}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Preferred appointment time">
                  <input name="when" type="datetime-local" required />
                </Field>
                <Field label="Scheduling note">
                  <textarea name="note" maxLength={1000} />
                </Field>
              </Form>
            </details>
          </Panel>
          <Panel title="Billing statements">
            {invoices.length ? (
              invoices.map((i) => (
                <article className="record-row" key={i.id}>
                  <div>
                    <h3>{String(i.number)}</h3>
                    <p>
                      CHF {(Number(i.amount_centimes) / 100).toFixed(2)} ·{" "}
                      {String(i.status)}
                    </p>
                  </div>
                  <Tag>Sandbox statement</Tag>
                </article>
              ))
            ) : (
              <Empty>
                No payment statements. Your records remain accessible without a
                subscription.
              </Empty>
            )}
            <p className="fine">
              Test-mode statements are not legally issued tax invoices. Billing
              identity, VAT and commercial terms require independent review.
            </p>
          </Panel>
          <Panel title="Documents">
            <Form
              label="Upload document"
              onSave={async (f) => {
                const file = f.get("document");
                if (!(file instanceof File) || !file.size)
                  throw new Error("Select a document.");
                await upload("/uploads?patient_id=" + pid, file);
                refreshed();
              }}
            >
              <Field label="Laboratory report or source document">
                <input
                  name="document"
                  type="file"
                  accept="application/pdf,image/png,image/jpeg,.edf,.snirf"
                  required
                />
              </Field>
            </Form>
            <p className="fine">
              Uploaded files remain quarantined until a configured malware
              scanner confirms a clean result. An uploaded report is not
              automatically a verified laboratory result.
            </p>
            {uploads.map((u) => (
              <article className="record-row" key={u.id}>
                <div>
                  <h3>{String(u.content_type)}</h3>
                  <p>
                    {date(u.created_at)} · {number(u.size)} bytes ·{" "}
                    {String(u.status)}
                  </p>
                </div>
                {u.status === "clean" ? (
                  <Button
                    secondary
                    onClick={() =>
                      void action(() =>
                        attachment(
                          "/uploads/" + u.id + "/download",
                          u.id + ".bin",
                        ),
                      )
                    }
                  >
                    Download document
                  </Button>
                ) : (
                  clinical && (
                    <Button
                      secondary
                      onClick={() =>
                        void action(() =>
                          api("/operations/uploads/" + u.id + "/scan", "POST"),
                        )
                      }
                    >
                      Scan quarantined file
                    </Button>
                  )
                )}
              </article>
            ))}
          </Panel>
          {clinical ? (
            <Panel title="Incoming care referrals">
              {referrals
                .filter((r) => r.status === "requested")
                .map((r) => (
                  <article className="record-row" key={r.id}>
                    <p>Patient-authorized referral · {date(r.created_at)}</p>
                    <Button
                      secondary
                      onClick={() =>
                        void action(async () => {
                          await api(
                            "/operations/referrals/" + r.id + "/accept",
                            "POST",
                          );
                          setMessage(
                            "Referral accepted. Reload the workspace to see the authorized patient.",
                          );
                        })
                      }
                    >
                      Accept care referral
                    </Button>
                  </article>
                ))}
              {!referrals.some((r) => r.status === "requested") && (
                <Empty>No pending referrals.</Empty>
              )}
            </Panel>
          ) : (
            <Panel title="Clinical service review">
              <p>
                A receiving clinician must accept your request. This transfers
                your care records to the selected service; research consent must
                be confirmed again.
              </p>
              {referrals.map((r) => (
                <p key={r.id}>
                  Referral {String(r.status)} · {date(r.created_at)}
                </p>
              ))}
              {sites.length > 0 && (
                <Form
                  label="Request clinical service transfer"
                  onSave={async (f) => {
                    await api(`/operations/patients/${pid}/referrals`, "POST", {
                      site_id: f.get("site"),
                      consent_to_transfer: f.get("consent") === "on",
                      consent_reference:
                        "Patient explicitly confirmed transfer of their care records to the chosen clinical service",
                    });
                    refreshed();
                  }}
                >
                  <Field label="Receiving clinical service">
                    <select name="site">
                      {sites.map((s) => (
                        <option key={s.id} value={s.id}>
                          {String(s.name)}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <label className="check">
                    <input name="consent" type="checkbox" required /> I
                    authorize transfer of my care records to this service for
                    review.
                  </label>
                </Form>
              )}
            </Panel>
          )}
        </>
      )}
      <Panel title="12-week pilot follow-up">
        <p>
          Baseline, weekly outcomes and final reassessment. This workflow
          records observations; it does not establish treatment effects or
          authorize treatment.
        </p>
        {!enrollments.length && (
          <Empty>
            No pilot enrollment. Ordinary care and your records remain
            available.
          </Empty>
        )}
        {enrollments.map((e) => {
          const visits = e.visits as Row[];
          const schedule = e.schedule as {
            week: number;
            status: string;
            due_at: string;
          }[];
          const protocol = e.protocol as Row;
          return (
            <article key={e.id}>
              <h3>
                {String(protocol.name)} · {String(e.arm).replaceAll("_", " ")} ·{" "}
                {String(e.status)}
              </h3>
              <p className="fine">
                {String(
                  (protocol.config as Record<string, unknown>)
                    .function_scale_definition,
                )}
                . Fatigue 0 none–10 greatest; adherence 0–100%; satisfaction 1
                lowest–5 highest.
              </p>
              <div
                className="table-scroll"
                tabIndex={0}
                role="region"
                aria-label="Assessment schedule scroll area"
              >
                <table>
                  <caption>Assessment schedule</caption>
                  <thead>
                    <tr>
                      <th>Week</th>
                      <th>Due date</th>
                      <th>Status</th>
                      <th>Fatigue /10</th>
                      <th>Function /10</th>
                    </tr>
                  </thead>
                  <tbody>
                    {schedule.map((s) => {
                      const v = visits.find((v) => v.week === s.week);
                      return (
                        <tr key={s.week}>
                          <th scope="row">{s.week}</th>
                          <td>{date(s.due_at)}</td>
                          <td>{s.status}</td>
                          <td>
                            {number(
                              (v?.details as Record<string, unknown>)?.fatigue,
                            )}
                          </td>
                          <td>
                            {number(
                              (v?.details as Record<string, unknown>)?.function,
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {e.status === "active" && (
                <>
                  <details>
                    <summary>Record or correct a weekly outcome</summary>
                    <Form
                      label="Save weekly outcome"
                      onSave={async (f) => {
                        const week = Number(f.get("week")),
                          prior = visits.find((v) => v.week === week);
                        await api(
                          "/pilot/enrollments/" + e.id + "/visits",
                          "POST",
                          {
                            week,
                            measured_at: new Date(
                              String(f.get("measured")),
                            ).toISOString(),
                            timezone: stamp().timezone,
                            fatigue: Number(f.get("fatigue")),
                            function: Number(f.get("function")),
                            adherence_percent: Number(f.get("adherence")),
                            satisfaction: Number(f.get("satisfaction")),
                            cointerventions: f.get("context"),
                            supersedes_id: prior?.id || null,
                            ...(clinical
                              ? {
                                  clinician_minutes:
                                    f.get("minutes") === ""
                                      ? null
                                      : Number(f.get("minutes")),
                                  diagnostic_cost_centimes:
                                    f.get("cost") === ""
                                      ? null
                                      : Math.round(Number(f.get("cost")) * 100),
                                }
                              : {}),
                          },
                        );
                        refreshed();
                      }}
                    >
                      <Field label="Outcome week">
                        <select name="week">
                          {schedule.map((s) => (
                            <option key={s.week} value={s.week}>
                              {s.week === 0
                                ? "0 · baseline"
                                : s.week === 12
                                  ? "12 · final"
                                  : String(s.week)}
                            </option>
                          ))}
                        </select>
                      </Field>
                      <Field label="Actual measurement date and time">
                        <input name="measured" type="datetime-local" required />
                      </Field>
                      {[
                        ["fatigue", "Fatigue (0–10)", 10],
                        ["function", "Function (0–10)", 10],
                        ["adherence", "Adherence (%)", 100],
                        ["satisfaction", "Satisfaction (1–5)", 5],
                      ].map(([name, label, max]) => (
                        <Field key={name} label={String(label)}>
                          <input
                            name={String(name)}
                            type="number"
                            min={name === "satisfaction" ? 1 : 0}
                            max={Number(max)}
                            required
                          />
                        </Field>
                      ))}
                      <Field label="Medication changes, sleep and other concurrent factors">
                        <textarea name="context" maxLength={2000} />
                      </Field>
                      {clinical && (
                        <>
                          <Field label="Clinician workload (minutes, if known)">
                            <input name="minutes" type="number" min="0" />
                          </Field>
                          <Field label="Diagnostic cost (CHF, if known)">
                            <input
                              name="cost"
                              type="number"
                              min="0"
                              step="0.01"
                            />
                          </Field>
                        </>
                      )}
                    </Form>
                  </details>
                  <Button
                    secondary
                    onClick={() =>
                      void action(() =>
                        api("/pilot/enrollments/" + e.id + "/withdraw", "POST"),
                      )
                    }
                  >
                    Withdraw from pilot
                  </Button>
                </>
              )}
            </article>
          );
        })}
      </Panel>
      {clinical && (
        <>
          <Panel title="Pilot protocols">
            {protocols.map((p) => (
              <article key={p.id} className="panel">
                <h3>
                  {String(p.name)} · {String(p.status)}
                </h3>
                {p.status === "draft" && (
                  <Form
                    label="Record protocol review"
                    onSave={async (f) => {
                      await api(
                        "/pilot/protocols/" + p.id + "/review",
                        "POST",
                        {
                          reference: f.get("clinical"),
                          governance_review: f.get("governance"),
                          operational_safety_review: f.get("safety"),
                        },
                      );
                      refreshed();
                    }}
                  >
                    {[
                      ["clinical", "Clinical review reference"],
                      ["governance", "Governance review reference"],
                      ["safety", "Operational safety review reference"],
                    ].map(([k, l]) => (
                      <Field key={k} label={l}>
                        <input name={k} minLength={15} required />
                      </Field>
                    ))}
                  </Form>
                )}
                {p.status === "reviewed" &&
                  !enrollments.some((e) => e.protocol_id === p.id) && (
                    <Form
                      label="Enroll selected patient"
                      onSave={async (f) => {
                        await api(
                          "/pilot/protocols/" + p.id + "/enroll",
                          "POST",
                          {
                            patient_id: pid,
                            starts_at: new Date(
                              String(f.get("start")),
                            ).toISOString(),
                            arm: f.get("arm"),
                            research: f.get("research") === "on",
                          },
                        );
                        refreshed();
                      }}
                    >
                      <Field label="Pilot baseline date">
                        <input name="start" type="datetime-local" required />
                      </Field>
                      <Field label="Reviewed guidance group">
                        <select name="arm">
                          <option value="conventional">
                            Conventional guidance
                          </option>
                          <option value="measured_personalized">
                            Measured personalized guidance
                          </option>
                        </select>
                      </Field>
                      <label className="check">
                        <input name="research" type="checkbox" /> Include
                        separately consented research processing
                      </label>
                    </Form>
                  )}
                <Button
                  secondary
                  onClick={() =>
                    void action(async () =>
                      setSummary(
                        await api("/pilot/protocols/" + p.id + "/summary"),
                      ),
                    )
                  }
                >
                  View care operations summary
                </Button>
                <Button
                  secondary
                  onClick={() =>
                    void action(async () =>
                      setSummary(
                        await api(
                          "/pilot/protocols/" + p.id + "/summary?research=true",
                        ),
                      ),
                    )
                  }
                >
                  View consented research summary
                </Button>
              </article>
            ))}
            {summary && <PilotSummary summary={summary} />}
            <details>
              <summary>Create a pilot protocol</summary>
              <Form
                label="Save draft pilot protocol"
                onSave={async (f) => {
                  await api("/pilot/protocols", "POST", {
                    name: f.get("name"),
                    target_size: Number(f.get("target")),
                    cgm_days: f.get("cgm") === "" ? null : Number(f.get("cgm")),
                    function_scale_definition: f.get("function"),
                    clinical_owner_reference: f.get("owner"),
                    stop_rules: f.get("stops"),
                  });
                  refreshed();
                }}
              >
                <Field label="Protocol name">
                  <input name="name" minLength={10} maxLength={120} required />
                </Field>
                <Field label="Target cohort size (30–50)">
                  <input
                    name="target"
                    type="number"
                    min="30"
                    max="50"
                    defaultValue="40"
                    required
                  />
                </Field>
                <Field label="Optional CGM days (7–14)">
                  <input name="cgm" type="number" min="7" max="14" />
                </Field>
                <Field label="Function scale definition and anchors">
                  <textarea name="function" minLength={20} required />
                </Field>
                <Field label="Responsible clinical owner reference">
                  <input name="owner" minLength={10} required />
                </Field>
                <Field label="Escalation and stopping rules">
                  <textarea name="stops" minLength={20} required />
                </Field>
              </Form>
            </details>
          </Panel>
          <ClinicalImports
            pid={pid}
            saved={() => {
              refreshed();
              saved?.();
            }}
          />
          <Panel title="Audit integrity">
            <p>
              Signed checkpoints detect changes to covered audit events.
              Independent protected anchoring and key custody remain operational
              requirements.
            </p>
            <Button
              secondary
              onClick={() =>
                void action(async () => {
                  await api("/operations/audit/checkpoint", "POST");
                  setMessage(
                    "Signed checkpoint saved. Export and anchor it under independent control.",
                  );
                })
              }
            >
              Create audit checkpoint
            </Button>
            <Button
              secondary
              onClick={() =>
                void action(async () => {
                  const r = await api("/operations/audit/verify");
                  setMessage(JSON.stringify(r));
                })
              }
            >
              Verify audit checkpoints
            </Button>
          </Panel>
        </>
      )}
    </>
  );
}

function ClinicalImports({ pid, saved }: { pid: string; saved: () => void }) {
  return (
    <>
      <Panel title="Bloodwork CSV import">
        <details>
          <summary>Import structured bloodwork</summary>
          <Form
            label="Import laboratory CSV"
            onSave={async (f) => {
              const file = f.get("csv");
              if (!(file instanceof File))
                throw new Error("Select a CSV file.");
              await api("/biomarkers/import/csv?patient_id=" + pid, "POST", {
                content: await file.text(),
                timezone: stamp().timezone,
                source: f.get("source"),
                methodology: f.get("method"),
              });
              saved();
            }}
          >
            <Field label="Laboratory CSV">
              <input name="csv" type="file" accept=".csv,text/csv" required />
            </Field>
            <p className="fine">
              Required headers: code,value,unit,timestamp,fasting,specimen_id.
              Explicit units and specimen collection are required; results need
              clinical verification.
            </p>
            <Field label="Laboratory/source">
              <input name="source" required />
            </Field>
            <Field label="Analytical methodology">
              <input name="method" required />
            </Field>
          </Form>
        </details>
      </Panel>
      <Panel title="Psychometrics and cognitive outcomes">
        <p>
          Enter scores from an appropriately licensed instrument. Item wording
          and diagnostic interpretations are not generated here. Concerning
          PHQ-9 item-9 responses enter the clinical review queue.
        </p>
        <details>
          <summary>Record an assessment</summary>
          <Form
            label="Save structured assessment"
            onSave={async (f) => {
              const instrument = String(f.get("instrument")),
                values = String(f.get("responses"))
                  .split(",")
                  .map((s) => Number(s.trim()));
              if (values.some((x) => !Number.isFinite(x)))
                throw new Error("Use explicit numerical responses.");
              await api("/assessments?patient_id=" + pid, "POST", {
                instrument,
                version: f.get("version"),
                completed_at: new Date(String(f.get("at"))).toISOString(),
                timezone: stamp().timezone,
                responses: Object.fromEntries(
                  values.map((n, i) => [
                    instrument === "cognition"
                      ? "measure_" + (i + 1)
                      : String(i + 1),
                    n,
                  ]),
                ),
                conditions: {
                  usage_permission_reference: f.get("license"),
                  methodology: f.get("method"),
                  practice_count: Number(f.get("practice")),
                  device: f.get("device"),
                  completion_conditions: f.get("conditions"),
                },
                source: "clinician-entered assessment",
              });
              saved();
            }}
          >
            <Field label="Instrument">
              <select name="instrument">
                {["PHQ-9", "GAD-7", "ISI", "PSS-10", "cognition"].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </Field>
            <Field label="Instrument/method version">
              <input name="version" required />
            </Field>
            <Field label="Assessment time">
              <input name="at" type="datetime-local" required />
            </Field>
            <Field label="Responses in item order, separated by commas">
              <textarea name="responses" required />
            </Field>
            <Field label="Usage and translation permission reference">
              <input name="license" minLength={10} required />
            </Field>
            <Field label="Assessment methodology">
              <input name="method" required />
            </Field>
            <Field label="Device">
              <input name="device" required />
            </Field>
            <Field label="Previous practice count">
              <input
                name="practice"
                type="number"
                min="0"
                defaultValue="0"
                required
              />
            </Field>
            <Field label="Completion conditions">
              <textarea name="conditions" required />
            </Field>
          </Form>
        </details>
      </Panel>
      <Panel title="Neurophysiology and neurofeedback">
        <p>
          Import externally measured processed features with their original
          units, quality, protocol and device provenance. These features remain
          experimental until measurement review; review is not clinical
          biomarker validation.
        </p>
        <details>
          <summary>Record processed neurophysiology</summary>
          <Form
            label="Save neurophysiology record"
            onSave={async (f) => {
              const modality = String(f.get("modality"));
              await api(
                "/neurotechnology/patients/" + pid + "/recordings",
                "POST",
                {
                  modality,
                  measured_at: new Date(String(f.get("at"))).toISOString(),
                  timezone: stamp().timezone,
                  unit: f.get("unit"),
                  device: {
                    manufacturer: f.get("manufacturer"),
                    model: f.get("device"),
                    firmware: f.get("firmware"),
                    methodology: f.get("method"),
                  },
                  protocol: {
                    id: f.get("protocol"),
                    version: f.get("version"),
                    conditions: f.get("conditions"),
                    assessment_version: f.get("version"),
                    practice_count: Number(f.get("practice")),
                    completion_conditions: f.get("conditions"),
                    ...(f.get("treatment")
                      ? { treatment_id: f.get("treatment") }
                      : {}),
                  },
                  quality: {
                    status: f.get("quality"),
                    artifact_fraction: Number(f.get("artifact")),
                  },
                  features: JSON.parse(String(f.get("features"))),
                  provenance: {
                    source: f.get("source"),
                    entry_method: "clinician_transcribed_processed_features",
                  },
                },
              );
              saved();
            }}
          >
            <Field label="Modality">
              <select name="modality">
                {[
                  "qEEG",
                  "EEG",
                  "ERP",
                  "fNIRS",
                  "HRV_biofeedback",
                  "cognition",
                  "neurofeedback",
                  "rTMS",
                  "TBS",
                ].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </Field>
            <Field label="Measurement time">
              <input name="at" type="datetime-local" required />
            </Field>
            {[
              ["manufacturer", "Device manufacturer"],
              ["device", "Device model"],
              ["firmware", "Firmware/software version"],
              ["method", "Measurement method"],
              ["protocol", "Protocol identifier"],
              ["version", "Protocol/assessment version"],
              ["unit", "Original measurement unit"],
              ["source", "Laboratory or source"],
            ].map(([k, l]) => (
              <Field key={k} label={l}>
                <input name={k} required />
              </Field>
            ))}
            <Field label="Measurement conditions">
              <textarea name="conditions" required />
            </Field>
            <Field label="Practice count">
              <input
                name="practice"
                type="number"
                min="0"
                defaultValue="0"
                required
              />
            </Field>
            <Field label="Quality status">
              <select name="quality">
                <option value="accepted">Acceptable</option>
                <option value="review_required">Review required</option>
                <option value="failed">Failed</option>
              </select>
            </Field>
            <Field label="Artifact fraction (0–1)">
              <input
                name="artifact"
                type="number"
                step="0.01"
                min="0"
                max="1"
                required
              />
            </Field>
            <Field label="Existing treatment UUID (required for rTMS, TBS and neurofeedback)">
              <input name="treatment" />
            </Field>
            <Field label="Processed feature JSON">
              <textarea
                name="features"
                placeholder={'{"alpha_power": 2.1}'}
                required
              />
            </Field>
          </Form>
        </details>
      </Panel>
    </>
  );
}
