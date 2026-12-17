import type { FestEventOut, PassOut, VendorsOut } from "@/lib/api";

export const makePass = (over: Partial<PassOut> = {}): PassOut => ({
  id: "f0000000-0000-4000-8000-000000000001",
  event_slug: "trinity-2027",
  event_name: "Trinity 2027",
  holder_name: "Asha Rao",
  short_code: "ABCD-2345",
  qr_payload: "CDP1.payload.signature",
  valid_from: "2027-03-16T12:30:00Z",
  valid_until: "2027-03-19T23:59:00Z",
  issued_at: "2026-12-17T06:30:00Z",
  checked_in_at: null,
  revoked: false,
  ...over,
});

export const makeEvent = (over: Partial<FestEventOut> = {}): FestEventOut => ({
  slug: "trinity-2027",
  name: "Trinity 2027",
  campus: { code: "DJSCE", name: "SVKM DJSCE, Mumbai" },
  starts_on: "2027-03-17",
  ends_on: "2027-03-19",
  venue: "DJSCE campus",
  schedule: [
    {
      id: "s1",
      starts_at: "2027-03-17T04:30:00Z",
      ends_at: "2027-03-17T05:30:00Z",
      title: "Opening ceremony (demo)",
      location: "Quadrangle",
    },
  ],
  registration: {
    open: true,
    opens_at: "2026-12-01T00:00:00Z",
    closes_at: "2027-03-19T12:30:00Z",
    capacity: 1000,
    issued: 10,
    remaining: 990,
  },
  my_pass: null,
  verify_keys: [],
  scenes_listing: {
    available: false,
    label: "Needs Swiggy integration",
    detail: "Listing Trinity on Swiggy Scenes needs Swiggy's partner onboarding.",
  },
  ...over,
});

export const vendors: VendorsOut = {
  label: "Fest food court. Not a Swiggy order. Pay the vendor at pickup.",
  vendors: [
    {
      id: "v1",
      name: "Demo Dosa Stall",
      description: "Demo vendor",
      is_open: true,
      items: [{ id: "i1", name: "Masala dosa", price_paise: 9000, is_veg: true, available: true }],
    },
  ],
  slots: [
    {
      id: "sl1",
      starts_at: "2099-03-17T06:30:00Z",
      ends_at: "2099-03-17T07:00:00Z",
      cutoff_at: "2099-03-17T06:15:00Z",
      pickup_point: { id: "p1", name: "Gate 1", gate_number: 1 },
      remaining: 40,
    },
  ],
};
