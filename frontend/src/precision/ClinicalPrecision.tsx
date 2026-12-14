import { useState } from "react";
import { api } from "../api";
import { Empty, Field, Form, Panel } from "../components";
import type { Data } from "../types";
import { FoodItems, localTime, utcTime, words, type Item } from "./shared";
interface Design {
  schedule: {
    days: {
      day: number;
      structured: {
        kind: string;
        carbohydrate?: number;
        timing: string;
        timestamp_capture: string;
        conditions: string[];
      }[];
      note?: string;
    }[];
  };
  expected_information: {
    assumptions: { note: string };
    expected_scorable_responses: { median: number };
  };
}
export default function ClinicalPrecision({
  pid,
  data,
  research,
  refresh,
}: {
  pid: string;
  data: Data;
  research: boolean;
  refresh: () => void;
}) {
  const [design, setDesign] = useState<Design>(),
    [recipeItems, setRecipeItems] = useState<Item[]>([]),
    [protocolItems, setProtocolItems] = useState<Item[]>([]),
    [protocols, setProtocols] = useState<
      { id: string; name: string; active: boolean }[]
    >([]),
    [note, setNote] = useState(""),
    [researchResult, setResearchResult] = useState<Record<string, unknown>>();
  return (
    <>
      {note && (
        <p className="notice" role="status">
          {note}
        </p>
      )}
      <Panel title="Weekly nutritional planning">
        <p>
          Clinician-defined requirements and documented restrictions remain hard
          constraints. Drafts use the existing exact-version approval workflow.
        </p>
        <Form
          label="Generate weekly draft"
          onSave={async (f) => {
            await api(`/precision/patients/${pid}/plans/weekly`, "POST", {
              mode: f.get("mode"),
              days: Number(f.get("days")),
              energy_min: Number(f.get("min")),
              energy_max: Number(f.get("max")),
              protein_min: Number(f.get("protein")),
              fiber_min: Number(f.get("fiber")),
              carb_max: f.get("carb") ? Number(f.get("carb")) : null,
              strategy: f.get("strategy"),
              medication_acknowledgements: String(f.get("medications") || "")
                .split(",")
                .map((x) => x.trim())
                .filter(Boolean),
              clinical_safety_constraints: {
                contraindications_reviewed: String(
                  f.get("contraindications") || "",
                )
                  .split(",")
                  .map((x) => x.trim())
                  .filter(Boolean),
              },
              research_authorization: f.get("research_reference") || null,
              ...(f.get("response_model")
                ? { response_model: f.get("response_model") }
                : {}),
            });
            setNote(
              "Weekly draft saved. Review it in Care plan before approving the exact version.",
            );
            refresh();
          }}
        >
          <div className="form-grid">
            <Field label="Planning evidence">
              <select name="mode">
                <option value="A">
                  A · conventional nutritional requirements
                </option>
                <option value="B">
                  B · reliable repeated measured responses
                </option>
                {research && (
                  <option value="C">
                    C · research draft, never approvable
                  </option>
                )}
              </select>
            </Field>
            <Field label="Days">
              <input
                name="days"
                type="number"
                min="1"
                max="7"
                defaultValue="7"
                required
              />
            </Field>
            <Field label="Dietary strategy">
              <select name="strategy">
                <option value="maintenance">Maintenance</option>
                <option value="mediterranean">Mediterranean</option>
                <option value="higher_protein">Higher protein</option>
                <option value="low_carbohydrate">Low carbohydrate</option>
              </select>
            </Field>
            {[
              ["min", "Minimum energy (kcal)", 1700],
              ["max", "Maximum energy (kcal)", 2300],
              ["protein", "Minimum protein (g)", 70],
              ["fiber", "Minimum fiber (g)", 25],
            ].map(([name, label, value]) => (
              <Field label={String(label)} key={name}>
                <input
                  name={String(name)}
                  type="number"
                  min="0"
                  defaultValue={value}
                  required
                />
              </Field>
            ))}
            <Field label="Maximum carbohydrate (g), optional">
              <input name="carb" type="number" min="0" />
            </Field>
            <Field
              label="Medication categories reviewed"
              hint="Enter exact categories from the patient's record, separated by commas. The server verifies required acknowledgements."
            >
              <input name="medications" />
            </Field>
            <Field
              label="Contraindications reviewed"
              hint="Enter exact recorded restrictions, separated by commas."
            >
              <input name="contraindications" />
            </Field>
            {research && (
              <Field label="Research authorization reference (mode C)">
                <input name="research_reference" minLength={10} />
              </Field>
            )}
            {research && (
              <Field
                label="Mode C response model"
                hint="The glucose-response prototype is experimental, not clinically validated, and never shown to patients."
              >
                <select name="response_model">
                  <option value="calibration">Individual calibration</option>
                  <option value="zeevi-prototype">
                    Glucose-response prototype (experimental)
                  </option>
                </select>
              </Field>
            )}
          </div>
        </Form>
        <p className="fine">
          If no reliable measured recipe matches exist, mode B falls back to
          conventional requirements and states that limitation. Therapeutic
          ketogenic prescriptions require a separately authorized clinical
          protocol.
        </p>
      </Panel>
      <Panel title="Recipe curation">
        <details>
          <summary>Create a reviewed planning candidate</summary>
          <p>
            Food allergens and nutrient completeness must be reviewed at source.
            This form does not certify missing ingredient data.
          </p>
          <Form
            label="Save planning recipe"
            onSave={async (f) => {
              if (!recipeItems.length)
                throw new Error("Add recipe ingredients first.");
              const r = await api<{ recipe: { id: string } }>(
                "/recipes",
                "POST",
                {
                  name: f.get("name"),
                  servings: Number(f.get("servings")),
                  preparation: f.get("prep"),
                  items: recipeItems,
                },
              );
              await api(`/precision/recipes/${r.recipe.id}/profile`, "POST", {
                meal_types: ["breakfast", "lunch", "dinner"].filter((x) =>
                  f.has(x),
                ),
                prep_minutes: Number(f.get("minutes")),
                tags: [],
              });
              setNote("Recipe and planning profile saved.");
            }}
          >
            <div className="form-grid">
              <Field label="Recipe name">
                <input name="name" required />
              </Field>
              <Field label="Servings">
                <input
                  name="servings"
                  type="number"
                  min="1"
                  defaultValue="1"
                  required
                />
              </Field>
              <Field label="Preparation">
                <input name="prep" required />
              </Field>
              <Field label="Preparation minutes">
                <input
                  name="minutes"
                  type="number"
                  min="0"
                  defaultValue="15"
                  required
                />
              </Field>
            </div>
            {["breakfast", "lunch", "dinner"].map((slot) => (
              <label className="check" key={slot}>
                <input type="checkbox" name={slot} defaultChecked />
                {slot}
              </label>
            ))}
            <FoodItems items={recipeItems} change={setRecipeItems} />
          </Form>
        </details>
      </Panel>
      <Panel title="Calibration protocol designer">
        <p>
          Research planning support. This schedule does not assign a meal
          challenge or authorize clinical use.
        </p>
        <Form
          label="Design calibration protocol"
          onSave={async (f) => {
            setDesign(
              await api<Design>(
                "/precision/calibration-protocols/design",
                "POST",
                { preset: f.get("preset") },
              ),
            );
          }}
        >
          <Field label="Protocol preset">
            <select name="preset">
              <option value="default">Default · 14 days</option>
              <option value="recommended">
                Lower logging burden · 14 days
              </option>
            </select>
          </Field>
        </Form>
        {design && (
          <>
            <p>
              Expected scorable responses under simulation assumptions:{" "}
              {design.expected_information.expected_scorable_responses.median}.{" "}
              {design.expected_information.assumptions.note}
            </p>
            <p className="fine">
              The lower-burden preset produced less information than the default
              in the supplied simulations. Neither establishes patient benefit.
            </p>
            <div
              className="table-scroll"
              tabIndex={0}
              role="region"
              aria-label="Calibration protocol schedule"
            >
              <table>
                <caption className="sr-only">
                  Proposed calibration schedule
                </caption>
                <thead>
                  <tr>
                    <th>Day</th>
                    <th>Proposed observation</th>
                    <th>Conditions</th>
                  </tr>
                </thead>
                <tbody>
                  {design.schedule.days.map((d) => (
                    <tr key={d.day}>
                      <th scope="row">{d.day}</th>
                      <td>
                        {d.note ||
                          d.structured.map((s) => words(s.kind)).join(", ") ||
                          "Habitual logging"}
                      </td>
                      <td>
                        {d.structured
                          .map(
                            (s) =>
                              `${s.timing}; ${s.timestamp_capture}; ${s.conditions.join("; ")}`,
                          )
                          .join(" · ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Panel>
      <Panel title="Clinician-directed challenges">
        <details>
          <summary>Define and assign a challenge</summary>
          <Form
            label="Create challenge protocol"
            onSave={async (f) => {
              if (!protocolItems.length)
                throw new Error("Add the exact protocol foods.");
              await api("/precision/challenge-protocols", "POST", {
                key: f.get("key"),
                name: f.get("name"),
                items: protocolItems,
                instructions: f.get("instructions"),
                target_repeats: 2,
                eligibility: {},
              });
              const r = await api<{ items: typeof protocols }>(
                "/precision/challenge-protocols",
              );
              setProtocols(r.items.filter((p) => p.active));
              setNote(
                "Protocol saved; scheduling still requires explicit patient eligibility review.",
              );
            }}
          >
            <div className="form-grid">
              <Field label="Protocol identifier">
                <input
                  name="key"
                  required
                  pattern="[a-z0-9-]+"
                  minLength={2}
                  maxLength={80}
                />
              </Field>
              <Field label="Protocol name">
                <input name="name" required minLength={3} />
              </Field>
            </div>
            <Field label="Instructions and eligibility precautions">
              <textarea name="instructions" minLength={20} required />
            </Field>
            <FoodItems items={protocolItems} change={setProtocolItems} />
          </Form>
          <Form
            label="Load available protocols"
            onSave={async () => {
              const r = await api<{ items: typeof protocols }>(
                "/precision/challenge-protocols",
              );
              setProtocols(r.items.filter((p) => p.active));
            }}
          >
            <p className="fine">
              Only active protocols from this practice are listed.
            </p>
          </Form>
          {protocols.length > 0 && (
            <Form
              label="Assign reviewed challenge"
              onSave={async (f) => {
                await api(`/precision/patients/${pid}/challenges`, "POST", {
                  protocol_id: f.get("protocol"),
                  scheduled_for: utcTime(f.get("at")),
                  episode_id: data.episodes[0]?.id || null,
                  clinical_authorization: f.get("authorization"),
                  conditions: {},
                });
                setNote(
                  "Challenge assigned with clinical authorization recorded.",
                );
                refresh();
              }}
            >
              <Field label="Challenge protocol">
                <select name="protocol">
                  {protocols.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Scheduled time">
                <input
                  name="at"
                  type="datetime-local"
                  defaultValue={localTime()}
                  required
                />
              </Field>
              <Field label="Clinical eligibility review and authorization">
                <textarea name="authorization" required minLength={10} />
              </Field>
            </Form>
          )}
          <Form
            label="Record supervised meal start"
            onSave={async (f) => {
              await api(
                `/precision/patients/${pid}/meal-starts/supervised`,
                "POST",
                {
                  observed_start_at: utcTime(f.get("at")),
                  mode: f.get("mode"),
                  meal_id: f.get("meal") || null,
                },
              );
              setNote(
                "Supervised observation recorded; original timing remains preserved.",
              );
              refresh();
            }}
          >
            <Field label="Observed first-bite time">
              <input
                name="at"
                type="datetime-local"
                defaultValue={localTime()}
                required
              />
            </Field>
            <Field label="Observation method">
              <select name="mode">
                <option value="in_person">In person</option>
                <option value="video_call">Video call</option>
              </select>
            </Field>
            <Field label="Observed logged meal, optional">
              <select name="meal">
                <option value="">Link later</option>
                {data.meals.items.map((m) => (
                  <option key={m.id} value={m.id}>
                    {new Date(m.at).toLocaleString("en-CH")}
                  </option>
                ))}
              </select>
            </Field>
            <p className="fine">
              Submit only for a first bite that you directly observed.
            </p>
          </Form>
        </details>
      </Panel>
      <Panel title="Individual learning · research only">
        {!research ? (
          <Empty>
            Separate current research consent is required. Clinical predictions
            remain disabled.
          </Empty>
        ) : (
          <details>
            <summary>Research calibration and chronological evaluation</summary>
            <p>
              Uses this patient's own earlier measurements. No population prior
              is installed. No prospective clinical benefit has been
              demonstrated.
            </p>
            <Form
              label="Update individual research calibration"
              onSave={async (f) => {
                setResearchResult(
                  await api(`/precision/patients/${pid}/calibrations`, "POST", {
                    method: "individual-only-v1",
                    research_reference: f.get("reference"),
                  }),
                );
              }}
            >
              <Field label="Approved research protocol reference">
                <input name="reference" minLength={10} required />
              </Field>
            </Form>
            <Form
              label="Evaluate held-out chronological responses"
              onSave={async (f) => {
                setResearchResult(
                  await api(
                    `/precision/patients/${pid}/prospective-evaluation?split_at=${encodeURIComponent(utcTime(f.get("split")))}`,
                  ),
                );
              }}
            >
              <Field label="Prespecified history / evaluation boundary">
                <input
                  name="split"
                  type="datetime-local"
                  defaultValue={localTime(new Date(Date.now() - 7 * 86400000))}
                  required
                />
              </Field>
            </Form>
            {researchResult && (
              <pre
                className="research-result"
                aria-label="Research calibration result"
              >
                {JSON.stringify(researchResult, null, 2)}
              </pre>
            )}
            <p className="fine">
              Negative findings remain: unreliable population transfer, variable
              meal repeatability, no benefit from automatic timing shifts, and
              no proven treatment-selection efficacy.
            </p>
          </details>
        )}
      </Panel>
    </>
  );
}
