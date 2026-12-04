// @vitest-environment jsdom
import React from "react";
import { it, expect } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { PlanDetails } from "../Client";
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
  expect(screen.getByText(/Day 1 · Not available kcal/)).toBeTruthy();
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
