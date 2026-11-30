"use client";
import { closestCenter, DndContext, DragEndEvent, KeyboardSensor, PointerSensor, TouchSensor, useSensor, useSensors } from "@dnd-kit/core";
import { arrayMove, SortableContext, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import clsx from "clsx";
import { motion, PanInfo } from "framer-motion";
import { GripVertical, Pencil, Plus, Star, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Button, Card, DataBadge, Empty, ErrorNote, Field, Modal, Skeleton, Tabs } from "@/components/ui";
import { SymbolLink } from "@/components/widgets";
import { SymbolInput } from "@/components/widgets/SymbolInput";
import { del, get, patch, post, put } from "@/lib/api";
import { money, num, pct, tone } from "@/lib/format";
import { useInvalidate, useMutation, useQuery } from "@/lib/hooks";

function Row({ item, onRemove }: { item: any; onRemove: () => void }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: item.id });
  const onSwipe = (_: unknown, i: PanInfo) => { if (i.offset.x < -120) onRemove(); };
  return (
    <div ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }} className={clsx("relative", isDragging && "z-10")}>
      <div className="absolute inset-0 flex items-center justify-end rounded-xl bg-down/20 pr-4 text-down sm:hidden"><Trash2 className="h-4 w-4" /></div>
      <motion.div drag="x" dragConstraints={{ left: 0, right: 0 }} dragElastic={{ left: 0.6, right: 0 }} onDragEnd={onSwipe}
        className="relative flex items-center gap-3 rounded-xl border border-border/60 bg-surface px-3 py-2.5">
        <button {...attributes} {...listeners} aria-label={`Reorder ${item.symbol}`} className="cursor-grab touch-none text-muted"><GripVertical className="h-4 w-4" /></button>
        <div className="min-w-0 flex-1"><SymbolLink s={item.symbol} ex={item.exchange} /><div className="truncate text-xs text-muted">{item.name} · {item.exchange}</div></div>
        <div className="hidden gap-4 text-xs sm:flex">{Object.entries(item.indicators).map(([k, v]) => (
          <div key={k} className="text-right"><div className="text-muted">{k.replace("_14", "").toUpperCase()}</div><div className="num">{num(v as number, 2)}</div></div>))}</div>
        <div className="num w-32 text-right">
          {item.price != null ? <><div className="font-semibold">{money(+item.price, item.currency)}</div>
            <div className={clsx("text-xs", tone(item.change_pct != null ? +item.change_pct : null))}>{pct(item.change_pct != null ? +item.change_pct : null)}</div></> : <span className="text-xs text-muted">No quote yet</span>}
        </div>
        <div className="hidden w-24 sm:block">{item.data_type && <DataBadge type={item.data_type} asOf={item.as_of} />}</div>
        <button aria-label={`Remove ${item.symbol}`} onClick={onRemove} className="hidden rounded p-1 text-muted hover:text-down sm:block"><Trash2 className="h-4 w-4" /></button>
      </motion.div>
    </div>
  );
}

export default function Watchlists() {
  const inv = useInvalidate();
  const { data, isLoading, refetch } = useQuery<any[]>({ queryKey: ["watchlists"], queryFn: () => get("/watchlists"), refetchInterval: 60_000 });
  const [active, setActive] = useState<string>("");
  const [items, setItems] = useState<any[]>([]);
  const [sym, setSym] = useState("");
  const [modal, setModal] = useState<null | "new" | "rename">(null);
  const [name, setName] = useState("");
  const wl = data?.find((w) => w.id === active) ?? data?.[0];
  useEffect(() => { if (wl) { setItems(wl.items); if (!active) setActive(wl.id); } }, [wl, active]);
  // refresh quotes for items so prices are current
  useEffect(() => {
    if (!wl?.items.length) return;
    Promise.allSettled(wl.items.slice(0, 15).map((i: any) => get(`/stocks/${encodeURIComponent(i.symbol)}/quote?exchange=${i.exchange}`))).then(() => setTimeout(refetch, 300));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wl?.id]);
  const add = useMutation({ mutationFn: () => post(`/watchlists/${wl.id}/items`, { symbol: sym }), onSuccess: () => { setSym(""); inv("watchlists"); } });
  const saveList = useMutation({
    mutationFn: () => (modal === "new" ? post("/watchlists", { name }) : patch(`/watchlists/${wl.id}`, { name })),
    onSuccess: (r: any) => { if (modal === "new") setActive(r.id); setModal(null); setName(""); inv("watchlists"); },
  });
  const remove = async (id: string) => { setItems((x) => x.filter((i) => i.id !== id)); await del(`/watchlists/${wl.id}/items/${id}`); inv("watchlists"); };
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }), useSensor(TouchSensor, { activationConstraint: { delay: 150, tolerance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
  const onDragEnd = async (e: DragEndEvent) => {
    if (!e.over || e.active.id === e.over.id) return;
    const next = arrayMove(items, items.findIndex((i) => i.id === e.active.id), items.findIndex((i) => i.id === e.over!.id));
    setItems(next);
    await put(`/watchlists/${wl.id}/items/order`, { ids: next.map((i) => i.id) });
    inv("watchlists");
  };
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="text-2xl font-bold tracking-tight">Watchlists</h1><p className="text-sm text-muted">Drag to reorder. On mobile, swipe left to remove.</p></div>
        <Button size="sm" onClick={() => { setName(""); setModal("new"); }}><Plus className="h-4 w-4" /> New watchlist</Button>
      </div>
      {isLoading ? <Skeleton className="h-60" /> : !data?.length ? <Empty title="No watchlists" icon={<Star className="h-8 w-8" />} /> : (
        <>
          <Tabs value={wl.id} onChange={setActive} tabs={data.map((w) => ({ id: w.id, label: `${w.name} (${w.items.length})` }))} />
          <Card title={wl.name} action={<div className="flex gap-1">
            <Button variant="ghost" size="sm" aria-label="Rename watchlist" onClick={() => { setName(wl.name); setModal("rename"); }}><Pencil className="h-4 w-4" /></Button>
            {data.length > 1 && <Button variant="ghost" size="sm" aria-label="Delete watchlist" onClick={async () => { if (confirm(`Delete “${wl.name}”?`)) { await del(`/watchlists/${wl.id}`); setActive(""); inv("watchlists"); } }}><Trash2 className="h-4 w-4" /></Button>}</div>}>
            <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (sym) add.mutate(); }}>
              <div className="flex-1"><SymbolInput value={sym} onChange={setSym} id="wl-symbols" /></div>
              <Button type="submit" loading={add.isPending} disabled={!sym}><Plus className="h-4 w-4" /> Add</Button>
            </form>
            <ErrorNote error={add.error} />
            {items.length === 0 ? <Empty title="Empty watchlist">Add a symbol above to start tracking it.</Empty> : (
              <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
                <SortableContext items={items.map((i) => i.id)} strategy={verticalListSortingStrategy}>
                  <div className="space-y-2">{items.map((i) => <Row key={i.id} item={i} onRemove={() => remove(i.id)} />)}</div>
                </SortableContext>
              </DndContext>)}
          </Card>
        </>)}
      <Modal open={!!modal} onClose={() => setModal(null)} title={modal === "new" ? "New watchlist" : "Rename watchlist"}>
        <form onSubmit={(e) => { e.preventDefault(); saveList.mutate(); }} className="space-y-3">
          <Field label="Name"><input className="input" autoFocus maxLength={60} required value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <ErrorNote error={saveList.error} />
          <Button type="submit" className="w-full" loading={saveList.isPending}>Save</Button>
        </form>
      </Modal>
    </div>
  );
}
