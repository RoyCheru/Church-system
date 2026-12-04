"use client";

import { Cross } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { Field, FormError, TextInput } from "@/components/church/form";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";

function safeNext(next: string | null): string | null {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : null;
}

function LoginForm() {
  const { login, status, me } = useAuth();
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (status === "authenticated" && me) {
      router.replace(me.user.must_change_password ? "/change-password" : (next ?? me.home));
    }
  }, [status, me, next, router]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login(identifier, password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not log in. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
      <FormError message={error} />
      <Field label="Phone number or email">
        {(p) => (
          <TextInput
            {...p}
            name="identifier"
            autoComplete="username"
            inputMode="email"
            required
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            placeholder="0712 345 678"
          />
        )}
      </Field>
      <Field label="Password">
        {(p) => (
          <TextInput
            {...p}
            name="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        )}
      </Field>
      <Button type="submit" size="xl" disabled={busy || !identifier || !password}>
        {busy ? "Logging in…" : "Log in"}
      </Button>
      <p className="text-muted-foreground text-base">
        Forgot your password? Ask the church administrator to reset it.
      </p>
    </form>
  );
}

export default function LoginPage() {
  return (
    <main id="main" className="flex min-h-dvh items-center justify-center px-4 py-10">
      <div className="border-border bg-surface flex w-full max-w-md flex-col gap-6 rounded-2xl border p-6 shadow-sm">
        <div className="flex flex-col items-center gap-3 text-center">
          <span className="bg-primary text-accent flex size-16 items-center justify-center rounded-full">
            <Cross className="size-7" strokeWidth={2.5} aria-hidden="true" />
          </span>
          <h1 className="font-serif text-3xl font-bold">Banana Hills</h1>
          <p className="text-primary text-sm font-bold tracking-[0.18em] uppercase">Main Altar</p>
        </div>
        <Suspense>
          <LoginForm />
        </Suspense>
      </div>
    </main>
  );
}
