"use client";
import clsx from "clsx";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronDown, Loader2, X } from "lucide-react";
import { ButtonHTMLAttributes, ReactNode, useEffect, useRef, useState } from "react";
import { DATA_TYPE_LABEL } from "@/lib/format";
import { useMotionOK } from "@/lib/hooks";

/* ---------------------------------------------------------------- Button (press + ripple) */
type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "up" | "down";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
};
const variants = {
  primary: "bg-accent text-accent-fg hover:brightness-110 shadow-[0_8px_20px_-8px_rgb(var(--accent)/0.7)]",
  secondary: "bg-elevated text-fg border border-border hover:border-accent/50",
  ghost: "text-muted hover:text-fg hover:bg-elevated",
  danger: "bg-down/15 text-down border border-down/30 hover:bg-down/25",
  up: "bg-up text-white hover:brightness-110",
  down: "bg-down text-white hover:brightness-110",
};
const sizes = { sm: "h-8 px-3 text-xs", md: "h-10 px-4 text-sm", lg: "h-12 px-6 text-base" };

export function Button({ variant = "primary", size = "md", loading, className, children, onClick, disabled, ...rest }: BtnProps) {
  const [ripples, setRipples] = useState<{ x: number; y: number; id: number }[]>([]);
  const motionOK = useMotionOK();
  return (
    <motion.button
      whileTap={motionOK && !disabled ? { scale: 0.97 } : undefined}
      className={clsx("relative inline-flex select-none items-center justify-center gap-2 overflow-hidden rounded-lg font-medium",
        "transition-[filter,background,border,color] disabled:cursor-not-allowed disabled:opacity-50", variants[variant], sizes[size], className)}
      disabled={disabled || loading}
      onClick={(e) => {
        if (motionOK) {
          const r = e.currentTarget.getBoundingClientRect();
          const id = Date.now();
          setRipples((p) => [...p, { x: e.clientX - r.left, y: e.clientY - r.top, id }]);
          setTimeout(() => setRipples((p) => p.filter((q) => q.id !== id)), 600);
        }
        onClick?.(e);
      }}
      {...(rest as any)}
    >
      {ripples.map((r) => (
        <span key={r.id} className="pointer-events-none absolute h-2 w-2 animate-ping rounded-full bg-white/40"
          style={{ left: r.x - 4, top: r.y - 4, animationDuration: "600ms", animationIterationCount: 1 }} />
      ))}
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </motion.button>
  );
}

/* ---------------------------------------------------------------- Card (hover elevation, expandable) */
export function Card({ title, action, children, className, expandable, defaultOpen = true, subtitle }: {
  title?: ReactNode; subtitle?: ReactNode; action?: ReactNode; children: ReactNode; className?: string;
  expandable?: boolean; defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const motionOK = useMotionOK();
  return (
    <motion.section layout={motionOK ? "position" : false}
      whileHover={motionOK ? { y: -2 } : undefined} transition={{ type: "spring", stiffness: 400, damping: 30 }}
      className={clsx("glass rounded-2xl transition-shadow hover:shadow-lift", className)}>
      {(title || action) && (
        <header className="flex items-center justify-between gap-3 px-4 pt-4 sm:px-5">
          <div className="min-w-0">
            {title && <h2 className="truncate text-sm font-semibold tracking-tight">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
          </div>
          <div className="flex items-center gap-2">
            {action}
            {expandable && (
              <button aria-label={open ? "Collapse" : "Expand"} aria-expanded={open} onClick={() => setOpen(!open)}
                className="rounded-md p-1 text-muted hover:bg-elevated hover:text-fg">
                <ChevronDown className={clsx("h-4 w-4 transition-transform", !open && "-rotate-90")} />
              </button>
            )}
          </div>
        </header>
      )}
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={motionOK ? { height: 0, opacity: 0 } : false} animate={{ height: "auto", opacity: 1 }}
            exit={motionOK ? { height: 0, opacity: 0 } : undefined} className="overflow-hidden">
            <div className="p-4 sm:p-5">{children}</div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.section>
  );
}

/* ---------------------------------------------------------------- Modal */
export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  const motionOK = useMotionOK();
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 p-0 backdrop-blur-sm sm:items-center sm:p-4"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}
            initial={motionOK ? { y: 40, opacity: 0, scale: 0.98 } : false} animate={{ y: 0, opacity: 1, scale: 1 }}
            exit={motionOK ? { y: 40, opacity: 0 } : undefined} transition={{ type: "spring", stiffness: 380, damping: 32 }}
            className={clsx("glass max-h-[90vh] w-full overflow-y-auto rounded-t-2xl bg-surface sm:rounded-2xl", wide ? "sm:max-w-2xl" : "sm:max-w-md")}>
            <div className="flex items-center justify-between border-b border-border px-5 py-3">
              <h3 className="font-semibold">{title}</h3>
              <button aria-label="Close" onClick={onClose} className="rounded-md p-1 text-muted hover:bg-elevated hover:text-fg"><X className="h-4 w-4" /></button>
            </div>
            <div className="p-5">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/* ---------------------------------------------------------------- Dropdown */
export function Dropdown({ trigger, children, align = "right" }: { trigger: ReactNode; children: ReactNode; align?: "left" | "right" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  return (
    <div ref={ref} className="relative">
      <div onClick={() => setOpen(!open)}>{trigger}</div>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -6, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.14 }} onClick={() => setOpen(false)}
            className={clsx("glass absolute z-40 mt-2 min-w-[200px] rounded-xl bg-surface p-1.5", align === "right" ? "right-0" : "left-0")}>
            {children}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
export function MenuItem({ children, onClick, danger }: { children: ReactNode; onClick?: () => void; danger?: boolean }) {
  return (
    <button onClick={onClick} className={clsx("flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-elevated", danger ? "text-down" : "text-fg")}>
      {children}
    </button>
  );
}

/* ---------------------------------------------------------------- Tooltip */
export function Tooltip({ content, children }: { content: ReactNode; children: ReactNode }) {
  const [show, setShow] = useState(false);
  return (
    <span className="relative inline-flex" onMouseEnter={() => setShow(true)} onMouseLeave={() => setShow(false)}
      onFocus={() => setShow(true)} onBlur={() => setShow(false)}>
      {children}
      <AnimatePresence>
        {show && (
          <motion.span role="tooltip" initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.12 }}
            className="pointer-events-none absolute bottom-full left-1/2 z-50 mb-2 w-max max-w-[260px] -translate-x-1/2 rounded-lg border border-border bg-elevated px-2.5 py-1.5 text-xs text-fg shadow-lift">
            {content}
          </motion.span>
        )}
      </AnimatePresence>
    </span>
  );
}

/* ---------------------------------------------------------------- Small primitives */
export function Badge({ children, tone = "neutral", className }: { children: ReactNode; tone?: "neutral" | "up" | "down" | "warn" | "accent"; className?: string }) {
  const t = { neutral: "bg-elevated text-muted border-border", up: "bg-up/10 text-up border-up/30", down: "bg-down/10 text-down border-down/30",
    warn: "bg-warn/10 text-warn border-warn/30", accent: "bg-accent/10 text-accent border-accent/30" }[tone];
  return <span className={clsx("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium", t, className)}>{children}</span>;
}

export function DataBadge({ type, provider, asOf }: { type?: string; provider?: string; asOf?: string }) {
  if (!type) return null;
  const tone = type === "real_time" ? "up" : type === "delayed" ? "warn" : "neutral";
  return (
    <Tooltip content={<>Source: {provider || "—"}<br />As of: {asOf ? new Date(asOf).toLocaleString() : "—"}</>}>
      <Badge tone={tone as any}>
        <span className={clsx("h-1.5 w-1.5 rounded-full", type === "real_time" ? "animate-pulse bg-up" : type === "delayed" ? "bg-warn" : "bg-muted")} />
        {DATA_TYPE_LABEL[type] || type}
      </Badge>
    </Tooltip>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("animate-pulse rounded-lg bg-elevated", className)} />;
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-10 text-center">
      {icon && <div className="text-muted">{icon}</div>}
      <p className="font-medium">{title}</p>
      {children && <div className="max-w-md text-sm text-muted">{children}</div>}
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return <div role="alert" className="rounded-lg border border-down/30 bg-down/10 px-3 py-2 text-sm text-down">{(error as Error).message || String(error)}</div>;
}

export function Tabs<T extends string>({ tabs, value, onChange, className }: { tabs: { id: T; label: ReactNode }[]; value: T; onChange: (v: T) => void; className?: string }) {
  return (
    <div role="tablist" className={clsx("relative flex gap-1 overflow-x-auto rounded-xl bg-elevated p-1", className)}>
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={clsx("relative z-10 whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium transition-colors", value === t.id ? "text-fg" : "text-muted hover:text-fg")}>
          {value === t.id && <motion.span layoutId={`tab-${tabs.map((x) => x.id).join("")}`} className="absolute inset-0 -z-10 rounded-lg bg-surface shadow" transition={{ type: "spring", stiffness: 500, damping: 35 }} />}
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Stat({ label, value, sub, className }: { label: ReactNode; value: ReactNode; sub?: ReactNode; className?: string }) {
  return (
    <div className={clsx("min-w-0", className)}>
      <div className="text-[11px] font-medium uppercase tracking-wide text-muted">{label}</div>
      <div className="num mt-0.5 truncate text-base font-semibold">{value}</div>
      {sub && <div className="num text-xs">{sub}</div>}
    </div>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-muted">{hint}</span>}
    </label>
  );
}
