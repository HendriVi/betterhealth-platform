import { useEffect, useState } from "react";
import { api, number } from "../api";
import { Button, Empty, Field, Form, Panel, Tag } from "../components";
import type { Data } from "../types";
import {
  FoodItems,
  Measured,
  localTime,
  utcTime,
  words,
  type Distribution,
  type Item,
} from "./shared";
import ClinicalPrecision from "./ClinicalPrecision";
interface MemoryGroup {
  distribution: Distribution;
  items?: { name: string }[];
}
interface Progress {
  status_meaning: string;
  data_completeness: {
    logged_meals: number;
    scored_responses: number;
    usable_responses: number;
    cgm_days_with_readings: number;
  };
  repeated_meals: {
    criterion: string;
    groups: Record<string, { evidence_class: string; cv_percent?: number }>;
  };
  measurement_quality: { note: string };
  notice: string;
}
interface Start {
  id: string;
  meal_id: string | null;
  reported_start_at: string;
  server_received_at: string;
  verification: { class: string; verified: boolean };
}
interface Challenge {
  id: string;
  status: string;
  scheduled_for: string;
  protocol: { name: string; instructions: string } | null;
  response_status: string | null;
  counts_for_repeatability: boolean;
}
interface Compared {
  alternatives: {
    label: string;
    evidence_class: string;
    measured: { distribution: Distribution | null };
    comparable: { distribution: Distribution | null };
    nutrients: Record<string, { value: number | null; unit: string }>;
    safety: {
      status: string;
      conflicts: { food: string; allergens: string[] }[];
      allergen_status_unreviewed: string[];
    };
    incomplete_nutrients: string[];
  }[];
  notice: string;
}
export default function Precision({
  pid,
  data,
  clinical = false,
  saved,
}: {
  pid: string;
  data: Data;
  clinical?: boolean;
  saved: () => void;
}) {
  const [progress, setProgress] = useState<Progress>(),
    [groups, setGroups] = useState<Record<string, MemoryGroup>>({}),
    [starts, setStarts] = useState<Start[]>([]),
    [challenges, setChallenges] = useState<Challenge[]>([]),
    [revision, setRevision] = useState(0),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const mealKey = data.meals.items.map((m) => m.id).join(",");
  const refresh = () => {
    setRevision((r) => r + 1);
    saved();
  };
  useEffect(() => {
    let active = true;
    setProgress(undefined);
    setError("");
    (async () => {
      try {
        const memory = await api<{ groups: Record<string, MemoryGroup> }>(
          `/precision/patients/${pid}/responses`,
        );
        const [p, s, c] = await Promise.all([
          api<Progress>(`/precision/patients/${pid}/calibration-progress`),
          api<{ items: Start[] }>(`/precision/patients/${pid}/meal-starts`),
          api<{ items: Challenge[] }>(`/precision/patients/${pid}/challenges`),
        ]);
        if (active) {
          setGroups(memory.groups);
          setProgress(p);
          setStarts(s.items);
          setChallenges(c.items);
        }
      } catch (e) {
        if (active) setError((e as Error).message);
      }
    })();
    return () => {
      active = false;
    };
  }, [pid, mealKey, revision]);
  const research =
    clinical &&
    [...data.consents].reverse().find((c) => c.kind === "research")?.granted ===
      true;
  return (
    <div className="precision-workspace">
      <Panel title="Individual measured-response memory">
        <p>
          Two-hour positive iAUC · harmonized convention · whole meals only.
          Measured evidence remains separate from experimental estimates.
        </p>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {!progress && !error && (
          <p role="status">Loading measured responses…</p>
        )}
        {progress && (
          <>
            <div className="metric-strip">
              {[
                ["Logged meals", progress.data_completeness.logged_meals],
                [
                  "Scored responses",
                  progress.data_completeness.scored_responses,
                ],
                [
                  "Usable for research",
                  progress.data_completeness.usable_responses,
                ],
                ["CGM days", progress.data_completeness.cgm_days_with_readings],
              ].map(([label, value]) => (
                <div key={label}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                </div>
              ))}
            </div>
            <p>{progress.status_meaning}</p>
            <p className="fine">
              {progress.repeated_meals.criterion}. This repeatability criterion
              is a design convention, not clinical validation.
            </p>
            {Object.keys(groups).length === 0 && (
              <Empty>No scorable whole-meal responses yet.</Empty>
            )}
            {Object.entries(groups).map(([key, group]) => (
              <details key={key}>
                <summary>
                  {data.meals.items
                    .find((m) => m.group === key)
                    ?.items.map((i) => i.name)
                    .join(" + ") || "Measured whole meal"}{" "}
                  ·{" "}
                  {words(
                    progress.repeated_meals.groups[key]?.evidence_class ||
                      "single observation",
                  )}
                </summary>
                <Measured value={group.distribution} />
                <p>
                  Within-person CV:{" "}
                  {number(progress.repeated_meals.groups[key]?.cv_percent)}%
                </p>
              </details>
            ))}
            <p className="fine">{progress.measurement_quality.note}</p>
          </>
        )}
      </Panel>
      <Panel title="Meal timing">
        <p>
          Confirm at the first bite. The server receipt is retained separately
          from your reported time. Ordinary meal logging does not verify a meal
          start.
        </p>
        <Form
          label="Confirm meal start now"
          onSave={async () => {
            await api(`/precision/patients/${pid}/meal-starts`, "POST", {
              capture_mode: "realtime",
            });
            setNotice("Meal start recorded. Link your meal after logging it.");
            refresh();
          }}
        >
          <p className="fine">Use this button only when you begin eating.</p>
        </Form>
        {notice && (
          <p role="status" className="notice">
            {notice}
          </p>
        )}
        {starts
          .slice(-10)
          .reverse()
          .map((start) => (
            <details key={start.id}>
              <summary>
                {new Date(start.reported_start_at).toLocaleString("en-CH")} ·{" "}
                {words(start.verification.class)}
              </summary>
              <p>
                Server received{" "}
                {new Date(start.server_received_at).toLocaleString("en-CH")}.
                Independently verified:{" "}
                {start.verification.verified ? "yes" : "no"}.
              </p>
              {!start.meal_id && (
                <Form
                  label="Link logged meal"
                  onSave={async (f) => {
                    await api(
                      `/precision/meal-starts/${start.id}/link`,
                      "POST",
                      { meal_id: f.get("meal") },
                    );
                    refresh();
                  }}
                >
                  <Field label="Logged meal">
                    <select name="meal" required>
                      <option value="">Select a meal</option>
                      {data.meals.items.map((m) => (
                        <option key={m.id} value={m.id}>
                          {new Date(m.at).toLocaleString("en-CH")} ·{" "}
                          {m.items.map((i) => i.name).join(" + ")}
                        </option>
                      ))}
                    </select>
                  </Field>
                </Form>
              )}
              <Form
                label="Save timing correction"
                onSave={async (f) => {
                  await api(
                    `/precision/meal-starts/${start.id}/corrections`,
                    "POST",
                    {
                      reported_start_at: utcTime(f.get("time")),
                      reason: f.get("reason"),
                    },
                  );
                  refresh();
                }}
              >
                <div className="form-grid">
                  <Field label="Corrected reported time">
                    <input
                      name="time"
                      type="datetime-local"
                      defaultValue={localTime(
                        new Date(start.reported_start_at),
                      )}
                      required
                    />
                  </Field>
                  <Field label="Reason for correction">
                    <input
                      name="reason"
                      minLength={3}
                      maxLength={500}
                      required
                    />
                  </Field>
                </div>
                <p className="fine">
                  The original entry remains in the audit history.
                </p>
              </Form>
            </details>
          ))}
      </Panel>
      <Comparison pid={pid} clinical={clinical} />
      <Panel title="Clinician-assigned meal challenges">
        {!challenges.length && (
          <Empty>
            No challenge assigned. The application does not prescribe
            challenges.
          </Empty>
        )}
        {challenges.map((c) => (
          <details key={c.id}>
            <summary>
              {c.protocol?.name || "Assigned challenge"} · {words(c.status)}
            </summary>
            <p>{new Date(c.scheduled_for).toLocaleString("en-CH")}</p>
            <p>{c.protocol?.instructions}</p>
            {c.status === "scheduled" && (
              <Form
                label="Record completed challenge"
                onSave={async (f) => {
                  await api(`/precision/challenges/${c.id}/record`, "POST", {
                    meal_id: f.get("meal"),
                    conditions: {
                      fasting_confirmed: f.has("fasting"),
                      no_food_after_confirmed: f.has("food"),
                      no_strenuous_activity_confirmed: f.has("activity"),
                    },
                  });
                  refresh();
                }}
              >
                <Field label="Actual logged meal">
                  <select name="meal" required>
                    <option value="">Select a meal</option>
                    {data.meals.items.map((m) => (
                      <option value={m.id} key={m.id}>
                        {new Date(m.at).toLocaleString("en-CH")} ·{" "}
                        {m.items.map((i) => i.name).join(" + ")}
                      </option>
                    ))}
                  </select>
                </Field>
                <label className="check">
                  <input type="checkbox" name="fasting" />
                  Fasting conditions were met
                </label>
                <label className="check">
                  <input type="checkbox" name="food" />
                  No other food in the response window
                </label>
                <label className="check">
                  <input type="checkbox" name="activity" />
                  Activity conditions were met
                </label>
              </Form>
            )}
            <p>
              Scorable repeat: {c.counts_for_repeatability ? "yes" : "no"}.
              Response: {words(c.response_status || "not available")}.
            </p>
          </details>
        ))}
      </Panel>
      {clinical && (
        <ClinicalPrecision
          pid={pid}
          data={data}
          research={research}
          refresh={refresh}
        />
      )}
    </div>
  );
}
function Comparison({
  pid,
  clinical = false,
}: {
  pid: string;
  clinical?: boolean;
}) {
  const [items, setItems] = useState<Item[][]>([[], []]),
    [result, setResult] = useState<Compared>();
  return (
    <Panel title="Compare proposed meals">
      <p>
        Compare composition and your own past observations before eating. This
        does not log consumption, assign a food score or predict a future
        response.
      </p>
      <Form
        label="Compare proposed meals"
        onSave={async (f) => {
          if (items.some((i) => !i.length))
            throw new Error("Add an ingredient to each proposed meal.");
          setResult(
            await api<Compared>(
              `/precision/patients/${pid}/prospective-meals`,
              "POST",
              {
                mode: "descriptive",
                planned_at: utcTime(f.get("planned")),
                timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
                alternatives: items.map((i, n) => ({
                  label: f.get("label" + n),
                  preparation: f.get("prep" + n),
                  items: i,
                })),
              },
            ),
          );
        }}
      >
        <Field label="Planned meal time">
          <input
            name="planned"
            type="datetime-local"
            defaultValue={localTime()}
            required
          />
        </Field>
        <div className="two-columns">
          {items.map((list, n) => (
            <fieldset key={n}>
              <legend>Option {n + 1}</legend>
              <Field label={`Option ${n + 1} name`}>
                <input
                  name={"label" + n}
                  defaultValue={"Option " + (n + 1)}
                  required
                  maxLength={120}
                />
              </Field>
              <Field label={`Option ${n + 1} preparation`}>
                <input name={"prep" + n} maxLength={500} />
              </Field>
              <FoodItems
                items={list}
                change={(value) =>
                  setItems(items.map((old, i) => (i === n ? value : old)))
                }
              />
            </fieldset>
          ))}
        </div>
      </Form>
      {result && (
        <div role="status">
          <p>{result.notice}</p>
          {result.alternatives.map((a) => (
            <div className="meal-allocation" key={a.label}>
              <h3>{a.label}</h3>
              <Tag>{words(a.evidence_class)}</Tag>
              <Measured value={a.measured.distribution} />
              {a.comparable.distribution && (
                <p>
                  Related meals: {a.comparable.distribution.n} observations.
                  Context only; these meals are not equivalent.
                </p>
              )}
              <p>
                {Object.entries(a.nutrients)
                  .filter(([k]) =>
                    (clinical
                      ? ["energy", "carbohydrate", "protein", "fiber"]
                      : ["carbohydrate", "protein", "fiber"]
                    ).includes(k),
                  )
                  .map(([k, v]) => `${k}: ${number(v.value)} ${v.unit}`)
                  .join(" · ")}
              </p>
              {a.incomplete_nutrients.length > 0 && (
                <p>
                  Incomplete nutrient data: {a.incomplete_nutrients.join(", ")}
                </p>
              )}
              <p>
                Allergen review: {words(a.safety.status)}.{" "}
                {a.safety.conflicts
                  .map((c) => `${c.food}: ${c.allergens.join(", ")}`)
                  .join("; ")}
                {a.safety.allergen_status_unreviewed.length > 0 &&
                  ` Unreviewed: ${a.safety.allergen_status_unreviewed.join(", ")}`}
              </p>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}
