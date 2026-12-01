// @vitest-environment jsdom
import React from "react";
import { describe, it, expect } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { SignalChart } from "./components";
import { number } from "./api";
describe("measurement presentation", () => {
  it("never represents missing values as zero", () => {
    expect(number(null)).toBe("Not available");
    expect(number(undefined)).toBe("Not available");
    expect(number(0)).toBe("0");
  });
  it("shows missing-data gaps and an accessible table", () => {
    render(
      <SignalChart
        points={[
          ["2026-01-01T10:00:00Z", 5],
          ["2026-01-01T10:05:00Z", 6],
          ["2026-01-01T12:00:00Z", 5.5],
          ["2026-01-01T12:05:00Z", 5],
        ]}
        label="Measured glucose"
      />,
    );
    expect(document.querySelectorAll("polyline")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Show data table" }));
    expect(screen.getByRole("table")).toBeTruthy();
    expect(screen.getByRole("img").getAttribute("aria-label")).toContain(
      "Measured",
    );
    cleanup();
  });
});
