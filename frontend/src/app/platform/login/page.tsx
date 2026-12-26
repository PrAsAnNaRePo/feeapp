"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import AuthLayout from "@/app/(auth)/layout";
import { ErrorNote, Field, useAction } from "@/components/ui";
import { api, call, platformToken } from "@/lib/api";

export default function PlatformLoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useAction(async () => {
    const t = await call(api.POST("/api/v1/platform/auth/login", { body: { email, password } }));
    platformToken.set(t.access_token);
    router.replace("/platform");
  });

  return (
    <AuthLayout>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          login.run();
        }}
        className="space-y-5"
      >
        <h1 className="display text-[32px] leading-tight">Platform sign in</h1>
        <Field label="Email">
          <input className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password">
          <input
            className="input"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <ErrorNote error={login.error} />
        <button className="btn btn-primary w-full" disabled={login.busy}>
          {login.busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </AuthLayout>
  );
}
