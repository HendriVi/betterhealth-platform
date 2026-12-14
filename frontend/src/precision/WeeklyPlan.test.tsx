// @vitest-environment jsdom
import React from "react";
import { it, expect } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { PlanDetails } from "../Client";
import WeeklyPlan from "./WeeklyPlan";
it("renders a weekly plan with array rationale and states conventional fallback", () => {
  render(
    <PlanDetails
      plan={{
        id: "synthetic",
        created_at: "2026-01-01",
        strategy: "maintenance",
        status: "approved",
        version: 1,
        content: {
          version: "planner-v1",
          mode: "measured_response",
          days: [{ day: 1, meals: [], totals: {} }],
          weekly_average: {},
          shopping_list: [],
          rationale: ["Synthetic rationale"],
          uncertainty: "Micronutrients require review",
          response_information_used: [],
        },
      }}
    />,
  );
  expect(screen.getByText(/This is a conventional plan/)).toBeTruthy();
  // Patient view is calorie-free.
  expect(screen.getByText("Day 1")).toBeTruthy();
  expect(screen.queryByText(/kcal/)).toBeNull();
  expect(screen.getByText("Synthetic rationale")).toBeTruthy();
  cleanup();
});

it("preserves original plans whose unrelated days array is not a weekly planner contract", () => {
  render(
    <PlanDetails
      plan={{
        id: "legacy",
        created_at: "2026-01-01",
        strategy: "maintenance",
        status: "draft",
        version: 1,
        content: {
          days: [{ day: 1 }],
          rationale: "Original conventional rationale",
          nutrients: { energy: 1900 },
          uncertainty: "Review required",
        },
      }}
    />,
  );
  expect(screen.getByText("Original conventional rationale")).toBeTruthy();
  expect(screen.getByText("Review required")).toBeTruthy();
  cleanup();
});

const weekly = {
  id: "synthetic",
  created_at: "2026-01-01",
  strategy: "maintenance",
  status: "approved",
  version: 1,
  content: {
    version: "planner-v1",
    mode: "conventional",
    days: [{ day: 1, meals: [], totals: { energy: 2000, carbohydrate: 200 } }],
    weekly_average: {},
    shopping_list: [],
    rationale: [],
    uncertainty: "",
    response_information_used: [],
  },
};

it("shows energy only in the clinician view; the patient view stays calorie-free", () => {
  render(<PlanDetails plan={weekly} />);
  expect(screen.queryByText(/kcal/)).toBeNull();
  expect(screen.getByText(/carbohydrate: 200/)).toBeTruthy();
  cleanup();
  render(<PlanDetails plan={weekly} clinical />);
  expect(document.body.textContent).toMatch(/2.?000 kcal/);
  cleanup();
});

it("hides energy from legacy plan nutrients for patients", () => {
  const legacy = {
    ...weekly,
    content: {
      nutrients: { energy: 1900, protein: 80 },
      uncertainty: "Review",
    },
  };
  render(<PlanDetails plan={legacy} />);
  expect(screen.queryByText(/kcal/)).toBeNull();
  expect(screen.getByText("protein")).toBeTruthy();
  cleanup();
  render(<PlanDetails plan={legacy} clinical />);
  expect(screen.getByText("kcal")).toBeTruthy();
  cleanup();
});

it("shows the experimental prototype ranking only to clinicians, with range qualification", () => {
  const content = {
    mode: "research_draft",
    days: [{ day: 1, meals: [], totals: { energy: 2000 } }],
    weekly_average: {},
    shopping_list: [],
    rationale: [],
    uncertainty: "Synthetic",
    response_information_used: ["experimental_prediction"],
    predicted_response_ranking_by_slot: {
      model_id: "zeevi-prototype-catboost-v1",
      unit: "mg/dl*h",
      per: "one serving",
      notice: "Synthetic notice.",
      range_qualification: "Not a validated individual prediction interval.",
      slots: {
        lunch: [
          {
            recipe_id: "r1",
            name: "Synthetic lentil bowl",
            estimate: 40,
            pooled_residual_range_80: [20, 70] as [number, number],
          },
        ],
      },
      abstained: [
        {
          recipe_id: "r2",
          slot: "dinner",
          abstention_reasons: ["outside training range"],
        },
      ],
    },
  };
  render(<WeeklyPlan content={content} />);
  expect(screen.queryByText(/Experimental predicted response/)).toBeNull();
  expect(screen.queryByText(/Synthetic lentil bowl/)).toBeNull();
  cleanup();
  render(<WeeklyPlan content={content} clinical />);
  const text = document.body.textContent ?? "";
  expect(text).toMatch(
    /Experimental predicted response ranking \(research only\)/,
  );
  expect(text).toMatch(/Not clinically validated/);
  expect(text).toMatch(/Not a validated individual prediction interval/);
  expect(text).toMatch(
    /Synthetic lentil bowl · 40 mg\/dl\*h · pooled range 20–70/,
  );
  expect(text).toMatch(/outside training range/);
  cleanup();
});
