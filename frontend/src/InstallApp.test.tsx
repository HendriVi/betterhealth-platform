// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import InstallApp, { NetworkStatus } from "./InstallApp";
beforeEach(() => {
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockReturnValue({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }),
  );
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open");
  };
  Object.defineProperty(navigator, "onLine", {
    configurable: true,
    value: true,
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
describe("installation and disconnected use", () => {
  it("gives German device-specific instructions and distinguishes the laptop address from the phone address", () => {
    render(<InstallApp locale="de" />);
    fireEvent.click(screen.getByRole("button", { name: "Als App verwenden" }));
    expect(screen.getByRole("dialog").lang).toBe("de");
    expect(screen.getByText(/Zum Home-Bildschirm/)).toBeTruthy();
    expect(screen.getByText(/127.0.0.1 auf dem Telefon/)).toBeTruthy();
    expect(
      screen.getByText(/keine Gesundheitsdaten für die Offline-Nutzung/),
    ).toBeTruthy();
    fireEvent.click(
      screen.getByRole("button", { name: "Installationshinweise schliessen" }),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("requests the browser installation only after a user click", async () => {
    render(<InstallApp locale="en" />);
    const prompt = vi.fn().mockResolvedValue(undefined);
    const event = new Event("beforeinstallprompt", { cancelable: true });
    Object.assign(event, {
      prompt,
      userChoice: Promise.resolve({ outcome: "accepted" }),
    });
    fireEvent(window, event);
    expect(event.defaultPrevented).toBe(true);
    expect(prompt).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Use as app" }));
    fireEvent.click(
      screen.getByRole("button", { name: "Install BetterHealth" }),
    );
    await waitFor(() => expect(prompt).toHaveBeenCalledTimes(1));
    fireEvent(window, new Event("appinstalled"));
    expect(screen.getByRole("status").textContent).toContain(
      "installed on this device",
    );
    expect(
      screen.queryByRole("button", { name: "Install BetterHealth" }),
    ).toBeNull();
  });
  it("keeps manual instructions available when installation fails", async () => {
    render(<InstallApp locale="en" />);
    const event = new Event("beforeinstallprompt", { cancelable: true });
    Object.assign(event, {
      prompt: vi.fn().mockRejectedValue(new Error("unavailable")),
      userChoice: Promise.resolve({ outcome: "dismissed" }),
    });
    fireEvent(window, event);
    fireEvent.click(screen.getByRole("button", { name: "Use as app" }));
    fireEvent.click(
      screen.getByRole("button", { name: "Install BetterHealth" }),
    );
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toContain("not completed"),
    );
    expect(screen.getByText(/Open this address in Safari/)).toBeTruthy();
  });
  it("shows and clears the connection warning without reloading or queuing changes", () => {
    render(<NetworkStatus locale="de" />);
    expect(screen.queryByRole("status")).toBeNull();
    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      value: false,
    });
    fireEvent(window, new Event("offline"));
    expect(screen.getByRole("status").textContent).toContain(
      "Änderungen können erst",
    );
    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      value: true,
    });
    fireEvent(window, new Event("online"));
    expect(screen.queryByRole("status")).toBeNull();
  });
});
