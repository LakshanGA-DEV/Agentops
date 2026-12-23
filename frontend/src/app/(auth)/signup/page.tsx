"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { Button, Field, Input, Notice } from "@/components/ui";
import { api, message } from "@/lib/api";
import { title } from "@/lib/format";
import { useAction } from "@/lib/hooks";

interface Preview { email: string; role: string; workspace: string }

function SignupForm() {
  const token = useSearchParams().get("invite");
  const [invite, setInvite] = useState<Preview | null>(null);
  const [name, setName] = useState("");
  const [typed, setTyped] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [signedIn, setSignedIn] = useState(false);
  const { busy, run } = useAction();
  const email = invite?.email ?? typed;

  useEffect(() => {
    if (!token) return;
    api.post<Preview>("/auth/invitations/preview", { token }).then(setInvite, (e) => setError(message(e)));
    api.get("/auth/me").then(() => setSignedIn(true), () => undefined);
  }, [token]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const done = await run(() => api.post("/auth/signup", { name, email, password, ...(token ? { invitation: token } : {}) }), setError);
    // A full load, so that the session is read again for the new account.
    if (done) window.location.assign(token ? "/overview" : "/onboarding");
  };
  const join = async () => {
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- the new membership needs a full load
    if (await run(() => api.post("/auth/invitations/accept", { token }), setError)) window.location.assign("/overview");
  };
  const weak = password.length > 0 && password.length < 10;
  return (
    <div className="panel p-7">
      <h1 className="text-xl font-semibold">{invite ? `Join ${invite.workspace}` : "Create your account"}</h1>
      {invite && <p className="mt-1.5 text-sm text-soft">You were invited as {title(invite.role)}.</p>}
      {signedIn && invite ? (
        <div className="mt-6 space-y-4">{error && <Notice tone="crimson">{error}</Notice>}<Button variant="primary" busy={busy} onClick={join}>Join with your current account</Button></div>
      ) : (
        <form onSubmit={submit} className="mt-6 space-y-4">
          <Field label="Name">{(f) => <Input {...f} autoComplete="name" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
          <Field label="Email">{(f) => <Input {...f} type="email" autoComplete="email" required readOnly={!!invite} value={email} onChange={(e) => setTyped(e.target.value)} />}</Field>
          <Field label="Password" hint="At least 10 characters" error={weak ? `${10 - password.length} more characters needed` : null}>
            {(f) => <Input {...f} type="password" autoComplete="new-password" required minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} />}
          </Field>
          {error && <Notice tone="crimson">{error}</Notice>}
          <Button type="submit" variant="primary" busy={busy} className="w-full">Create account</Button>
        </form>
      )}
      <p className="mt-6 text-sm text-soft">Already have an account? <Link href="/login" className="rounded-sm text-gold-hi underline underline-offset-4">Sign in</Link></p>
    </div>
  );
}

export default function SignupPage() {
  return <Suspense><SignupForm /></Suspense>;
}
