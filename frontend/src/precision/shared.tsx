import { useState } from "react";
import { api, number } from "../api";
import { Button, Field } from "../components";
import type { Food } from "../types";
export type Item = { food_id: string; grams: number };
export type Distribution = {
  n: number;
  mean: number;
  sd: number | null;
  min: number;
  max: number;
};
export const localTime = (at = new Date()) =>
  new Date(at.getTime() - at.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
export const utcTime = (value: FormDataEntryValue | null) =>
  new Date(String(value)).toISOString();
export const words = (value: string) => value.replaceAll("_", " ");
export function Measured({ value }: { value?: Distribution | null }) {
  return value ? (
    <p>
      {value.n} observed{" "}
      {value.n === 1 ? "response (single observation)" : "responses"} · mean{" "}
      {number(value.mean)} · range {number(value.min)}–{number(value.max)}{" "}
      mmol/L·min. SD {number(value.sd)}. These are past measurements, not a
      prediction.
    </p>
  ) : (
    <p>No matching measured response. Missing evidence remains missing.</p>
  );
}
export function FoodItems({
  items,
  change,
}: {
  items: Item[];
  change: (items: Item[]) => void;
}) {
  const [query, setQuery] = useState(""),
    [foods, setFoods] = useState<Food[]>([]),
    [selected, setSelected] = useState(""),
    [grams, setGrams] = useState(100),
    [error, setError] = useState("");
  const [names, setNames] = useState<Record<string, string>>({});
  return (
    <div className="ingredient-editor">
      <div className="form-grid">
        <Field label="Find an ingredient">
          <input value={query} onChange={(e) => setQuery(e.target.value)} />
        </Field>
        <Button
          secondary
          onClick={async () => {
            try {
              const r = await api<{ items: Food[] }>(
                "/foods?q=" + encodeURIComponent(query) + "&limit=100",
              );
              setFoods(r.items);
              setSelected(r.items[0]?.id || "");
              setError("");
            } catch (e) {
              setError((e as Error).message);
            }
          }}
        >
          Search ingredients
        </Button>
      </div>
      {foods.length > 0 && (
        <div className="form-grid">
          <Field label="Ingredient">
            <select
              value={selected}
              onChange={(e) => setSelected(e.target.value)}
            >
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
              value={grams}
              onChange={(e) => setGrams(Number(e.target.value))}
            />
          </Field>
          <Button
            secondary
            onClick={() => {
              if (!selected || grams <= 0) return;
              change([
                ...items.filter((i) => i.food_id !== selected),
                { food_id: selected, grams },
              ]);
              setNames({
                ...names,
                [selected]:
                  foods.find((f) => f.id === selected)?.name || selected,
              });
            }}
          >
            Add ingredient
          </Button>
        </div>
      )}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {items.map((i) => (
        <p key={i.food_id}>
          {names[i.food_id] || "Selected ingredient"} · {number(i.grams)} g{" "}
          <button
            type="button"
            className="text-button"
            onClick={() => change(items.filter((x) => x.food_id !== i.food_id))}
          >
            Remove ingredient
          </button>
        </p>
      ))}
    </div>
  );
}
