import { Copy, Share2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

export function InvitePanel({ code, invitePath }: { code: string; invitePath: string }) {
  const [note, setNote] = useState("");
  const link = `${window.location.origin}${invitePath}`;
  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setNote("Link copied.");
    } catch {
      setNote("Copy failed. Select the link and copy it.");
    }
  }
  async function share() {
    try {
      await navigator.share({ title: "Join my Campus Drop room", url: link });
    } catch {
      /* dismissed */
    }
  }
  return (
    <Card className="space-y-2" role="region" aria-label="Invite friends">
      <h2 className="text-lg text-ink">Invite friends</h2>
      <p className="text-sm text-ink-2">Room code</p>
      <p
        data-testid="invite-code"
        aria-label={`Room code ${code.split("").join(" ")}`}
        className="text-3xl font-bold tracking-[0.25em] text-ink"
      >
        {code}
      </p>
      <p className="break-all text-sm text-ink-2">{link}</p>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => void copy()}>
          <Copy aria-hidden="true" className="size-4" />
          Copy link
        </Button>
        {typeof navigator !== "undefined" && "share" in navigator ? (
          <Button variant="secondary" onClick={() => void share()}>
            <Share2 aria-hidden="true" className="size-4" />
            Share
          </Button>
        ) : null}
      </div>
      <p role="status" className="min-h-5 text-sm text-ink-2">
        {note}
      </p>
    </Card>
  );
}
