"use client";
import Link from "next/link";
import { FormEvent, useState } from "react";
import { AuthCard } from "@/components/layout/AuthCard";
import { Button, ErrorNote, Field } from "@/components/ui";
import { post } from "@/lib/api";

export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setLoading(true); setError(null);
    try { await post("/auth/password-reset", { email }); setSent(true); } catch (err) { setError(err); } finally { setLoading(false); }
  };
  return (
    <AuthCard title="Reset your password" subtitle="We'll email you a secure reset link" footer={<Link className="text-accent" href="/login">Back to sign in</Link>}>
      {sent ? <p className="text-sm text-muted">If an account exists for <b className="text-fg">{email}</b>, a reset link is on its way.</p> : (
        <form onSubmit={submit} className="space-y-4">
          <Field label="Email"><input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <ErrorNote error={error} />
          <Button type="submit" className="w-full" loading={loading}>Send reset link</Button>
        </form>)}
    </AuthCard>
  );
}
