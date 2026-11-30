"use client";
import { get } from "@/lib/api";
import { useQuery } from "@/lib/hooks";

export function SymbolInput({ value, onChange, id = "symbols", equitiesOnly }: { value: string; onChange: (v: string) => void; id?: string; equitiesOnly?: boolean }) {
  const { data = [] } = useQuery<any[]>({ queryKey: ["stocks"], queryFn: () => get("/stocks"), staleTime: 3_600_000 });
  return (
    <>
      <input className="input uppercase" list={id} value={value} onChange={(e) => onChange(e.target.value.toUpperCase())} aria-label="Symbol" placeholder="e.g. RELIANCE or AAPL" />
      <datalist id={id}>
        {data.filter((s) => !equitiesOnly || s.instrument_type === "equity").map((s) => <option key={`${s.exchange}:${s.symbol}`} value={s.symbol}>{s.name} · {s.exchange}</option>)}
      </datalist>
    </>
  );
}
