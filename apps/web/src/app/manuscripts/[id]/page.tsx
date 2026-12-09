"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, BookOpen, Download, FileText, FileType2, ListTree, MessageSquareText, RefreshCw } from "lucide-react";

import { DeleteManuscript } from "@/components/delete-manuscript";
import { PdfPreview } from "@/components/pdf-preview";
import { ExtractionInsights, ParsingPanel } from "@/components/parsing-panel";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, ApiError, type SourceAnchor } from "@/lib/api";
import { formatDate } from "@/lib/utils";

export default function ManuscriptDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [selectedAnchor, setSelectedAnchor] = useState<SourceAnchor | null>(null);
  const detail = useQuery({ queryKey: ["manuscript", id], queryFn: () => api.get(id) });
  const versions = useQuery({ queryKey: ["versions", id], queryFn: () => api.versions(id), enabled: detail.isSuccess });
  const processing = useQuery({ queryKey: ["processing", id], queryFn: () => api.processing(id), enabled: detail.isSuccess, refetchInterval: (query) => ["queued", "running"].includes(query.state.data?.status ?? "") ? 3000 : false });

  if (detail.isLoading) return <div className="space-y-5" aria-label="Loading manuscript"><div className="h-10 w-72 animate-pulse rounded bg-slate-200" /><div className="h-28 animate-pulse rounded-xl bg-slate-200" /><div className="h-[500px] animate-pulse rounded-xl bg-slate-200" /></div>;
  if (detail.isError || !detail.data) return <Card className="mx-auto max-w-xl p-8"><h1 className="font-editorial text-2xl font-semibold">Manuscript unavailable</h1><p role="alert" className="mt-3 text-sm text-slate-600">{detail.error instanceof ApiError ? detail.error.message : "The manuscript could not be loaded."}</p><div className="mt-5 flex gap-2"><Button variant="outline" asChild><Link href="/">Back to library</Link></Button><Button onClick={() => detail.refetch()}><RefreshCw size={15} />Retry</Button></div></Card>;
  const item = detail.data;

  return <div className="space-y-6">
    <Link href="/#manuscripts" className="inline-flex items-center gap-2 text-sm font-medium text-slate-500 hover:text-[#173a5e]"><ArrowLeft size={16} />Back to manuscripts</Link>
    <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end"><div className="min-w-0"><p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#4d7192]">Manuscript · Version {item.version_number}</p><h1 className="font-editorial mt-2 break-words text-2xl font-semibold tracking-tight text-slate-950 md:text-3xl">{item.original_filename}</h1><div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-slate-500"><span>Added {formatDate(item.created_at)}</span><span className="text-slate-300">•</span><span className="uppercase">{item.input_format} original</span><StatusBadge status={processing.data?.status ?? item.processing_status} /></div></div><div className="flex shrink-0 items-center gap-2"><Button variant="outline" asChild><a href={api.fileUrl(id, true)} download><Download size={16} />Download original</a></Button><DeleteManuscript id={id} name={item.original_filename} onDeleted={() => router.push("/")} /></div></div>
    <div className="grid gap-4 lg:grid-cols-[190px_minmax(0,1fr)_240px] xl:grid-cols-[215px_minmax(0,1fr)_270px]">
      <aside className="space-y-4" aria-label="Document navigation"><ParsingPanel manuscriptId={id} format={item.input_format} onSelectAnchor={setSelectedAnchor} /></aside>
      <section className="min-w-0" aria-label="Document viewer">{item.input_format === "pdf" ? <PdfPreview key={id} manuscriptId={id} anchor={selectedAnchor} /> : <Card className="flex min-h-[500px] flex-col items-center justify-center p-8 text-center"><span className="flex size-16 items-center justify-center rounded-2xl bg-blue-50 text-[#315d81]"><FileType2 size={30} /></span><h2 className="font-editorial mt-5 text-xl font-semibold text-slate-900">Word manuscript stored</h2><p className="mt-2 max-w-md text-sm leading-6 text-slate-600">The original DOCX is preserved for download. A faithful, editable Word page rendering is not available in this foundation release.</p><Button asChild className="mt-6"><a href={api.fileUrl(id, true)} download><Download size={16} />Download original DOCX</a></Button></Card>}<div className="mt-3 flex items-center gap-2 text-xs text-slate-500"><BookOpen size={14} /><span>PDF section and citation highlights locate extracted source text. Corrections are unavailable.</span></div></section>
      <aside aria-label="Detected issues and metadata" className="space-y-4"><ExtractionInsights manuscriptId={id} /><Card className="p-4"><div className="flex items-center gap-2 text-sm font-semibold text-slate-800"><MessageSquareText size={17} className="text-[#315d81]" />Detected issues</div><div className="mt-5 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4 text-center"><FileText size={21} className="mx-auto text-slate-400" /><p className="mt-2 text-sm font-medium text-slate-700">Audit unavailable</p><p className="mt-1 text-xs leading-5 text-slate-500">No findings have been generated. Evidence-backed checks are a future phase.</p></div></Card><Card className="p-4"><h2 className="text-sm font-semibold text-slate-800">File details</h2><dl className="mt-4 space-y-3 text-xs"><div><dt className="text-slate-500">Document ID</dt><dd className="mt-1 break-all font-mono text-[11px] text-slate-700">{item.id}</dd></div><div><dt className="text-slate-500">SHA-256</dt><dd className="mt-1 break-all font-mono text-[11px] text-slate-700">{item.sha256}</dd></div><div><dt className="text-slate-500">Versions</dt><dd className="mt-1 text-slate-700">{versions.isLoading ? "Loading…" : versions.isError ? "Unavailable" : `${versions.data?.length ?? 0} stored`}</dd></div></dl></Card></aside>
    </div>
  </div>;
}

