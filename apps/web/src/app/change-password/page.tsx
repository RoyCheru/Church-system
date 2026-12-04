"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Field, FormError, Notice, TextInput } from "@/components/church/form";
import { Splash } from "@/components/church/splash";
import { Button } from "@/components/ui/button";
import { ApiError, api, setAccessToken } from "@/lib/api/client";
import type { Me } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";

export default function ChangePasswordPage() {
  const { status, me, setMe } = useAuth();
  const router = useRouter();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (status === "anonymous") router.replace("/login?next=/change-password");
  }, [status, router]);

  if (status !== "authenticated" || !me) return <Splash />;
  const forced = me.user.must_change_password;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setFields({});
    if (next !== repeat) {
      setFields({ repeat: "The two passwords do not match." });
      return;
    }
    setBusy(true);
    try {
      const res = await api<Me & { access_token: string }>("/api/v1/auth/change-password", {
        method: "POST",
        json: { current_password: current, new_password: next },
        withCredentials: true,
      });
      const { access_token, ...rest } = res;
      setAccessToken(access_token);
      setMe(rest);
      router.replace(rest.home);
    } catch (err) {
      if (err instanceof ApiError) {
        setFields(err.fields);
        setError(err.message);
      } else setError("Could not change the password.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main id="main" className="flex min-h-dvh items-center justify-center px-4 py-10">
      <form
        onSubmit={onSubmit}
        noValidate
        className="border-border bg-surface flex w-full max-w-md flex-col gap-4 rounded-2xl border p-6 shadow-sm"
      >
        <h1 className="font-serif text-3xl font-bold">Choose a new password</h1>
        {forced && (
          <Notice tone="warning">
            You are using a temporary password. Choose your own before continuing.
          </Notice>
        )}
        <FormError message={error} />
        <Field
          label={forced ? "Temporary password" : "Current password"}
          error={fields.current_password}
        >
          {(p) => (
            <TextInput
              {...p}
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          )}
        </Field>
        <Field label="New password" hint="At least 8 characters." error={fields.new_password}>
          {(p) => (
            <TextInput
              {...p}
              type="password"
              autoComplete="new-password"
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          )}
        </Field>
        <Field label="Repeat new password" error={fields.repeat}>
          {(p) => (
            <TextInput
              {...p}
              type="password"
              autoComplete="new-password"
              value={repeat}
              onChange={(e) => setRepeat(e.target.value)}
            />
          )}
        </Field>
        <Button type="submit" size="xl" disabled={busy || !current || next.length < 8}>
          {busy ? "Saving…" : "Save new password"}
        </Button>
        {!forced && (
          <Button type="button" variant="ghost" size="touch" onClick={() => router.back()}>
            Cancel
          </Button>
        )}
      </form>
    </main>
  );
}
