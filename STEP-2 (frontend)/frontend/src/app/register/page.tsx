"use client";
import { MailCheck } from "lucide-react";
import Link from "next/link";
import { FormEvent, useState } from "react";
import { AuthCard } from "@/components/layout/AuthCard";
import { Button, ErrorNote, Field } from "@/components/ui";
import { post } from "@/lib/api";

export default function RegisterPage() {
  const [form, setForm] = useState({ display_name: "", email: "", password: "", confirm: "" });
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(false);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (form.password !== form.confirm) return setError(new Error("Passwords do not match"));
    setLoading(true); setError(null);
    try { await post("/auth/register", { email: form.email, password: form.password, display_name: form.display_name || null }); setDone(true); }
    catch (err) { setError(err); } finally { setLoading(false); }
  };
  if (done) return (
    <AuthCard title="Verify your email" footer={<Link className="text-accent" href="/login">Back to sign in</Link>}>
      <div className="flex flex-col items-center gap-3 text-center"><MailCheck className="h-10 w-10 text-accent" />
        <p className="text-sm text-muted">We sent a verification link to <b className="text-fg">{form.email}</b>. Open it to activate your account.</p></div>
    </AuthCard>
  );
  return (
    <AuthCard title="Create your account" subtitle="Includes a ₹10,00,000 virtual paper-trading portfolio"
      footer={<>Already registered? <Link className="text-accent" href="/login">Sign in</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name"><input className="input" autoComplete="name" maxLength={80} value={form.display_name} onChange={set("display_name")} /></Field>
        <Field label="Email"><input className="input" type="email" autoComplete="email" required value={form.email} onChange={set("email")} /></Field>
        <Field label="Password" hint="At least 8 characters"><input className="input" type="password" autoComplete="new-password" required minLength={8} value={form.password} onChange={set("password")} /></Field>
        <Field label="Confirm password"><input className="input" type="password" autoComplete="new-password" required minLength={8} value={form.confirm} onChange={set("confirm")} /></Field>
        <ErrorNote error={error} />
        <Button type="submit" className="w-full" loading={loading}>Create account</Button>
        <p className="text-center text-[11px] text-muted">By continuing you accept that StockMind AI is an educational tool and provides no investment advice.</p>
      </form>
    </AuthCard>
  );
}
