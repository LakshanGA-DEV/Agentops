"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
import { Button, Field, Input, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { safeNext } from "@/lib/paths";

function LoginForm() {
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const { busy, run } = useAction();
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const done = await run(() => api.post("/auth/login", { email, password }), setError);
    if (done) window.location.assign(next);
  };
  return (
    <div className="panel p-7">
      <h1 className="text-xl font-semibold">Sign in</h1>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <Field label="Email">{(f) => <Input {...f} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
        <Field label="Password">{(f) => <Input {...f} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}</Field>
        {error && <Notice tone="crimson">{error}</Notice>}
        <Button type="submit" variant="primary" busy={busy} className="w-full">Sign in</Button>
      </form>
      <p className="mt-6 text-sm text-soft">New here? <Link href="/signup" className="rounded-sm text-gold-hi underline underline-offset-4">Create an account</Link></p>
    </div>
  );
}

export default function LoginPage() {
  return <Suspense><LoginForm /></Suspense>;
}
