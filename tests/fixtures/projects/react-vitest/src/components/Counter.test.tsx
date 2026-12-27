import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { Counter } from "./Counter";

describe("Counter", () => {
  it("starts at the given value", () => {
    render(<Counter start={2} />);
    expect(screen.getByText("2 clicks")).toBeTruthy();
  });

  it("counts clicks", () => {
    render(<Counter />);
    fireEvent.click(screen.getByText("Add"));
    expect(screen.getByText("1 click")).toBeTruthy();
  });
});
