"use client";
import clsx from "clsx";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Badge, Button, Card, Empty, ErrorNote, Field, Skeleton, Stat, Tabs } from "@/components/ui";
import { SymbolInput } from "@/components/widgets/SymbolInput";
import { get, patch, post } from "@/lib/api";
import { ago, compact } from "@/lib/format";
import { useInvalidate, useMe, useMutation, useQuery } from "@/lib/hooks";

type T = "health" | "users" | "models" | "jobs" | "errors";

export default function Admin() {
  const { data: me, isLoading } = useMe();
  const router = useRouter();
  const [tab, setTab] = useState<T>("health");
  useEffect(() => { if (!isLoading && me?.role !== "admin") router.replace("/dashboard"); }, [me, isLoading, router]);
  if (me?.role !== "admin") return <Skeleton className="h-60" />;
  return (
    <div className="space-y-4">
      <div><h1 className="text-2xl font-bold tracking-tight">Administration</h1><p className="text-sm text-muted">Authorised server-side; every change is audit-logged.</p></div>
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "health", label: "System" }, { id: "users", label: "Users" }, { id: "models", label: "Models" }, { id: "jobs", label: "Jobs" }, { id: "errors", label: "Errors" }]} />
      {tab === "health" && <Health />}{tab === "users" && <Users />}{tab === "models" && <Models />}{tab === "jobs" && <Jobs />}{tab === "errors" && <Errors />}
    </div>
  );
}

function Health() {
  const h = useQuery<any>({ queryKey: ["admin-health"], queryFn: () => get("/admin/health"), refetchInterval: 30_000 });
  const u = useQuery<any>({ queryKey: ["admin-usage"], queryFn: () => get("/admin/usage") });
  if (!h.data) return <Skeleton className="h-40" />;
  const c = h.data.counts;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Services"><div className="flex gap-2"><Badge tone={h.data.database ? "up" : "down"}>Database {h.data.database ? "OK" : "DOWN"}</Badge><Badge tone={h.data.redis ? "up" : "down"}>Redis {h.data.redis ? "OK" : "DOWN"}</Badge></div>
        <div className="mt-4 grid grid-cols-3 gap-3"><Stat label="Users" value={c.users} /><Stat label="Price bars" value={compact(c.bars)} /><Stat label="Predictions" value={c.predictions} />
          <Stat label="Active alerts" value={c.active_alerts} /><Stat label="Paper trades" value={c.trades} /><Stat label="DB size" value={`${(c.db_bytes / 1e6).toFixed(1)} MB`} /></div></Card>
      <Card title="Data providers"><ul className="space-y-2">{h.data.providers.map((p: any) => (
        <li key={p.provider} className="flex items-center justify-between text-sm"><span className="font-medium">{p.provider}</span>
          <span className="flex items-center gap-2 text-xs text-muted">{p.rate_limit_per_min}/min<Badge tone={p.configured ? "up" : "warn"}>{p.configured ? "Key configured" : "No API key"}</Badge></span></li>))}</ul></Card>
      {u.data && <Card title="Usage (7 days)" className="lg:col-span-2"><div className="grid grid-cols-3 gap-3 sm:grid-cols-6">{Object.entries(u.data).map(([k, v]) => <Stat key={k} label={k.replaceAll("_", " ")} value={String(v)} />)}</div></Card>}
    </div>
  );
}

function Users() {
  const [q, setQ] = useState("");
  const inv = useInvalidate();
  const { data } = useQuery<any[]>({ queryKey: ["admin-users", q], queryFn: () => get(`/admin/users${q ? `?q=${encodeURIComponent(q)}` : ""}`) });
  const [err, setErr] = useState<unknown>(null);
  const update = async (id: string, body: any) => { try { setErr(null); await patch(`/admin/users/${id}`, body); inv("admin-users"); } catch (e) { setErr(e); } };
  return (
    <Card title="Users" action={<input className="input h-8 w-48" placeholder="Search email" value={q} onChange={(e) => setQ(e.target.value)} />}>
      <ErrorNote error={err} />
      <div className="overflow-x-auto"><table className="w-full min-w-[720px] text-sm"><thead><tr className="table-head border-b border-border">{["Email", "Name", "Verified", "Role", "Status", "Last seen", ""].map((h) => <th key={h} className="py-2 pr-3">{h}</th>)}</tr></thead>
        <tbody>{data?.map((u) => (
          <tr key={u.id} className="border-b border-border/50"><td className="py-2 pr-3">{u.email}</td><td className="pr-3 text-muted">{u.display_name}</td><td className="pr-3">{u.email_confirmed_at ? "✓" : "—"}</td>
            <td className="pr-3"><Badge tone={u.role === "admin" ? "accent" : "neutral"}>{u.role}</Badge></td><td className="pr-3"><Badge tone={u.status === "active" ? "up" : "down"}>{u.status}</Badge></td>
            <td className="pr-3 text-xs text-muted">{ago(u.last_seen_at)}</td>
            <td className="flex gap-1 py-1.5"><Button size="sm" variant="secondary" onClick={() => update(u.id, { role: u.role === "admin" ? "user" : "admin" })}>{u.role === "admin" ? "Revoke admin" : "Make admin"}</Button>
              <Button size="sm" variant={u.status === "active" ? "danger" : "secondary"} onClick={() => update(u.id, { status: u.status === "active" ? "suspended" : "active" })}>{u.status === "active" ? "Suspend" : "Reactivate"}</Button></td></tr>))}</tbody></table></div>
    </Card>
  );
}

function Models() {
  const [sym, setSym] = useState("AAPL");
  const inv = useInvalidate();
  const { data } = useQuery<any[]>({ queryKey: ["admin-models"], queryFn: () => get("/admin/models"), refetchInterval: 30_000 });
  const train = useMutation({ mutationFn: () => post("/admin/train", { symbol: sym }), onSuccess: () => inv("admin-jobs") });
  const setStatus = async (id: number, status: string) => { await patch(`/admin/models/${id}`, { status }); inv("admin-models"); };
  return (
    <div className="space-y-4">
      <Card title="Train models" subtitle="Runs the full pipeline (walk-forward evaluation + production fit) in the background. Needs ≥1,200 stored daily bars.">
        <div className="flex flex-wrap items-end gap-2"><div className="w-48"><Field label="Symbol"><SymbolInput value={sym} onChange={setSym} id="ad-symbols" equitiesOnly /></Field></div>
          <Button loading={train.isPending} onClick={() => train.mutate()}>Queue training</Button>{train.isSuccess && <span className="text-sm text-up">Queued — see Jobs tab.</span>}</div>
        <ErrorNote error={train.error} />
      </Card>
      <Card title="Model versions">
        {!data?.length ? <Empty title="No models trained" /> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[820px] text-sm"><thead><tr className="table-head border-b border-border">{["Symbol", "Model", "Version", "H", "RMSE", "RW RMSE", "Dir. acc.", "Coverage", "Status", ""].map((h) => <th key={h} className="py-2 pr-3">{h}</th>)}</tr></thead>
            <tbody className="num">{data.map((m) => (
              <tr key={m.id} className="border-b border-border/50"><td className="py-1.5 pr-3">{m.symbol}</td><td className="pr-3">{m.model_name}</td><td className="pr-3 text-xs">{m.version}</td><td className="pr-3">{m.horizon_sessions}</td>
                <td className={clsx("pr-3", m.rmse < m.rw_rmse ? "text-up" : "text-down")}>{m.rmse?.toFixed(5)}</td><td className="pr-3 text-muted">{m.rw_rmse?.toFixed(5)}</td>
                <td className="pr-3">{(m.dir_acc * 100).toFixed(1)}%</td><td className="pr-3">{(m.coverage * 100).toFixed(1)}%</td><td className="pr-3"><Badge tone={m.status === "active" ? "up" : "neutral"}>{m.status}</Badge></td>
                <td><Button size="sm" variant="ghost" onClick={() => setStatus(m.id, m.status === "active" ? "archived" : "active")}>{m.status === "active" ? "Archive" : "Activate"}</Button></td></tr>))}</tbody></table></div>)}
      </Card>
    </div>
  );
}

function Jobs() {
  const inv = useInvalidate();
  const { data } = useQuery<any[]>({ queryKey: ["admin-jobs"], queryFn: () => get("/admin/jobs"), refetchInterval: 10_000 });
  const run = async (name: string) => { await post(`/admin/jobs/${name}`); setTimeout(() => inv("admin-jobs"), 800); };
  return (
    <Card title="Background jobs" action={<div className="flex flex-wrap gap-1">{["refresh_quotes", "refresh_daily_bars", "evaluate_alerts", "evaluate_predictions", "refresh_news"].map((j) => (
      <Button key={j} size="sm" variant="secondary" onClick={() => run(j)}>{j.replaceAll("_", " ")}</Button>))}</div>}>
      {!data?.length ? <Empty title="No job runs yet" /> : (
        <ul className="divide-y divide-border/50">{data.map((j) => (
          <li key={j.id} className="py-2 text-sm"><div className="flex items-center justify-between"><span className="font-medium">{j.job_name}</span>
            <span className="flex items-center gap-2 text-xs text-muted">{ago(j.started_at)}<Badge tone={j.status === "succeeded" ? "up" : j.status === "failed" ? "down" : "warn"}>{j.status}</Badge></span></div>
            {(j.error || Object.keys(j.detail || {}).length > 0) && <pre className="mt-1 max-h-32 overflow-auto rounded-lg bg-elevated p-2 text-[11px] text-muted">{j.error || JSON.stringify(j.detail, null, 1).slice(0, 1500)}</pre>}</li>))}</ul>)}
    </Card>
  );
}

function Errors() {
  const { data } = useQuery<any>({ queryKey: ["admin-errors"], queryFn: () => get("/admin/errors") });
  if (!data) return <Skeleton className="h-40" />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="API errors (latest 50)">{data.api_errors.length ? <ul className="space-y-1 text-xs">{data.api_errors.map((e: string, i: number) => { const x = JSON.parse(e); return <li key={i} className="font-mono">{new Date(x.ts * 1000).toLocaleString()} {x.path} <span className="text-muted">{x.request_id}</span></li>; })}</ul> : <Empty title="No API errors recorded" />}</Card>
      <Card title="Failed jobs">{data.failed_jobs.length ? <ul className="space-y-2 text-xs">{data.failed_jobs.map((j: any, i: number) => <li key={i}><b>{j.job_name}</b> · {ago(j.started_at)}<pre className="mt-1 max-h-24 overflow-auto rounded bg-elevated p-2">{j.error}</pre></li>)}</ul> : <Empty title="No failed jobs" />}</Card>
    </div>
  );
}
