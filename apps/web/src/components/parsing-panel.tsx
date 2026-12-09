"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpenCheck, ListTree } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, ApiError, type SourceAnchor } from "@/lib/api";

export function ParsingPanel({ manuscriptId, format, onSelectAnchor }: { manuscriptId: string; format: "pdf" | "docx"; onSelectAnchor: (anchor: SourceAnchor) => void }) {
  const queryClient = useQueryClient();
  const [navigationError, setNavigationError] = useState(false);
  const parse = useQuery({ queryKey: ["parse", manuscriptId], queryFn: () => api.parseStatus(manuscriptId), refetchInterval: (query) => ["queued", "running"].includes(query.state.data?.status ?? "") ? 2000 : false });
  const available = parse.data?.extraction_available ?? false;
  const sections = useQuery({ queryKey: ["sections", manuscriptId], queryFn: () => api.sections(manuscriptId), enabled: available });
  const citations = useQuery({ queryKey: ["citations", manuscriptId], queryFn: () => api.citations(manuscriptId), enabled: available && format === "pdf" });
  const mutation = useMutation({
    mutationFn: () => parse.data?.status === "failed" ? api.retryParse(manuscriptId) : api.startParse(manuscriptId),
    onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["parse", manuscriptId] }); },
  });
  const status = parse.data?.status ?? "not_started";

  async function navigateToSection(blockId: string, title: string) {
    setNavigationError(false);
    try { onSelectAnchor(await api.anchor(manuscriptId, blockId, 0, title.length)); }
    catch { setNavigationError(true); }
  }

  return <div className="space-y-4">
    <Card className="p-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-slate-800"><ListTree size={17} className="text-[#315d81]" />Document</div>
      <div className="mt-4 rounded-md bg-[#edf3f8] px-3 py-2 text-xs font-medium text-[#173a5e]">Original document</div>
      {sections.isLoading && available && <p className="mt-3 text-xs text-slate-500">Loading sections…</p>}
      {sections.isError && <p role="alert" className="mt-3 text-xs text-red-700">Sections are unavailable.</p>}
      {sections.data?.length ? <nav className="mt-3 space-y-1" aria-label="Detected sections">{sections.data.map((section) => format === "pdf" ? <button key={section.id} type="button" onClick={() => void navigateToSection(section.heading_block_id, section.title)} className="block w-full rounded-md px-2 py-1.5 text-left text-xs text-slate-700 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-blue-700" style={{ paddingLeft: Math.min(section.level, 4) * 8 }}>{section.title}</button> : <p key={section.id} className="px-2 py-1.5 text-xs text-slate-700" style={{ paddingLeft: Math.min(section.level, 4) * 8 }}>{section.title}</p>)}</nav> : <p className="mt-4 text-xs leading-5 text-slate-500">{available ? "No section headings were reliably detected." : "Section navigation appears after structured parsing."}</p>}
      {navigationError && <p role="alert" className="mt-2 text-xs text-amber-800">This section could not be located in the PDF preview.</p>}
      {format === "docx" && sections.data?.length ? <p className="mt-3 text-xs leading-5 text-slate-500">DOCX has structural paths, but no faithful page viewer yet.</p> : null}
    </Card>
    <Card className="p-4">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Structured parsing</p>
      <p className="mt-3 text-xs font-medium capitalize text-slate-800">{status.replaceAll("_", " ")}</p>
      {parse.data && ["queued", "running"].includes(status) && <div className="mt-3" aria-live="polite"><div className="h-1.5 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-label="Parsing progress" aria-valuenow={parse.data.progress_percent} aria-valuemin={0} aria-valuemax={100}><div className="h-full bg-[#315d81]" style={{ width: `${parse.data.progress_percent}%` }} /></div><p className="mt-1 text-xs text-slate-500">{parse.data.stage?.replaceAll("_", " ")} · {parse.data.progress_percent}%</p></div>}
      {status === "not_started" && <Button size="sm" className="mt-3 w-full" onClick={() => mutation.mutate()} disabled={mutation.isPending}>Start parsing</Button>}
      {status === "failed" && parse.data?.error_code !== "ocr_required" && <Button size="sm" variant="outline" className="mt-3 w-full" onClick={() => mutation.mutate()} disabled={mutation.isPending}>Retry parsing</Button>}
      {parse.data?.error_code && <p role="status" className="mt-2 text-xs text-amber-800">{parse.data.error_code === "ocr_required" ? "OCR is required; this release cannot read scanned pages." : `Parse error: ${parse.data.error_code}`}</p>}
      {mutation.isError && <p role="alert" className="mt-2 text-xs text-red-700">{mutation.error instanceof ApiError ? mutation.error.message : "Parsing could not be started."}</p>}
      {parse.isError && <p role="alert" className="mt-2 text-xs text-red-700">Parsing status is unavailable.</p>}
      <p className="mt-3 text-xs leading-5 text-slate-500">{status === "queued" ? "Waiting for the local parsing worker." : "Scientific auditing has not run."}</p>
    </Card>
    {format === "pdf" && citations.data?.length ? <Card className="p-4"><h2 className="text-sm font-semibold text-slate-800">Citation locations</h2><div className="mt-3 space-y-1">{citations.data.slice(0, 20).map((citation) => <button key={citation.id} type="button" onClick={() => onSelectAnchor(citation.anchor)} className="block w-full rounded-md px-2 py-1.5 text-left text-xs text-slate-700 hover:bg-slate-100">{citation.raw} · page {(citation.anchor.page_index ?? 0) + 1}</button>)}</div></Card> : null}
  </div>;
}

export function ExtractionInsights({ manuscriptId }: { manuscriptId: string }) {
  const parse = useQuery({ queryKey: ["parse", manuscriptId], queryFn: () => api.parseStatus(manuscriptId) });
  const available = parse.data?.extraction_available ?? false;
  const summary = useQuery({ queryKey: ["extraction-summary", manuscriptId], queryFn: () => api.extractionSummary(manuscriptId), enabled: available });
  const warnings = useQuery({ queryKey: ["warnings", manuscriptId], queryFn: () => api.warnings(manuscriptId), enabled: available });
  if (!available) return null;
  return <Card className="p-4"><div className="flex items-center gap-2 text-sm font-semibold text-slate-800"><BookOpenCheck size={17} className="text-[#315d81]" />Extraction</div>
    {summary.isLoading && <p className="mt-3 text-xs text-slate-500">Loading statistics…</p>}
    {summary.isError && <p role="alert" className="mt-3 text-xs text-red-700">Statistics are unavailable.</p>}
    {summary.data && <dl className="mt-4 grid grid-cols-2 gap-3 text-xs">{["pages", "blocks", "sections", "citations", "references", "figures", "tables", "equations"].map((name) => <div key={name}><dt className="capitalize text-slate-500">{name}</dt><dd className="mt-1 font-semibold text-slate-800">{String(summary.data.summary[name] ?? 0)}</dd></div>)}</dl>}
    {warnings.data?.length ? <div className="mt-4 border-t border-slate-100 pt-3"><p className="text-xs font-semibold text-amber-800">Extraction warnings</p><ul className="mt-2 space-y-2 text-xs text-slate-600">{warnings.data.map((warning, index) => <li key={`${warning.code}-${index}`}>{warning.message}</li>)}</ul></div> : null}
    {warnings.isError && <p role="alert" className="mt-3 text-xs text-red-700">Warnings are unavailable.</p>}
  </Card>;
}
