"use client";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { AuthCard } from "@/components/layout/AuthCard";
import { Button, ErrorNote, Field } from "@/components/ui";
import { post } from "@/lib/api";

// Landing page for Supabase Auth email links (verification + password recovery).
export default function AuthCallback() {
  const router = useRouter();
  const [mode, setMode] = useState<"loading" | "recovery" | "error">("loading");
  const [error, setError] = useState<unknown>(null);
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const p = new URLSearchParams(window.location.hash.slice(1) || window.location.search.slice(1));
    if (p.get("error_description")) { setError(new Error(p.get("error_description")!)); setMode("error"); return; }
    const at = p.get("access_token"), rt = p.get("refresh_token");
    if (!at || !rt) { setError(new Error("This link is invalid or has expired.")); setMode("error"); return; }
    window.history.replaceState(null, "", "/auth/callback");
    post("/auth/session", { access_token: at, refresh_token: rt })
      .then(() => (p.get("type") === "recovery" ? setMode("recovery") : router.replace("/dashboard?welcome=1")))
      .catch((e) => { setError(e); setMode("error"); });
  }, [router]);

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setLoading(true); setError(null);
    try { await post("/auth/password-update", { password }); router.replace("/dashboard"); } catch (err) { setError(err); } finally { setLoading(false); }
  };

  if (mode === "recovery") return (
    <AuthCard title="Choose a new password">
      <form onSubmit={submit} className="space-y-4">
        <Field label="New password" hint="At least 8 characters"><input className="input" type="password" autoComplete="new-password" minLength={8} required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <ErrorNote error={error} />
        <Button type="submit" className="w-full" loading={loading}>Update password</Button>
      </form>
    </AuthCard>
  );
  return (
    <AuthCard title={mode === "error" ? "Link problem" : "Signing you in…"}>
      {mode === "error" ? <><ErrorNote error={error} /><Button className="mt-4 w-full" onClick={() => router.push("/login")}>Go to sign in</Button></>
        : <div className="h-1 overflow-hidden rounded bg-elevated"><div className="h-full w-1/3 animate-pulse bg-accent" /></div>}
    </AuthCard>
  );
}
