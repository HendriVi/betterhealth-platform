import { number } from "../api";
import { Tag } from "../components";
import { words } from "./shared";
type Ingredient = { food_id: string; name: string; grams: number };
export interface WeeklyContent {
  mode: string;
  days: {
    day: number;
    meals: {
      slot: string;
      name: string;
      servings: number;
      items: Ingredient[];
      evidence_class: string;
      response_information: string | null;
    }[];
    totals: Record<string, number>;
  }[];
  weekly_average: Record<string, number>;
  shopping_list: Ingredient[];
  rationale: string[];
  uncertainty: string;
  response_information_used: string[];
}
export default function WeeklyPlan({ content }: { content: WeeklyContent }) {
  return (
    <div className="weekly-plan">
      <Tag>{words(content.mode)}</Tag>
      {!content.response_information_used.length && (
        <p>
          No individual metabolic response information was used. This is a
          conventional plan.
        </p>
      )}
      {content.days.map((day) => (
        <details key={day.day}>
          <summary>
            Day {day.day} · {number(day.totals.energy, 0)} kcal
          </summary>
          <p>
            {["carbohydrate", "protein", "fat", "fiber"]
              .map((code) => `${code}: ${number(day.totals[code])} g`)
              .join(" · ")}
          </p>
          {day.meals.map((meal) => (
            <div className="meal-allocation" key={meal.slot}>
              <h4>
                {words(meal.slot)} · {meal.name}
              </h4>
              <p>
                {number(meal.servings, 2)} servings ·{" "}
                {words(meal.evidence_class)}
              </p>
              {meal.items.map((i) => (
                <p key={i.food_id}>
                  {i.name} · {number(i.grams)} g
                </p>
              ))}
            </div>
          ))}
        </details>
      ))}
      <details>
        <summary>Shopping list and rationale</summary>
        {content.shopping_list.map((i) => (
          <p key={i.food_id}>
            {i.name} · {number(i.grams)} g
          </p>
        ))}
        {content.rationale.map((r, i) => (
          <p key={i}>{r}</p>
        ))}
      </details>
      <p className="fine">{content.uncertainty}</p>
    </div>
  );
}
