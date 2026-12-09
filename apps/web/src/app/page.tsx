"use client";

import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUpRight, FileText, Files, FileType2, RefreshCw } from "lucide-react";

import { ManuscriptList } from "@/components/manuscript-list";
import { UploadPanel } from "@/components/upload-panel";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";

const PAGE_SIZE = 20;

export default function DashboardPage() {
  const [page, setPage] = useState(0);
  const list = useQuery({ queryKey: ["manuscripts", page], queryFn: () => api.list(PAGE_SIZE, page * PAGE_SIZE), placeholderData: keepPreviousData });
  const items = list.data?.items ?? [];
  const pdfCount = items.filter((item) => item.input_format === "pdf").length;
  const docxCount = items.filter((item) => item.input_format === "docx").length;

  return <div className="space-y-8">
    <div className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
      <div><div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.18em] text-[#4d7192]"><span className="h-px w-6 bg-[#4d7192]" />Your research workspace</div><h1 className="font-editorial mt-3 text-3xl font-semibold tracking-tight text-slate-950 md:text-[38px]">Manuscripts</h1><p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">Upload, organize, and inspect source documents in a focused editorial environment.</p></div>
      <a href="#upload" className="inline-flex items-center gap-2 self-start text-sm font-semibold text-[#315d81] hover:underline md:self-auto">Add a manuscript <ArrowDown size={16} /></a>
    </div>

    <div className="grid gap-4 sm:grid-cols-3">
      <Card className="p-5"><div className="flex items-center justify-between"><span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Total manuscripts</span><Files size={19} className="text-[#4d7192]" /></div><div className="mt-4 text-3xl font-semibold tracking-tight text-slate-900">{list.isLoading ? "—" : list.data?.total ?? "—"}</div><p className="mt-1 text-xs text-slate-500">In your local workspace</p></Card>
      <Card className="p-5"><div className="flex items-center justify-between"><span className="text-xs font-semibold uppercase tracking-wide text-slate-500">PDF documents</span><FileText size={19} className="text-red-700" /></div><div className="mt-4 text-3xl font-semibold tracking-tight text-slate-900">{list.isLoading ? "—" : pdfCount}</div><p className="mt-1 text-xs text-slate-500">On this page</p></Card>
      <Card className="p-5"><div className="flex items-center justify-between"><span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Word documents</span><FileType2 size={19} className="text-blue-800" /></div><div className="mt-4 text-3xl font-semibold tracking-tight text-slate-900">{list.isLoading ? "—" : docxCount}</div><p className="mt-1 text-xs text-slate-500">On this page</p></Card>
    </div>

    <section id="upload" aria-label="Upload a manuscript"><UploadPanel /></section>

    <section id="manuscripts" className="scroll-mt-24" aria-labelledby="library-title">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3"><div><h2 id="library-title" className="text-lg font-semibold text-slate-900">Your library</h2><p className="mt-0.5 text-sm text-slate-500">Actual manuscripts stored by the local API</p></div><span className="inline-flex items-center gap-1 text-xs font-medium text-slate-500">View and manage originals <ArrowUpRight size={14} /></span></div>
      {list.isLoading ? <Card className="space-y-4 p-5" aria-label="Loading manuscripts"><div className="h-5 w-40 animate-pulse rounded bg-slate-100" /><div className="h-12 animate-pulse rounded bg-slate-100" /><div className="h-12 animate-pulse rounded bg-slate-100" /></Card> : list.isError ? <Card className="p-7"><p role="alert" className="font-semibold text-red-800">Could not load manuscripts</p><p className="mt-2 text-sm text-slate-600">{list.error instanceof ApiError ? list.error.message : "Check that FastAPI is running on the configured local URL."}</p><Button type="button" variant="outline" size="sm" className="mt-4" onClick={() => list.refetch()}><RefreshCw size={14} />Try again</Button></Card> : <ManuscriptList items={items} />}
      {list.data && list.data.total > PAGE_SIZE && <div className="mt-4 flex items-center justify-between text-xs text-slate-500"><span>Showing {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, list.data.total)} of {list.data.total}</span><div className="flex gap-2"><Button type="button" variant="outline" size="sm" onClick={() => setPage((value) => Math.max(0, value - 1))} disabled={page === 0}>Previous</Button><Button type="button" variant="outline" size="sm" onClick={() => setPage((value) => value + 1)} disabled={(page + 1) * PAGE_SIZE >= list.data.total}>Next</Button></div></div>}
    </section>
    <p className="border-t border-slate-200 pt-5 text-xs leading-5 text-slate-500">ManuProof currently supports ingestion and basic text extraction. Audit findings, corrections, and publication readiness assessments are not available.</p>
  </div>;
}
