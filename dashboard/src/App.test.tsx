import { fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const data = JSON.parse(readFileSync(resolve(__dirname, "../public/data/results.json"), "utf8"));

afterEach(() => vi.unstubAllGlobals());

const serve = (status: number, body: unknown) =>
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: status < 400, status, json: async () => body })));

describe("dashboard", () => {
  it("shows the agent-to-workflow strip and every design, and switches the measure", async () => {
    serve(200, data);
    render(<App />);
    expect(await screen.findByRole("img", { name: /^Once compiled/ })).toBeTruthy();
    expect(screen.getAllByRole("button", { pressed: false }).length).toBeGreaterThan(5);
    fireEvent.click(screen.getByRole("radio", { name: "Unrequested writes" }));
    expect(screen.getByRole("list", { name: /unrequested writes/i })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /ReAct, 70B/ }));
    expect(await screen.findByText(/the same on the 70B model/)).toBeTruthy();
  });

  it("replays a recorded trace for each scenario", async () => {
    serve(200, data);
    render(<App />);
    fireEvent.click(await screen.findByRole("radio", { name: /A name that fits two clients/ }));
    expect(await screen.findAllByText(/Right answer:/)).toBeTruthy();
    expect((await screen.findAllByText("ask_human")).length).toBeGreaterThan(0);
  });

  it("says what to run when there are no results, and offers a retry on errors", async () => {
    serve(404, {});
    const { unmount } = render(<App />);
    expect(await screen.findByText("No results yet")).toBeTruthy();
    unmount();
    serve(500, {});
    render(<App />);
    expect(await screen.findByRole("alert")).toBeTruthy();
  });
});
