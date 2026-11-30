"use client";
import clsx from "clsx";
import { BellRing, Pause, Play, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, Empty, Skeleton } from "@/components/ui";
import { AlertModal, SymbolLink } from "@/components/widgets";
import { del, get, patch, post } from "@/lib/api";
import { ago, num } from "@/lib/format";
import { useInvalidate, useQuery } from "@/lib/hooks";

export default function Alerts() {
  const [open, setOpen] = useState(false);
  const inv = useInvalidate();
  const alerts = useQuery<any[]>({ queryKey: ["alerts"], queryFn: () => get("/alerts"), refetchInterval: 60_000 });
  const notes = useQuery<any[]>({ queryKey: ["notifications"], queryFn: () => get("/alerts/notifications") });
  const toggle = async (a: any) => { await patch(`/alerts/${a.id}`, { status: a.status === "active" ? "paused" : "active" }); inv("alerts"); };
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="text-2xl font-bold tracking-tight">Alerts</h1><p className="text-sm text-muted">Checked every minute by the background worker. In-app always; email optional.</p></div>
        <Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> New alert</Button>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Your alerts">
          {alerts.isLoading ? <Skeleton className="h-40" /> : !alerts.data?.length ? <Empty title="No alerts" icon={<BellRing className="h-8 w-8" />}>Create one to be notified about price, RSI, volume, forecasts or news.</Empty> : (
            <ul className="divide-y divide-border/50">{alerts.data.map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-2 py-2.5">
                <div className="min-w-0"><div className="flex items-center gap-2"><SymbolLink s={a.symbol} ex={a.exchange} />
                  <Badge tone={a.status === "active" ? "up" : a.status === "triggered" ? "accent" : "neutral"}>{a.status}</Badge>{a.channels.includes("email") && <Badge>email</Badge>}</div>
                  <div className="text-xs text-muted">{a.alert_type.replaceAll("_", " ")}{a.threshold != null && ` ${num(+a.threshold)}`}{a.params?.indicator && ` · ${a.params.indicator} ${a.params.op}`}
                    {a.trigger_count > 0 && ` · fired ${a.trigger_count}× (last ${ago(a.last_triggered_at)})`}</div></div>
                <div className="flex shrink-0 gap-1">
                  <Button variant="ghost" size="sm" aria-label={a.status === "active" ? "Pause alert" : "Activate alert"} onClick={() => toggle(a)}>{a.status === "active" ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}</Button>
                  <Button variant="ghost" size="sm" aria-label="Delete alert" onClick={async () => { await del(`/alerts/${a.id}`); inv("alerts"); }}><Trash2 className="h-4 w-4" /></Button></div>
              </li>))}</ul>)}
        </Card>
        <Card title="Notification history" action={notes.data?.some((n) => !n.read_at) && <Button variant="ghost" size="sm" onClick={async () => { await post("/alerts/notifications/read-all"); inv("notifications"); }}>Mark all read</Button>}>
          {!notes.data?.length ? <Empty title="Nothing yet" /> : (
            <ul className="space-y-2">{notes.data.map((n) => (
              <li key={n.id} className={clsx("rounded-xl border px-3 py-2", n.read_at ? "border-border/50" : "border-accent/30 bg-accent/5")}>
                <div className="text-sm font-medium">{n.title}</div><div className="text-sm text-muted">{n.body}</div><div className="mt-1 text-[11px] text-muted">{new Date(n.created_at).toLocaleString()}</div></li>))}</ul>)}
        </Card>
      </div>
      <AlertModal open={open} onClose={() => setOpen(false)} />
    </div>
  );
}
