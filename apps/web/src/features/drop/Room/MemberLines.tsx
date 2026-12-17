import { Money } from "@/components/Money";
import { PoweredBySwiggy } from "@/components/PoweredBySwiggy";
import { VegMarker } from "@/components/VegMarker";
import { Card } from "@/components/ui/card";
import type { RoomState } from "@/lib/api";

/** Everyone's lines with per-member subtotals, exactly as the server returned them. */
export function MemberLines({ room }: { room: RoomState }) {
  return (
    <Card className="space-y-3" role="region" aria-label="Room cart">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg text-ink">Room cart</h2>
        <PoweredBySwiggy compact />
      </div>
      <ul className="space-y-3">
        {room.members.map((m) => {
          const lines = room.lines.filter((l) => l.member_id === m.member_id);
          return (
            <li key={m.member_id} data-testid="member-lines" className="space-y-1">
              <p className="flex items-baseline justify-between gap-2 font-semibold text-ink">
                <span>
                  {m.display_name}
                  {m.is_host ? " (host)" : ""}
                  {m.member_id === room.me.member_id ? " (you)" : ""}
                </span>
                <Money paise={m.items_subtotal_paise} />
              </p>
              {lines.length === 0 ? (
                <p className="text-sm text-ink-2">No items yet</p>
              ) : (
                <ul className="space-y-0.5 text-sm text-ink">
                  {lines.map((l) => (
                    <li key={l.menu_item_id} className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2">
                        <VegMarker isVeg={l.is_veg} />
                        {l.quantity} × {l.name}
                      </span>
                      <Money paise={l.line_total_paise} />
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
      <p className="flex items-baseline justify-between border-t border-line pt-2 font-bold text-ink">
        <span>Items (menu prices)</span>
        <Money paise={room.estimate.items_total_paise} />
      </p>
    </Card>
  );
}
