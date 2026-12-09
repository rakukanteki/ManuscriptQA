"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, FileText, UploadCloud, X } from "lucide-react";

import { api, ApiError, type Manuscript, uploadManuscript } from "@/lib/api";
import { formatBytes } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

export function UploadPanel() {
  const inputRef = useRef<HTMLInputElement>(null);
  const queryClient = useQueryClient();
  const config = useQuery({ queryKey: ["config"], queryFn: api.config });
  const [selected, setSelected] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState(0);
  const [localError, setLocalError] = useState<string | null>(null);
  const [uploaded, setUploaded] = useState<Manuscript | null>(null);
  const maxBytes = config.data?.max_upload_bytes ?? 10 * 1024 * 1024;

  function choose(file?: File) {
    setLocalError(null);
    setUploaded(null);
    if (!file) return;
    const extension = file.name.split(".").pop()?.toLowerCase();
    if (extension !== "pdf" && extension !== "docx") { setSelected(null); setLocalError("Choose a PDF or DOCX file."); return; }
    if (file.size === 0) { setSelected(null); setLocalError("The selected file is empty."); return; }
    if (file.size > maxBytes) { setSelected(null); setLocalError(`File is larger than ${formatBytes(maxBytes)}.`); return; }
    setSelected(file);
  }

  const mutation = useMutation({
    mutationFn: (file: File) => uploadManuscript(file, setProgress),
    onSuccess: async (manuscript) => {
      setUploaded(manuscript); setSelected(null); setProgress(100);
      if (inputRef.current) inputRef.current.value = "";
      await queryClient.invalidateQueries({ queryKey: ["manuscripts"] });
    },
    onError: (problem) => setLocalError(problem instanceof ApiError ? problem.message : "Upload failed. Please try again."),
  });

  return <Card className="overflow-hidden">
    <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4 md:px-6">
      <div><h2 className="text-base font-semibold text-slate-900">Upload a manuscript</h2><p className="mt-0.5 text-xs text-slate-500">Add a source document to your local workspace</p></div>
      <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">PDF · DOCX</span>
    </div>
    <div className="p-5 md:p-6">
      <div
        onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
        onDragLeave={(event) => { event.preventDefault(); setDragging(false); }}
        onDrop={(event) => { event.preventDefault(); setDragging(false); if (!mutation.isPending) choose(event.dataTransfer.files[0]); }}
        className={`rounded-lg border-2 border-dashed p-6 text-center transition-colors md:p-8 ${dragging ? "border-[#2d5c86] bg-[#edf4fa]" : "border-slate-200 bg-[#fbfcfd]"}`}
      >
        <div className="mx-auto flex size-11 items-center justify-center rounded-xl border border-slate-200 bg-white text-[#315d81]"><UploadCloud size={23} strokeWidth={1.7} /></div>
        <p className="mt-3 text-sm font-semibold text-slate-800">Drag and drop your file here</p>
        <p className="mt-1 text-xs text-slate-500">or browse from your computer · up to {formatBytes(maxBytes)}</p>
        <input ref={inputRef} className="sr-only" id="manuscript-file" type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={(event) => choose(event.target.files?.[0])} disabled={mutation.isPending} />
        <Button type="button" variant="outline" size="sm" className="mt-4" onClick={() => inputRef.current?.click()} disabled={mutation.isPending}>Browse files</Button>
      </div>
      {selected && <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 px-4 py-3">
        <div className="flex min-w-0 items-center gap-3"><FileText size={19} className="shrink-0 text-[#315d81]" /><div className="min-w-0"><p className="truncate text-sm font-medium text-slate-800">{selected.name}</p><p className="text-xs text-slate-500">{formatBytes(selected.size)}</p></div></div>
        <div className="flex items-center gap-2"><Button type="button" variant="ghost" size="icon" onClick={() => setSelected(null)} aria-label="Remove selected file" disabled={mutation.isPending}><X size={16} /></Button><Button type="button" size="sm" onClick={() => { setProgress(0); setLocalError(null); mutation.mutate(selected); }} disabled={mutation.isPending}>{mutation.isPending ? "Uploading…" : "Upload manuscript"}</Button></div>
      </div>}
      {mutation.isPending && <div className="mt-4" aria-live="polite"><div className="flex justify-between text-xs font-medium text-slate-600"><span>{progress < 100 ? "Transferring file" : "Validating and extracting text"}</span><span>{progress}%</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress"><div className="h-full rounded-full bg-[#315d81] transition-all" style={{ width: `${progress}%` }} /></div></div>}
      {localError && <p role="alert" className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{localError}</p>}
      {uploaded && <div role="status" className={`mt-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border px-4 py-3 text-sm ${uploaded.processing_status === "failed" ? "border-amber-200 bg-amber-50 text-amber-900" : "border-emerald-200 bg-emerald-50 text-emerald-900"}`}><span>{uploaded.processing_status === "failed" ? "Manuscript stored, but no extractable text was found. OCR is required." : "Manuscript uploaded and basic text extracted."}</span><Link href={`/manuscripts/${uploaded.id}`} className="inline-flex items-center gap-1 font-semibold underline underline-offset-2">View details <ArrowUpRight size={14} /></Link></div>}
      <p className="mt-4 text-xs leading-5 text-slate-500">Original files stay in your local development workspace. Automated scientific auditing is not available yet.</p>
    </div>
  </Card>;
}
