import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Badge, Button, DataBadge, Empty, ErrorNote, Tabs } from "@/components/ui";
import { compact, money, pct, tone } from "@/lib/format";

describe("format", () => {
  it("formats INR with Indian grouping and USD", () => {
    expect(money(1000000, "INR")).toBe("₹10,00,000.00");
    expect(money(1234.5, "USD")).toBe("$1,234.50");
    expect(money(null)).toBe("—");
  });
  it("formats lakh/crore and percentages", () => {
    expect(compact(25_000_000, "INR")).toBe("₹2.50 Cr");
    expect(compact(250_000, "INR")).toBe("₹2.50 L");
    expect(pct(1.234)).toBe("+1.23%");
    expect(pct(-2)).toBe("-2.00%");
    expect(tone(1)).toBe("text-up");
    expect(tone(-1)).toBe("text-down");
  });
});

describe("ui", () => {
  it("Button fires onClick and is disabled while loading", () => {
    const fn = vi.fn();
    const { rerender } = render(<Button onClick={fn}>Go</Button>);
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    expect(fn).toHaveBeenCalledTimes(1);
    rerender(<Button onClick={fn} loading>Go</Button>);
    expect(screen.getByRole("button")).toBeDisabled();
  });
  it("DataBadge labels every data type", () => {
    for (const [t, label] of [["real_time", "Real-time"], ["delayed", "Delayed"], ["end_of_day", "End-of-day"], ["historical", "Historical"]]) {
      const { unmount } = render(<DataBadge type={t} provider="twelvedata" />);
      expect(screen.getByText(label)).toBeInTheDocument();
      unmount();
    }
  });
  it("Tabs switch selection", () => {
    const onChange = vi.fn();
    render(<Tabs value="a" onChange={onChange} tabs={[{ id: "a", label: "A" }, { id: "b", label: "B" }]} />);
    expect(screen.getByRole("tab", { name: "A" })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: "B" }));
    expect(onChange).toHaveBeenCalledWith("b");
  });
  it("ErrorNote shows message with alert role; Empty and Badge render", () => {
    render(<><ErrorNote error={new Error("boom")} /><Empty title="Nothing" /><Badge tone="up">ok</Badge></>);
    expect(screen.getByRole("alert")).toHaveTextContent("boom");
    expect(screen.getByText("Nothing")).toBeInTheDocument();
  });
});
