import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router";
import { z } from "@/lib/zod";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Wordmark } from "@/components/Wordmark";
import { api, isApiError } from "@/lib/api";
import type { ApiError } from "@/lib/api";
import { useCountdown } from "@/lib/hooks";
import {
  EMAIL_HINT,
  isAllowedCollegeEmail,
  isValidEmail,
  normaliseEmail,
  safeNext,
} from "./domain";
import { ME_KEY } from "./hooks";

const emailSchema = z.object({
  email: z
    .string()
    .trim()
    .min(1, "Enter your college email")
    .refine(isValidEmail, "Enter a valid email address")
    .refine(isAllowedCollegeEmail, EMAIL_HINT),
});
const otpSchema = z.object({
  code: z
    .string()
    .trim()
    .regex(/^[0-9]{6}$/, "Enter the 6-digit code"),
});
type EmailForm = z.infer<typeof emailSchema>;
type OtpForm = z.infer<typeof otpSchema>;

function wait(seconds: number | undefined): string {
  return seconds ? ` Try again in ${seconds} s.` : "";
}

/** Maps start-OTP problems to copy. */
export function startErrorMessage(e: ApiError): string {
  switch (e.slug) {
    case "email-domain-not-allowed":
      return e.detail ?? EMAIL_HINT;
    case "validation-error":
      return "Enter a valid email address.";
    case "otp-cooldown":
      return `A code was sent a moment ago.${wait(e.retryAfterSeconds)}`;
    case "rate-limited":
      return `Too many attempts.${wait(e.retryAfterSeconds)}`;
    case "email-unavailable":
      return "We could not send the email right now. Please try again shortly.";
    case "network":
      return "You appear to be offline. Check your connection and try again.";
    default:
      return "Something went wrong sending the code. Please try again.";
  }
}

export function verifyErrorMessage(e: ApiError): string {
  switch (e.slug) {
    case "otp-invalid":
      return "That code is wrong or has expired. Check it, or request a new code.";
    case "otp-attempts-exceeded":
      return "Too many wrong attempts. Request a new code to continue.";
    case "account-disabled":
      return "This account is disabled. Contact the Campus Drop team.";
    case "rate-limited":
      return `Too many attempts.${wait(e.retryAfterSeconds)}`;
    case "email-domain-not-allowed":
      return EMAIL_HINT;
    case "validation-error":
      return "Enter the 6-digit code from your email.";
    case "network":
      return "You appear to be offline. Check your connection and try again.";
    default:
      return "Something went wrong. Please try again.";
  }
}

export function SignInPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const [step, setStep] = useState<"email" | "otp">("email");
  const [email, setEmail] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [codeBlocked, setCodeBlocked] = useState(false);
  const [cooldown, restartCooldown] = useCountdown(0);

  const emailForm = useForm<EmailForm>({
    resolver: zodResolver(emailSchema),
    defaultValues: { email: "" },
  });
  const otpForm = useForm<OtpForm>({
    resolver: zodResolver(otpSchema),
    defaultValues: { code: "" },
  });

  const start = useMutation({ mutationFn: (addr: string) => api.emailStart(addr) });
  const verify = useMutation({
    mutationFn: ({ addr, code }: { addr: string; code: string }) => api.emailVerify(addr, code),
  });

  useEffect(() => {
    document.getElementById(step === "email" ? "email" : "code")?.focus();
  }, [step]);

  const sendCode = async (addr: string) => {
    setFormError(null);
    try {
      const out = await start.mutateAsync(addr);
      setEmail(addr);
      setCodeBlocked(false);
      otpForm.reset({ code: "" });
      restartCooldown(out.resend_after_seconds);
      setStep("otp");
    } catch (e) {
      if (!isApiError(e)) throw e;
      if (e.slug === "otp-cooldown") {
        // A code is already on its way: move on, and wait out the cooldown.
        setEmail(addr);
        restartCooldown(e.retryAfterSeconds ?? 60);
        setStep("otp");
        return;
      }
      if (e.slug === "rate-limited" && e.retryAfterSeconds) restartCooldown(e.retryAfterSeconds);
      if (e.slug === "email-domain-not-allowed") {
        emailForm.setError("email", { message: startErrorMessage(e) });
      } else {
        setFormError(startErrorMessage(e));
      }
    }
  };

  const onEmail = emailForm.handleSubmit((v) => sendCode(normaliseEmail(v.email)));

  const onOtp = otpForm.handleSubmit(async ({ code }) => {
    setFormError(null);
    try {
      const out = await verify.mutateAsync({ addr: email, code });
      qc.setQueryData(ME_KEY, out.me);
      const fallback = out.me.profile_complete ? "/app" : "/profile";
      void navigate(safeNext(params.get("next"), fallback), { replace: true });
    } catch (e) {
      if (!isApiError(e)) throw e;
      if (e.slug === "otp-attempts-exceeded") setCodeBlocked(true);
      if (e.slug === "otp-invalid") otpForm.setError("code", { message: verifyErrorMessage(e) });
      else setFormError(verifyErrorMessage(e));
    }
  });

  const swiggyNotSignedIn =
    params.get("swiggy") === "error" && params.get("reason") === "not_signed_in";

  return (
    <div className="space-y-6 p-4">
      <header className="pt-4">
        <Link to="/" className="inline-block min-h-11">
          <Wordmark />
        </Link>
      </header>

      <div className="space-y-1">
        <h1 className="text-2xl text-ink">Sign in</h1>
        <p className="text-sm text-ink-2">
          {step === "email"
            ? "We will email you a 6-digit code. No password needed."
            : `We sent a 6-digit code to ${email}.`}
        </p>
      </div>

      {swiggyNotSignedIn ? (
        <p role="status" className="rounded-input bg-brand-50 p-3 text-sm text-ink">
          Your session ended before Swiggy could connect. Sign in, then connect Swiggy again from
          Profile.
        </p>
      ) : null}

      {step === "email" ? (
        <form onSubmit={onEmail} noValidate className="space-y-4" aria-label="Sign in with email">
          <Field
            label="College email"
            type="email"
            autoComplete="email"
            inputMode="email"
            autoCapitalize="none"
            spellCheck={false}
            placeholder="name@svkmmumbai.onmicrosoft.com"
            hint={EMAIL_HINT}
            error={emailForm.formState.errors.email?.message}
            {...emailForm.register("email")}
            id="email"
          />
          {formError ? (
            <p role="alert" className="text-sm font-medium text-danger-text">
              {formError}
            </p>
          ) : null}
          <Button type="submit" block disabled={start.isPending}>
            {start.isPending ? "Sending code…" : "Send code"}
          </Button>
        </form>
      ) : (
        <form onSubmit={onOtp} noValidate className="space-y-4" aria-label="Enter your code">
          <Field
            label="6-digit code"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            pattern="[0-9]*"
            className="text-center text-xl tracking-[0.5em]"
            error={otpForm.formState.errors.code?.message}
            {...otpForm.register("code")}
            id="code"
          />
          {formError ? (
            <p role="alert" className="text-sm font-medium text-danger-text">
              {formError}
            </p>
          ) : null}
          <Button type="submit" block disabled={verify.isPending || codeBlocked}>
            {verify.isPending ? "Checking…" : "Verify and sign in"}
          </Button>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button
              variant="ghost"
              disabled={cooldown > 0 || start.isPending}
              onClick={() => void sendCode(email)}
            >
              {cooldown > 0 ? `Resend code in ${cooldown} s` : "Resend code"}
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setStep("email");
                setFormError(null);
              }}
            >
              Use a different email
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}
