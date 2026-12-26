"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { ErrorNote, Field, useAction } from "@/components/ui";
import { ApiError, api, call, parentToken, tokens } from "@/lib/api";

// One sign-in page for everyone: owners and teachers use a password, parents an emailed code.
type Step = "email" | "password" | "code";

export default function LoginPage() {
  const router = useRouter();
  const [step, setStep] = useState<Step>("email");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [canUseCode, setCanUseCode] = useState(false);

  const sendCode = useAction(async () => {
    await call(api.POST("/api/v1/parent/auth/code", { body: { email } }));
    setCode("");
    setStep("code");
  });

  const next = useAction(async () => {
    const found = await call(api.POST("/api/v1/auth/lookup", { body: { email } }));
    setCanUseCode(found.code);
    if (found.password) setStep("password");
    else if (found.code) await sendCode.run();
    else throw new ApiError("We couldn't find this email. Ask your tuition center to add it.");
  });

  const login = useAction(async () => {
    tokens.set(await call(api.POST("/api/v1/auth/login", { body: { email, password } })));
    router.replace("/");
  });

  const verify = useAction(async () => {
    const { access_token } = await call(api.POST("/api/v1/parent/auth/verify", { body: { email, code } }));
    parentToken.set(access_token);
    router.replace("/parent");
  });

  const actions = [next, sendCode, login, verify];
  const clearErrors = () => actions.forEach((a) => a.setError(null));
  const restart = () => {
    clearErrors();
    setStep("email");
    setPassword("");
    setCode("");
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        clearErrors();
        ({ email: next, password: login, code: verify })[step].run();
      }}
      className="space-y-5"
    >
      <h1 className="display text-[32px] leading-tight">Sign in</h1>

      {step === "email" ? (
        <Field label="Email">
          <input
            className="input"
            type="email"
            autoComplete="email"
            required
            autoFocus
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </Field>
      ) : (
        <p className="flex items-baseline justify-between gap-3 text-muted">
          <span className="min-w-0 truncate">{email}</span>
          <button type="button" className="shrink-0 text-[13px] font-medium text-accent hover:text-ink" onClick={restart}>
            Change
          </button>
        </p>
      )}

      {step === "password" && (
        <Field label="Password">
          <input
            className="input"
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
      )}

      {step === "code" && (
        <Field label="Sign-in code" hint="We emailed you a 6-digit code. It works for 5 minutes.">
          <input
            className="input num tracking-[0.3em]"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="\d{6}"
            maxLength={6}
            required
            autoFocus
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
          />
        </Field>
      )}

      <ErrorNote error={actions.find((a) => a.error)?.error} />
      <button className="btn btn-primary w-full" disabled={actions.some((a) => a.busy)}>
        {step === "email" ? (next.busy ? "Checking…" : "Continue") : login.busy || verify.busy ? "Signing in…" : "Sign in"}
      </button>

      {(step === "code" || (step === "password" && canUseCode)) && (
        <p className="text-center text-[13px] text-muted">
          <button
            type="button"
            className="font-medium text-accent hover:text-ink"
            disabled={sendCode.busy}
            onClick={() => {
              clearErrors();
              sendCode.run();
            }}
          >
            {sendCode.busy ? "Sending…" : step === "code" ? "Send a new code" : "Email me a code to see my child's attendance"}
          </button>
        </p>
      )}
    </form>
  );
}
