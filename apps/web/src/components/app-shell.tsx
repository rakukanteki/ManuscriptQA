"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { BookOpenCheck, CircleHelp, Files, LayoutDashboard, LockKeyhole, PanelLeft, Search } from "lucide-react";

import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const nav = [
  { label: "Overview", href: "/", icon: LayoutDashboard },
  { label: "Manuscripts", href: "/#manuscripts", icon: Files },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30_000, retry: 0 });
  const healthy = health.isSuccess && health.data.services?.postgres === "ok" && health.data.services?.redis === "ok";

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[248px_minmax(0,1fr)]">
      <aside className="hidden min-h-screen flex-col border-r border-slate-200 bg-white lg:flex">
        <Link href="/" className="flex h-[78px] items-center gap-3 border-b border-slate-100 px-6" aria-label="ManuProof home">
          <span className="flex size-10 items-center justify-center rounded-lg bg-[#173a5e] text-white"><BookOpenCheck size={21} strokeWidth={1.8} /></span>
          <span><strong className="block text-[17px] tracking-tight text-slate-900">ManuProof</strong><small className="block text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">Editorial workspace</small></span>
        </Link>
        <div className="px-4 pt-8">
          <p className="px-3 pb-3 text-[10px] font-semibold uppercase tracking-[0.18em] text-slate-400">Workspace</p>
          <nav aria-label="Main navigation" className="space-y-1">
            {nav.map((item) => {
              const active = item.href === "/" ? pathname === "/" : pathname.startsWith("/manuscripts");
              return <Link key={item.label} href={item.href} className={cn("flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-50", active && "bg-[#eaf1f7] text-[#173a5e]")}><item.icon size={18} strokeWidth={1.8} />{item.label}</Link>;
            })}
          </nav>
          <p className="px-3 pb-3 pt-9 text-[10px] font-semibold uppercase tracking-[0.18em] text-slate-400">Coming later</p>
          <div className="flex cursor-not-allowed items-center gap-3 rounded-lg px-3 py-2.5 text-sm text-slate-400" aria-disabled="true"><PanelLeft size={18} />Audit workspace</div>
        </div>
        <div className="mt-auto border-t border-slate-100 p-5">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-700"><LockKeyhole size={14} />Local-only workspace</div>
            <p className="mt-1 text-xs leading-5 text-slate-500">Development access only. Scientific auditing is not available yet.</p>
          </div>
          <div className="mt-5 flex items-center gap-2 text-xs text-slate-500"><CircleHelp size={14} /><span>ManuProof foundation</span></div>
        </div>
      </aside>
      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex h-[70px] items-center justify-between border-b border-slate-200 bg-white/95 px-5 backdrop-blur-sm md:px-8">
          <div className="flex items-center gap-4">
            <Link href="/" className="flex items-center gap-2 text-slate-900 lg:hidden"><span className="flex size-8 items-center justify-center rounded-md bg-[#173a5e] text-white"><BookOpenCheck size={17} /></span><strong>ManuProof</strong></Link>
            <span className="hidden text-xs font-medium uppercase tracking-[0.16em] text-slate-400 lg:block">Research workspace</span>
            <span className="hidden h-4 w-px bg-slate-200 lg:block" />
            <span className="hidden text-sm text-slate-700 lg:block">{pathname.startsWith("/manuscripts/") ? "Manuscript details" : "Overview"}</span>
          </div>
          <div className="flex items-center gap-4">
            <Link href="/#manuscripts" className="flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-[#173a5e] lg:hidden"><Search size={14} />Browse</Link>
            <div className="flex items-center gap-2 text-xs font-medium text-slate-600" aria-live="polite"><span className={cn("size-2 rounded-full", healthy ? "bg-emerald-500" : health.isLoading ? "bg-amber-400" : "bg-red-500")} /><span className="hidden sm:inline">{healthy ? "Services connected" : health.isLoading ? "Checking services" : "Services unavailable"}</span></div>
            <div className="flex size-8 items-center justify-center rounded-full border border-slate-200 bg-slate-100 text-xs font-semibold text-slate-600" aria-label="Local user">L</div>
          </div>
        </header>
        <main className="mx-auto max-w-[1480px] px-5 py-8 md:px-8 md:py-10">{children}</main>
      </div>
    </div>
  );
}
