import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => cleanup());
import type { CheckoutPreviewData } from "../api/client";
import CheckoutPreview from "./CheckoutPreview";

function fixture(overrides: Partial<CheckoutPreviewData> = {}): CheckoutPreviewData {
  return {
    confirmation_id: "conf-1",
    expires_at: "2026-12-27T12:00:00Z",
    restaurant_id: "R001",
    items: [
      {
        dish_id: "D0001",
        name: "Masala Dosa",
        restaurant_id: "R001",
        unit_price_paise: 34300,
        quantity: 2,
        line_total_paise: 68600,
        prep_minutes: 15,
      },
    ],
    subtotal_paise: 68600,
    fee_paise: 0,
    tax_paise: 0,
    total_paise: 68600,
    high_value: false,
    cart_version: 1,
    profile_version: 1,
    eta_minutes: 25,
    travel_unavailable: true,
    eta_basis: "city_centroid_proxy",
    ...overrides,
  };
}

describe("CheckoutPreview", () => {
  it("renders backend totals verbatim", () => {
    render(<CheckoutPreview preview={fixture()} onApprove={vi.fn()} />);
    expect(screen.getByText("Masala Dosa")).toBeInTheDocument();
    expect(screen.getAllByText("₹686").length).toBeGreaterThan(0);
    expect(
      screen.getByRole("button", { name: /approve & place/i }),
    ).not.toBeDisabled();
  });

  it("gates high-value approval behind the acknowledgement checkbox", async () => {
    const onApprove = vi.fn(async () => {});
    render(
      <CheckoutPreview
        preview={fixture({ high_value: true, total_paise: 205800 })}
        onApprove={onApprove}
      />,
    );
    const button = screen.getByRole("button", { name: /approve & place/i });
    expect(button).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/confirm this order/i));
    expect(button).not.toBeDisabled();
    fireEvent.click(button);
    expect(onApprove).toHaveBeenCalledWith(true);
  });
});
