import type { Reply, WorldUser } from "./drop-world";

/**
 * A stateful mock of the M2 contract (docs/api-contract-m2.md). It plays the server, so it is the
 * only place in this journey that does money arithmetic.
 */
const PLAN = "20000000-0000-4000-8000-000000000001";
export const ROOM_CODE = "7K3QMD";
const PRICE_NOTE = "Item prices from Swiggy menus. Delivery fees and taxes are added at checkout.";
const DAYS = [0, 1, 2, 3, 4];

const ok = (body: unknown, status = 200): Reply => ({ status, body });
const fail = (slug: string, status: number): Reply => ({ status, problem: { slug } });

const MENU = [
  { id: "m1", name: "Jain thali", price: 16000 },
  { id: "m2", name: "Jain pulao", price: 15000 },
  { id: "m3", name: "Sprouts bowl", price: 17000 },
  { id: "m4", name: "Jain dosa", price: 14000 },
  { id: "m5", name: "Moong chilla", price: 15500 },
  { id: "m6", name: "Jain khichdi", price: 12500 },
];

export class CopilotWorld {
  budget = 0;
  picks: (typeof MENU)[number][] = [];
  scheduled = new Set<number>();
  turns = 30;
  scheduleKeys: string[] = [];

  total() {
    return this.picks.reduce((sum, p) => sum + p.price, 0);
  }

  /** Every amount the API returns; the page may render nothing else. */
  amounts() {
    return [
      this.budget,
      this.total(),
      this.budget - this.total(),
      0,
      ...this.picks.map((p) => p.price),
    ];
  }

  private item(day: number) {
    const pick = this.picks[day]!;
    const code = this.scheduled.has(day) ? ROOM_CODE : null;
    return {
      id: `10000000-0000-4000-8000-00000000000${day}`,
      day,
      date: `2026-12-${21 + day}`,
      slot: "lunch",
      restaurant: { id: "r1", name: "Fictional Thalis" },
      menu_item_id: pick.id,
      name: pick.name,
      price_paise: pick.price,
      is_veg: true,
      diet_labels: ["veg", "likely_jain"],
      price_fetched_at: new Date().toISOString(),
      scheduled_room_code: code,
      can_schedule: code === null,
    };
  }

  private plan() {
    return {
      id: PLAN,
      week_start: "2026-12-21",
      status: "active",
      mode: "ai",
      budget_paise: this.budget,
      total_paise: this.total(),
      remaining_paise: this.budget - this.total(),
      constraints: {
        diet: ["jain"],
        lunch_days: DAYS,
        dinner_days: [],
        cuisines_like: [],
        cuisines_avoid: [],
      },
      days: DAYS.map((day) => ({
        day,
        date: `2026-12-${21 + day}`,
        slots: [{ slot: "lunch", item: this.item(day) }],
      })),
      explanation: "Five likely Jain-friendly lunches within your budget.",
      explanation_source: "llm",
      spend: { planned_paise: this.total(), ordered_paise: 0 },
      notes: { price: PRICE_NOTE, diet: "Diet labels are estimates. Confirm with the restaurant." },
      generated_at: new Date().toISOString(),
      turns_left_today: this.turns,
      powered_by_swiggy: true,
    };
  }

  handle(
    _user: WorldUser,
    method: string,
    path: string,
    _params: URLSearchParams,
    body: Record<string, unknown>,
    headers: Record<string, string>,
  ): Reply | null {
    if (method === "GET" && path === "swiggy/addresses")
      return ok({
        addresses: [
          {
            id: "a1",
            label: "College",
            summary: "Near gate 1",
            near_campus: true,
            is_default: true,
          },
        ],
        campus_hint: "Pick your campus address.",
        has_more: false,
      });
    if (method === "GET" && path === "copilot/plans/current")
      return ok({ plan: this.picks.length ? this.plan() : null });
    if (method === "POST" && path === "copilot/plan") {
      this.budget = body.budget_paise as number;
      this.picks = MENU.slice(0, 5);
      this.turns -= 1;
      if (this.total() > this.budget) return fail("budget-infeasible", 422);
      return ok(this.plan(), 201);
    }
    const swap = /^copilot\/plans\/[^/]+\/items\/[^/]+(\d)\/swap$/.exec(path);
    if (method === "POST" && swap) {
      this.picks = this.picks.map((p, i) => (i === Number(swap[1]) ? MENU[5]! : p));
      this.turns -= 1;
      return ok(this.plan());
    }
    if (method === "POST" && path === `copilot/plans/${PLAN}/schedule-lunch`) {
      this.scheduleKeys.push(headers["idempotency-key"] ?? "");
      if (body.replace_swiggy_cart_ack !== true) return fail("cart-replace-ack-required", 422);
      const day = Number(String(body.item_id).slice(-1));
      this.scheduled.add(day);
      return ok(
        {
          room_code: ROOM_CODE,
          created: true,
          drop: {},
          item: this.item(day),
          message: "Added to your Monday drop room. You'll confirm and pay at cut-off.",
        },
        201,
      );
    }
    return null;
  }
}
