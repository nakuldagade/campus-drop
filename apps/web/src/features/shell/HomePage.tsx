import { Link } from "react-router";
import { Card } from "@/components/ui/card";
import { useMe } from "../auth/hooks";

export function HomePage() {
  const me = useMe();
  const name = me.data?.display_name?.split(" ")[0];
  return (
    <div className="space-y-4 p-4">
      <h1 className="pt-2 text-2xl text-ink">{name ? `Hi, ${name}` : "Welcome"}</h1>
      {me.data && !me.data.profile_complete ? (
        <Card className="space-y-2">
          <h2 className="text-lg text-ink">Finish your profile</h2>
          <p className="text-sm text-ink-2">
            Add your name and section so we know your break time.
          </p>
          <Link
            to="/profile"
            className="inline-flex min-h-11 items-center font-semibold text-brand-text underline"
          >
            Go to Profile
          </Link>
        </Card>
      ) : null}
      <Card className="space-y-1">
        <h2 className="text-lg text-ink">Drops are coming</h2>
        <p className="text-sm text-ink-2">
          Drop, Copilot and Fest arrive in later milestones. For now you can set up your profile and
          connect Swiggy.
        </p>
      </Card>
    </div>
  );
}
