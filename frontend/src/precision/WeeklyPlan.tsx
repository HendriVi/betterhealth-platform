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
  predicted_response_ranking_by_slot?: PrototypeRanking;
}
export interface PrototypeRanking {
  model_id: string | null;
  unit: string | null;
  per: string;
  notice: string;
  range_qualification: string | null;
  slots: Record<
    string,
    {
      recipe_id: string;
      name: string;
      estimate: number;
      pooled_residual_range_80: [number, number];
    }[]
  >;
  abstained: {
    recipe_id: string;
    slot: string;
    abstention_reasons: string[];
  }[];
}
// Patient views are calorie-free: energy (kcal) is recorded and planned internally and shown
// only to clinicians.
export default function WeeklyPlan({
  content,
  clinical = false,
}: {
  content: WeeklyContent;
  clinical?: boolean;
}) {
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
            Day {day.day}
            {clinical && <> · {number(day.totals.energy, 0)} kcal</>}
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
      {clinical && content.predicted_response_ranking_by_slot && (
        <PrototypeRankingView
          ranking={content.predicted_response_ranking_by_slot}
        />
      )}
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

// Clinician-only, research-only. Pooled ranges are population residual quantiles, not validated
// individual uncertainty, and are shown with that qualification.
function PrototypeRankingView({ ranking }: { ranking: PrototypeRanking }) {
  return (
    <details className="prototype-ranking">
      <summary>Experimental predicted response ranking (research only)</summary>
      <p className="fine">
        Not clinically validated. {ranking.notice} {ranking.range_qualification}
      </p>
      {Object.entries(ranking.slots).map(([slot, entries]) => (
        <div key={slot}>
          <h4>{words(slot)}</h4>
          {entries.map((e) => (
            <p key={e.recipe_id}>
              {e.name} · {number(e.estimate, 0)} {ranking.unit} · pooled range{" "}
              {number(e.pooled_residual_range_80[0], 0)}–
              {number(e.pooled_residual_range_80[1], 0)}
            </p>
          ))}
        </div>
      ))}
      {ranking.abstained.length > 0 && (
        <p className="fine">
          No prediction (abstained) for {ranking.abstained.length} recipe and
          slot combinations:{" "}
          {[
            ...new Set(ranking.abstained.flatMap((a) => a.abstention_reasons)),
          ].join("; ")}
        </p>
      )}
    </details>
  );
}
