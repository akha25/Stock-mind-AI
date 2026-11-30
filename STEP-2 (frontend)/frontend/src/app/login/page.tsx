"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useState } from "react";
import { AuthCard } from "@/components/layout/AuthCard";
import { Button, ErrorNote, Field } from "@/components/ui";
import { post } from "@/lib/api";

function LoginForm() {
  const router = useRouter();
  const next = useSearchParams().get("next") || "/dashboard";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [resent, setResent] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true); setError(null);
    try { await post("/auth/login", { email, password }); router.replace(next.startsWith("/") ? next : "/dashboard"); }
    catch (err) { setError(err); } finally { setLoading(false); }
  };
  const unconfirmed = String((error as Error)?.message || "").toLowerCase().includes("not confirmed");
  return (
    <AuthCard title="Welcome back" subtitle="Sign in to your StockMind AI account"
      footer={<>New here? <Link className="text-accent" href="/register">Create an account</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email"><input className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Password"><input className="input" type="password" autoComplete="current-password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <ErrorNote error={error} />
        {unconfirmed && (resent ? <p className="text-sm text-up">Verification email sent.</p> :
          <button type="button" className="text-sm text-accent" onClick={async () => { await post("/auth/resend-verification", { email }); setResent(true); }}>Resend verification email</button>)}
        <Button type="submit" className="w-full" loading={loading}>Sign in</Button>
        <Link href="/forgot-password" className="block text-center text-sm text-muted hover:text-fg">Forgot password?</Link>
      </form>
    </AuthCard>
  );
}
export default function LoginPage() { return <Suspense><LoginForm /></Suspense>; }
