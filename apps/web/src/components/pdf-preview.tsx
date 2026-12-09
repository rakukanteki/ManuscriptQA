"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Maximize2, Minus, Plus } from "lucide-react";
import type { PDFDocumentLoadingTask, PDFDocumentProxy, RenderTask } from "pdfjs-dist";

import { api, type SourceAnchor } from "@/lib/api";
import { Button } from "@/components/ui/button";

export function PdfPreview({ manuscriptId, anchor }: { manuscriptId: string; anchor?: SourceAnchor | null }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [document, setDocument] = useState<PDFDocumentProxy | null>(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [zoom, setZoom] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pageDisplay, setPageDisplay] = useState<{ width: number; height: number; rotation: number } | null>(null);

  useEffect(() => {
    if (anchor?.page_index == null) return;
    const targetPage = anchor.page_index + 1;
    const frame = requestAnimationFrame(() => setPageNumber(targetPage));
    return () => cancelAnimationFrame(frame);
  }, [anchor?.id, anchor?.page_index]);

  useEffect(() => {
    let active = true;
    let loadingTask: PDFDocumentLoadingTask | null = null;
    (async () => {
      const pdfjs = await import("pdfjs-dist");
      pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
      const response = await fetch(api.fileUrl(manuscriptId), { cache: "no-store" });
      if (!response.ok) throw new Error("The original PDF could not be loaded.");
      const bytes = new Uint8Array(await response.arrayBuffer());
      loadingTask = pdfjs.getDocument({ data: bytes });
      const loaded = await loadingTask.promise;
      if (!active) { await loadingTask.destroy(); return; }
      setDocument(loaded);
      setPageNumber(1);
      setLoading(false);
    })().catch(() => { if (active) { setError("PDF preview is unavailable. You can still download the original file."); setLoading(false); } });
    return () => { active = false; if (loadingTask) void loadingTask.destroy(); };
  }, [manuscriptId]);

  useEffect(() => {
    if (!document || !canvasRef.current) return;
    let active = true;
    let task: RenderTask | null = null;
    (async () => {
      const page = await document.getPage(pageNumber);
      if (!active || !canvasRef.current) return;
      const density = Math.min(window.devicePixelRatio || 1, 2);
      const viewport = page.getViewport({ scale: zoom * density });
      const canvas = canvasRef.current;
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Canvas unavailable");
      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      canvas.style.width = `${Math.floor(viewport.width / density)}px`;
      canvas.style.height = `${Math.floor(viewport.height / density)}px`;
      setPageDisplay({ width: Math.floor(viewport.width / density), height: Math.floor(viewport.height / density), rotation: page.rotate });
      task = page.render({ canvasContext: context, canvas, viewport });
      await task.promise;
    })().catch((reason: unknown) => {
      if (active && !(reason instanceof Error && reason.name === "RenderingCancelledException")) setError("This PDF page could not be rendered.");
    });
    return () => { active = false; task?.cancel(); };
  }, [document, pageNumber, zoom]);

  const highlightWidth = anchor?.page_width;
  const highlightHeight = anchor?.page_height;

  return <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-4 py-3">
      <div className="flex items-center gap-1"><Button type="button" variant="ghost" size="icon" onClick={() => setPageNumber((value) => Math.max(1, value - 1))} disabled={!document || pageNumber <= 1} aria-label="Previous page"><ChevronLeft size={17} /></Button><span className="min-w-20 text-center text-xs font-medium text-slate-600">{document ? `Page ${pageNumber} of ${document.numPages}` : "PDF preview"}</span><Button type="button" variant="ghost" size="icon" onClick={() => setPageNumber((value) => Math.min(document?.numPages ?? value, value + 1))} disabled={!document || pageNumber >= document.numPages} aria-label="Next page"><ChevronRight size={17} /></Button></div>
      <div className="flex items-center gap-1"><Button type="button" variant="ghost" size="icon" onClick={() => setZoom((value) => Math.max(0.6, Number((value - 0.2).toFixed(1))))} disabled={!document} aria-label="Zoom out"><Minus size={15} /></Button><span className="w-11 text-center text-xs text-slate-600">{Math.round(zoom * 100)}%</span><Button type="button" variant="ghost" size="icon" onClick={() => setZoom((value) => Math.min(2, Number((value + 0.2).toFixed(1))))} disabled={!document} aria-label="Zoom in"><Plus size={15} /></Button><a href={api.fileUrl(manuscriptId)} target="_blank" rel="noopener noreferrer" className="ml-1 inline-flex size-9 items-center justify-center rounded-md text-slate-600 hover:bg-slate-100" aria-label="Open original PDF in new tab"><Maximize2 size={16} /></a></div>
    </div>
    <div className="subtle-grid flex min-h-[500px] justify-center overflow-auto p-4 md:p-8">
      {loading && <p role="status" className="self-center rounded-lg bg-white px-5 py-3 text-sm text-slate-600 shadow-sm">Loading PDF preview…</p>}
      {error && <p role="alert" className="self-center rounded-lg border border-red-200 bg-white px-5 py-3 text-sm text-red-700">{error}</p>}
      <div className="relative h-fit w-fit bg-white shadow-[0_8px_32px_rgba(22,36,55,0.16)]">
        <canvas ref={canvasRef} className={`${loading || error ? "hidden" : "block"} h-fit max-w-none`} aria-label={`PDF page ${pageNumber}`} role="img" />
        {anchor && pageDisplay && anchor.page_index === pageNumber - 1 && highlightWidth && highlightHeight && anchor.page_rotation === pageDisplay.rotation && anchor.coordinate_system === "top_left_points_rotation_applied" && anchor.boxes.map((box, index) => <div key={`${anchor.id}-${index}`} aria-label="Selected source passage" className="pointer-events-none absolute border-2 border-amber-600 bg-amber-300/35" style={{ left: box.x0 * pageDisplay.width / highlightWidth, top: box.top * pageDisplay.height / highlightHeight, width: (box.x1 - box.x0) * pageDisplay.width / highlightWidth, height: (box.bottom - box.top) * pageDisplay.height / highlightHeight }} />)}
      </div>
    </div>
  </div>;
}
