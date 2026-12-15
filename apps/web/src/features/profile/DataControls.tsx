import { Download, LogOut, Trash2 } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { api, isApiError } from "@/lib/api";
import { useLogout } from "../auth/hooks";
import { useDeleteAccount } from "./hooks";

function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function DataControls({ email }: { email: string }) {
  const navigate = useNavigate();
  const logout = useLogout();
  const del = useDeleteAccount();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const doExport = async () => {
    setExporting(true);
    setExportError(null);
    try {
      const { blob, filename } = await api.exportMe();
      download(blob, filename);
    } catch (e) {
      setExportError(
        isApiError(e) && e.slug === "rate-limited"
          ? `You can export up to 5 times an hour. Try again in ${Math.ceil((e.retryAfterSeconds ?? 600) / 60)} min.`
          : "We could not prepare your export. Please try again.",
      );
    } finally {
      setExporting(false);
    }
  };

  const close = () => {
    setOpen(false);
    setTyped("");
    del.reset();
  };

  return (
    <Card className="space-y-3">
      <h2 className="text-lg text-ink">Your data</h2>
      <p className="text-sm text-ink-2">
        Download everything we hold about you, or delete your account and all derived data. Data
        held by Swiggy is available from the Swiggy app.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => void doExport()} disabled={exporting}>
          <Download aria-hidden="true" className="size-4" />
          {exporting ? "Preparing…" : "Export my data"}
        </Button>
        <Button
          variant="ghost"
          disabled={logout.isPending}
          onClick={() =>
            logout.mutate(undefined, { onSuccess: () => void navigate("/", { replace: true }) })
          }
        >
          <LogOut aria-hidden="true" className="size-4" />
          Sign out
        </Button>
        <Button variant="ghost" className="text-danger-text" onClick={() => setOpen(true)}>
          <Trash2 aria-hidden="true" className="size-4" />
          Delete account
        </Button>
      </div>
      {exportError ? (
        <p role="alert" className="text-sm font-medium text-danger-text">
          {exportError}
        </p>
      ) : null}

      <AlertDialog open={open} onOpenChange={(o) => (o ? setOpen(true) : close())}>
        <AlertDialogContent>
          <AlertDialogTitle>Delete your account?</AlertDialogTitle>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              del.mutate(undefined, { onSuccess: () => void navigate("/", { replace: true }) });
            }}
            className="space-y-3"
          >
            <AlertDialogDescription>
              This permanently deletes your profile, consents and Swiggy connection. It cannot be
              undone. Type your email to confirm.
            </AlertDialogDescription>
            <Field
              label="Your email"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              autoComplete="off"
              placeholder={email}
            />
            {del.isError ? (
              <p role="alert" className="text-sm font-medium text-danger-text">
                {isApiError(del.error) && del.error.slug === "rate-limited"
                  ? "Too many attempts. Please try again later."
                  : "We could not delete your account. Please try again."}
              </p>
            ) : null}
            <div className="flex justify-end gap-2">
              <AlertDialogCancel asChild>
                <Button variant="ghost">Cancel</Button>
              </AlertDialogCancel>
              <Button
                type="submit"
                variant="danger"
                disabled={typed.trim().toLowerCase() !== email.toLowerCase() || del.isPending}
              >
                {del.isPending ? "Deleting…" : "Delete my account"}
              </Button>
            </div>
          </form>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}
