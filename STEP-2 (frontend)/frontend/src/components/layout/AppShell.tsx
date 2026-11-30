"use client";
import clsx from "clsx";
import { AnimatePresence, motion, PanInfo } from "framer-motion";
import {
  Bell, Bot, BrainCircuit, BriefcaseBusiness, CandlestickChart, FlaskConical, LayoutDashboard, LogOut, Menu, Moon,
  Search, Settings, Shield, SlidersHorizontal, Star, Sun, Wallet, X, BellRing,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useRef, useState } from "react";
import { get, post } from "@/lib/api";
import { ago } from "@/lib/format";
import { useMe, useMotionOK, useQuery, useQueryClient } from "@/lib/hooks";
import { useUI } from "@/lib/store";
import { Badge, Dropdown, MenuItem } from "@/components/ui";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/stocks/AAPL", match: "/stocks", label: "Markets", icon: CandlestickChart },
  { href: "/predictions", label: "Predictions", icon: BrainCircuit },
  { href: "/screener", label: "Screener", icon: SlidersHorizontal },
  { href: "/watchlists", label: "Watchlists", icon: Star },
  { href: "/paper-trading", label: "Paper Trading", icon: Wallet },
  { href: "/portfolio", label: "Portfolio", icon: BriefcaseBusiness },
  { href: "/backtesting", label: "Backtesting", icon: FlaskConical },
  { href: "/alerts", label: "Alerts", icon: BellRing },
  { href: "/assistant", label: "AI Assistant", icon: Bot },
];
const MOBILE = [NAV[0], NAV[1], NAV[5], NAV[4]];

function Logo() {
  return (
    <Link href="/dashboard" className="flex items-center gap-2.5 px-2">
      <div className="grid h-8 w-8 place-items-center rounded-lg bg-gradient-to-br from-accent to-blue-800 shadow-[0_6px_18px_-6px_rgb(var(--accent))]">
        <BrainCircuit className="h-4.5 w-4.5 text-white" size={18} />
      </div>
      <div className="leading-tight">
        <div className="text-sm font-bold tracking-tight">StockMind AI</div>
        <div className="text-[10px] text-muted">Predict. Analyze. Understand.</div>
      </div>
    </Link>
  );
}

function NavLinks({ onNavigate, admin }: { onNavigate?: () => void; admin?: boolean }) {
  const path = usePathname();
  const items = admin ? [...NAV, { href: "/admin", label: "Admin", icon: Shield }] : NAV;
  return (
    <nav className="space-y-0.5" aria-label="Main">
      {items.map((n) => {
        const active = path.startsWith((n as any).match || n.href);
        return (
          <Link key={n.href} href={n.href} onClick={onNavigate}
            className={clsx("relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors", active ? "text-fg" : "text-muted hover:bg-elevated hover:text-fg")}>
            {active && <motion.span layoutId="nav-active" className="absolute inset-0 -z-10 rounded-lg bg-accent/12 ring-1 ring-accent/25" transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
            <n.icon className={clsx("h-4 w-4", active && "text-accent")} /> {n.label}
          </Link>
        );
      })}
    </nav>
  );
}

function SearchBox() {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const router = useRouter();
  const ref = useRef<HTMLInputElement>(null);
  const { data = [] } = useQuery<any[]>({ queryKey: ["search", q], queryFn: () => get(`/stocks/search?q=${encodeURIComponent(q)}`), enabled: q.length > 0 });
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key === "k") { e.preventDefault(); ref.current?.focus(); } };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
  const go = (s: any) => { setQ(""); setOpen(false); router.push(`/stocks/${encodeURIComponent(s.symbol)}?exchange=${s.exchange}`); };
  return (
    <div className="relative w-full max-w-md">
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
      <input ref={ref} value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} onKeyDown={(e) => e.key === "Enter" && data[0] && go(data[0])}
        placeholder="Search stocks & indices…" aria-label="Search stocks" className="input h-9 pl-9 pr-12" />
      <kbd className="absolute right-2.5 top-1/2 hidden -translate-y-1/2 rounded border border-border px-1.5 text-[10px] text-muted sm:block">⌘K</kbd>
      <AnimatePresence>
        {open && q && (
          <motion.ul initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            className="glass absolute z-50 mt-2 max-h-80 w-full overflow-auto rounded-xl bg-surface p-1" role="listbox">
            {data.length === 0 && <li className="px-3 py-2 text-sm text-muted">No matches</li>}
            {data.map((s) => (
              <li key={`${s.exchange}:${s.symbol}`}>
                <button onMouseDown={() => go(s)} className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left hover:bg-elevated">
                  <span><span className="font-semibold">{s.symbol}</span> <span className="text-sm text-muted">{s.name}</span></span>
                  <Badge>{s.exchange}</Badge>
                </button>
              </li>
            ))}
          </motion.ul>
        )}
      </AnimatePresence>
    </div>
  );
}

function Notifications() {
  const qc = useQueryClient();
  const { data = [] } = useQuery<any[]>({ queryKey: ["notifications"], queryFn: () => get("/alerts/notifications"), refetchInterval: 60_000 });
  const unread = data.filter((n) => !n.read_at).length;
  return (
    <Dropdown trigger={
      <button aria-label={`Notifications (${unread} unread)`} className="relative rounded-lg p-2 text-muted hover:bg-elevated hover:text-fg">
        <Bell className="h-5 w-5" />
        {unread > 0 && <span className="absolute right-1 top-1 grid h-4 min-w-4 place-items-center rounded-full bg-down px-1 text-[10px] font-bold text-white">{unread}</span>}
      </button>}>
      <div className="flex items-center justify-between px-3 py-2">
        <span className="text-sm font-semibold">Notifications</span>
        {unread > 0 && <button className="text-xs text-accent" onClick={async () => { await post("/alerts/notifications/read-all"); qc.invalidateQueries({ queryKey: ["notifications"] }); }}>Mark all read</button>}
      </div>
      <div className="max-h-80 w-80 overflow-auto">
        {data.length === 0 && <p className="px-3 py-4 text-sm text-muted">No notifications yet. Create an alert to get notified.</p>}
        {data.slice(0, 20).map((n) => (
          <Link key={n.id} href="/alerts" className={clsx("block rounded-lg px-3 py-2 hover:bg-elevated", !n.read_at && "bg-accent/5")}>
            <div className="text-sm font-medium">{n.title}</div>
            <div className="text-xs text-muted">{n.body}</div>
            <div className="mt-0.5 text-[10px] text-muted">{ago(n.created_at)}</div>
          </Link>
        ))}
      </div>
    </Dropdown>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { theme, setTheme, mobileNavOpen, setMobileNavOpen } = useUI();
  const { data: me } = useMe();
  const path = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const motionOK = useMotionOK();

  useEffect(() => setMobileNavOpen(false), [path, setMobileNavOpen]);

  const logout = async () => { await post("/auth/logout"); qc.clear(); router.push("/login"); };
  const onDrawerDrag = (_: unknown, info: PanInfo) => { if (info.offset.x < -60 || info.velocity.x < -400) setMobileNavOpen(false); };

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-border/60 bg-surface/40 px-3 py-4 backdrop-blur lg:flex">
        <Logo />
        <div className="mt-6 flex-1 overflow-y-auto"><NavLinks admin={me?.role === "admin"} /></div>
        <p className="px-3 text-[10px] leading-snug text-muted">Educational tool. Not investment advice. Paper trading uses virtual money only.</p>
      </aside>

      {/* Swipeable mobile drawer */}
      <AnimatePresence>
        {mobileNavOpen && (
          <>
            <motion.div className="fixed inset-0 z-40 bg-black/50 lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setMobileNavOpen(false)} />
            <motion.aside drag="x" dragConstraints={{ left: -280, right: 0 }} dragElastic={0.1} onDragEnd={onDrawerDrag}
              initial={{ x: -300 }} animate={{ x: 0 }} exit={{ x: -300 }} transition={{ type: "spring", stiffness: 380, damping: 36 }}
              className="fixed inset-y-0 left-0 z-50 flex w-72 flex-col bg-surface px-3 py-4 shadow-lift lg:hidden" aria-label="Mobile navigation">
              <div className="flex items-center justify-between"><Logo /><button aria-label="Close menu" onClick={() => setMobileNavOpen(false)} className="p-2 text-muted"><X className="h-5 w-5" /></button></div>
              <div className="mt-6 flex-1 overflow-y-auto"><NavLinks admin={me?.role === "admin"} onNavigate={() => setMobileNavOpen(false)} /></div>
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-border/60 bg-bg/70 px-3 backdrop-blur-md sm:gap-3 sm:px-6">
          <button aria-label="Open menu" onClick={() => setMobileNavOpen(true)} className="rounded-lg p-2 text-muted hover:bg-elevated lg:hidden"><Menu className="h-5 w-5" /></button>
          <SearchBox />
          <div className="ml-auto flex items-center gap-1">
            <button aria-label="Toggle theme" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} className="rounded-lg p-2 text-muted hover:bg-elevated hover:text-fg">
              {theme === "dark" ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
            </button>
            <Notifications />
            <Dropdown trigger={
              <button aria-label="Account menu" className="ml-1 grid h-8 w-8 place-items-center rounded-full bg-accent/15 text-sm font-semibold text-accent ring-1 ring-accent/30">
                {(me?.profile?.display_name || me?.email || "?")[0]?.toUpperCase()}
              </button>}>
              <div className="px-3 py-2 text-xs text-muted">{me?.email}</div>
              <MenuItem onClick={() => router.push("/settings")}><Settings className="h-4 w-4" /> Settings</MenuItem>
              {me?.role === "admin" && <MenuItem onClick={() => router.push("/admin")}><Shield className="h-4 w-4" /> Admin</MenuItem>}
              <MenuItem danger onClick={logout}><LogOut className="h-4 w-4" /> Sign out</MenuItem>
            </Dropdown>
          </div>
        </header>

        <AnimatePresence mode="wait">
          <motion.main key={path} className="mx-auto w-full max-w-[1400px] flex-1 px-3 pb-24 pt-4 sm:px-6 lg:pb-10"
            initial={motionOK ? { opacity: 0, y: 8 } : false} animate={{ opacity: 1, y: 0 }} exit={motionOK ? { opacity: 0, y: -6 } : undefined}
            transition={{ duration: 0.18, ease: "easeOut" }}>
            {children}
          </motion.main>
        </AnimatePresence>

        <nav className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-4 border-t border-border bg-surface/90 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden" aria-label="Quick">
          {MOBILE.map((n) => {
            const active = path.startsWith((n as any).match || n.href);
            return (
              <Link key={n.href} href={n.href} className={clsx("flex flex-col items-center gap-0.5 py-2 text-[11px]", active ? "text-accent" : "text-muted")}>
                <n.icon className="h-5 w-5" />{n.label.split(" ")[0]}
              </Link>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
