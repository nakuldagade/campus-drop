import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { API_BASE_URL } from "@/lib/env";
import { server } from "@/test/msw";
import { renderApp } from "@/test/render";
import { PaymentMethodPicker } from "./PaymentMethodPicker";

const serve = (body: object) =>
  server.use(
    http.get(`${API_BASE_URL}/rooms/7K3QMD/payment-options`, () => HttpResponse.json(body)),
  );

describe("PaymentMethodPicker", () => {
  it("offers only what Swiggy allows (COD only)", async () => {
    serve({ cod: true, upi: false, upi_flow: null, default: "COD" });
    renderApp(<PaymentMethodPicker code="7K3QMD" enabled value="COD" onChange={() => {}} />);
    expect(await screen.findByRole("radio", { name: /Cash on delivery/ })).toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: /UPI/ })).toBeNull();
  });
  it("says so when nothing is available", async () => {
    serve({ cod: false, upi: false, upi_flow: null, default: "COD" });
    renderApp(<PaymentMethodPicker code="7K3QMD" enabled value={null} onChange={() => {}} />);
    expect(await screen.findByText("No payment method available right now.")).toBeInTheDocument();
  });
  it("never asks for a UPI ID", async () => {
    serve({ cod: true, upi: true, upi_flow: "bridge_qr", default: "UPI" });
    renderApp(<PaymentMethodPicker code="7K3QMD" enabled value="UPI" onChange={() => {}} />);
    await screen.findByRole("radio", { name: /UPI/ });
    expect(screen.queryByRole("textbox")).toBeNull();
  });
});
