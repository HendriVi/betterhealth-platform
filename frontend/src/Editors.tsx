import { useEffect, useState } from "react";
import { api, stamp } from "./api";
import { Dialog, Field, Form, Button } from "./components";
import type { Food, Meal } from "./types";
export function MealEditor({
  pid,
  close,
  saved,
  initial,
}: {
  pid: string;
  close: () => void;
  saved: () => void;
  initial?: Meal;
}) {
  const [foods, setFoods] = useState<Food[]>([]),
    [q, setQ] = useState(""),
    [error, setError] = useState(""),
    [items, setItems] = useState(
      initial?.items.map((i) => ({ food_id: i.food_id, grams: i.grams })) || [
        { food_id: "", grams: 100 },
      ],
    );
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      api<{ items: Food[] }>("/foods?limit=100&q=" + encodeURIComponent(q))
        .then((r) => {
          if (active) setFoods(r.items);
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    }, 150);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [q]);
  return (
    <Dialog
      title={initial ? "Repeat or correct a meal" : "Log a meal"}
      close={close}
    >
      <p className="muted">
        Record what you actually ate. Logging works with or without a glucose
        sensor.
      </p>
      <Form
        label="Save confirmed meal"
        onSave={async (f) => {
          await api("/meals?patient_id=" + pid, "POST", {
            ...stamp(),
            measured_at: new Date(String(f.get("at"))).toISOString(),
            items,
            preparation: f.get("preparation"),
            confirmed: f.get("confirmed") === "on",
            ...(initial && f.get("correction") === "on"
              ? { supersedes_id: initial.id }
              : {}),
          });
          saved();
        }}
      >
        <Field label="Find food">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search the food database"
          />
        </Field>
        {error && <p role="alert">{error}</p>}
        {items.map((item, index) => (
          <div className="ingredient" key={index}>
            <Field label={`Food ${index + 1}`}>
              <select
                value={item.food_id}
                required
                onChange={(e) =>
                  setItems(
                    items.map((v, i) =>
                      i === index ? { ...v, food_id: e.target.value } : v,
                    ),
                  )
                }
              >
                <option value="">Choose a food</option>
                {initial?.items
                  .filter((v) => !foods.some((f) => f.id === v.food_id))
                  .map((v) => (
                    <option key={v.food_id} value={v.food_id}>
                      {v.name}
                    </option>
                  ))}
                {foods.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Weight (g)">
              <input
                type="number"
                min="1"
                max="10000"
                value={item.grams}
                required
                onChange={(e) =>
                  setItems(
                    items.map((v, i) =>
                      i === index ? { ...v, grams: Number(e.target.value) } : v,
                    ),
                  )
                }
              />
            </Field>
            {items.length > 1 && (
              <button
                type="button"
                className="text-button"
                onClick={() => setItems(items.filter((_, i) => i !== index))}
              >
                Remove ingredient {index + 1}
              </button>
            )}
          </div>
        ))}
        <Button
          secondary
          onClick={() => setItems([...items, { food_id: "", grams: 100 }])}
        >
          Add ingredient
        </Button>
        <Field label="Preparation">
          <input
            name="preparation"
            defaultValue={initial?.preparation || "Prepared as eaten"}
            required
          />
        </Field>
        <Field label="When did you eat?">
          <input
            type="datetime-local"
            name="at"
            defaultValue={new Date(
              Date.now() - new Date().getTimezoneOffset() * 60000,
            )
              .toISOString()
              .slice(0, 16)}
            required
          />
        </Field>
        <label className="check">
          <input name="confirmed" type="checkbox" required /> I confirm these
          ingredients and portions.
        </label>
        {initial && (
          <label className="check">
            <input name="correction" type="checkbox" /> Correct the original
            entry; preserve its previous version.
          </label>
        )}
      </Form>
    </Dialog>
  );
}
export function DiaryEditor({
  kind,
  pid,
  close,
  saved,
}: {
  kind: string;
  pid: string;
  close: () => void;
  saved: () => void;
}) {
  const [ratings, setRatings] = useState({
    mood: 5,
    energy: 5,
    concentration: 5,
    recovery: 5,
  });
  const titles: Record<string, string> = {
    checkin: "Your daily check-in",
    sleep: "Log sleep",
    activity: "Log movement",
    medication_adherence: "Medication diary",
    plan_adherence: "How is your plan going?",
    adverse_event: "Report an issue",
  };
  return (
    <Dialog title={titles[kind] || "Care diary"} close={close}>
      <p className="muted">
        {kind === "checkin"
          ? "How do you feel today? A brief snapshot, not a diagnosis."
          : "Record your experience. Your care team can review it; this service is not continuously monitored."}
      </p>
      <Form
        onSave={async (f) => {
          const details =
            kind === "checkin"
              ? ratings
              : kind === "sleep"
                ? { sleep_hours: Number(f.get("value")), note: f.get("note") }
                : kind === "activity"
                  ? {
                      activity_minutes: Number(f.get("value")),
                      note: f.get("note"),
                    }
                  : { note: f.get("note") };
          await api(`/product/patients/${pid}/diary`, "POST", {
            ...stamp(),
            kind,
            details,
            external_id: crypto.randomUUID(),
          });
          saved();
        }}
      >
        {kind === "checkin" ? (
          Object.entries(ratings).map(([key, v]) => (
            <Field
              key={key}
              label={`${key === "concentration" ? "Focus" : key[0].toUpperCase() + key.slice(1)} · ${v}/10`}
              hint="0 very low · 10 very high"
            >
              <input
                type="range"
                min="0"
                max="10"
                step="1"
                value={v}
                onChange={(e) =>
                  setRatings({ ...ratings, [key]: Number(e.target.value) })
                }
              />
            </Field>
          ))
        ) : (
          <>
            {(kind === "sleep" || kind === "activity") && (
              <Field
                label={
                  kind === "sleep"
                    ? "Sleep duration (hours)"
                    : "Activity duration (minutes)"
                }
              >
                <input
                  name="value"
                  type="number"
                  min="0"
                  max={kind === "sleep" ? 24 : 1440}
                  step="0.1"
                  required
                />
              </Field>
            )}
            <Field
              label={
                kind === "medication_adherence"
                  ? "Medication, timing, adherence or changes"
                  : "Notes and context"
              }
            >
              <textarea
                name="note"
                rows={4}
                required={kind !== "sleep" && kind !== "activity"}
              />
            </Field>
          </>
        )}
        {kind === "adverse_event" && (
          <p className="notice">
            If you are in immediate danger, contact local emergency services.
            This form does not provide an emergency response.
          </p>
        )}
      </Form>
    </Dialog>
  );
}
export function IntakeEditor({
  pid,
  close,
  saved,
}: {
  pid: string;
  close: () => void;
  saved: () => void;
}) {
  return (
    <Dialog title="Your baseline intake" close={close}>
      <Form
        label="Save intake"
        onSave={async (f) => {
          const list = (key: string) =>
            String(f.get(key) || "")
              .split("\n")
              .map((s) => s.trim())
              .filter(Boolean);
          await api("/onboarding?patient_id=" + pid, "POST", {
            height_cm: Number(f.get("height")),
            weight_kg: Number(f.get("weight")),
            waist_cm: f.get("waist") ? Number(f.get("waist")) : null,
            sleep_hours: Number(f.get("sleep")),
            activity: f.get("activity"),
            symptoms: list("symptoms"),
            goals: list("goals"),
            medical_history: list("history"),
            psychiatric_history: list("psychiatric"),
            medications: list("medications"),
            allergies: list("allergies"),
            restrictions: list("restrictions"),
          });
          saved();
        }}
      >
        <div className="form-grid">
          <Field label="Height (cm)">
            <input name="height" type="number" min="51" max="259" required />
          </Field>
          <Field label="Weight (kg)">
            <input
              name="weight"
              type="number"
              min="21"
              max="499"
              step="0.1"
              required
            />
          </Field>
          <Field label="Waist (cm, optional)">
            <input name="waist" type="number" min="21" max="299" />
          </Field>
          <Field label="Typical sleep (hours)">
            <input
              name="sleep"
              type="number"
              min="0"
              max="24"
              step="0.1"
              required
            />
          </Field>
        </div>
        <Field label="Usual movement">
          <input name="activity" required />
        </Field>
        {[
          ["goals", "Your goals"],
          ["symptoms", "Symptoms"],
          ["history", "Medical history, including any prior head injury"],
          ["psychiatric", "Mental health history and prior treatment"],
          ["medications", "Medications and supplements"],
          ["allergies", "Allergies and intolerances"],
          ["restrictions", "Dietary restrictions and preferences"],
        ].map(([key, label]) => (
          <Field key={key} label={label} hint="One entry per line">
            <textarea name={key} rows={2} required={key === "goals"} />
          </Field>
        ))}
      </Form>
    </Dialog>
  );
}
export function MedicationEditor({
  pid,
  close,
  saved,
}: {
  pid: string;
  close: () => void;
  saved: () => void;
}) {
  return (
    <Dialog title="Record a medication" close={close}>
      <p className="notice">
        Record an existing medication. This is not a prescription or advice to
        change a dose.
      </p>
      <Form
        onSave={async (f) => {
          await api("/medications?patient_id=" + pid, "POST", {
            name: f.get("name"),
            category: f.get("category"),
            dose: Number(f.get("dose")),
            unit: f.get("unit"),
            started_at: new Date(String(f.get("date"))).toISOString(),
            source: "self_reported",
          });
          saved();
        }}
      >
        <Field label="Medication or supplement name">
          <input name="name" required />
        </Field>
        <Field label="Category">
          <select name="category">
            <option value="medication">Medication</option>
            <option value="supplement">Supplement</option>
          </select>
        </Field>
        <div className="form-grid">
          <Field label="Dose">
            <input type="number" name="dose" min="0" step="0.01" required />
          </Field>
          <Field label="Dose unit">
            <input name="unit" placeholder="e.g. mg" required />
          </Field>
        </div>
        <Field label="Started on">
          <input name="date" type="date" required />
        </Field>
      </Form>
    </Dialog>
  );
}
