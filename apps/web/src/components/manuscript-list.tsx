"use client";

import Link from "next/link";
import { ArrowRight, FileText, Files, FileType2 } from "lucide-react";

import { DeleteManuscript } from "@/components/delete-manuscript";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { Manuscript } from "@/lib/api";
import { formatDate } from "@/lib/utils";

export function ManuscriptList({ items }: { items: Manuscript[] }) {
  if (items.length === 0) return <Card className="flex flex-col items-center justify-center px-6 py-16 text-center"><span className="flex size-12 items-center justify-center rounded-xl bg-slate-100 text-[#315d81]"><Files size={24} /></span><h3 className="mt-4 text-base font-semibold text-slate-800">No manuscripts yet</h3><p className="mt-1 max-w-sm text-sm leading-6 text-slate-500">Upload a PDF or DOCX above to begin building your local manuscript library.</p></Card>;

  return <Card className="overflow-hidden">
    <div className="hidden overflow-x-auto md:block"><table className="w-full text-left text-sm"><thead className="border-b border-slate-100 bg-[#fafbfc] text-[11px] font-semibold uppercase tracking-[0.1em] text-slate-500"><tr><th scope="col" className="px-5 py-3.5">Manuscript</th><th scope="col" className="px-5 py-3.5">Added</th><th scope="col" className="px-5 py-3.5">Processing</th><th scope="col" className="px-5 py-3.5 text-right">Actions</th></tr></thead><tbody className="divide-y divide-slate-100">{items.map((item) => <tr key={item.id} className="hover:bg-[#fbfcfd]"><td className="px-5 py-4"><Link href={`/manuscripts/${item.id}`} className="flex min-w-0 items-center gap-3 text-slate-900 hover:text-[#173a5e]"><span className={`flex size-10 shrink-0 items-center justify-center rounded-lg ${item.input_format === "pdf" ? "bg-red-50 text-red-700" : "bg-blue-50 text-blue-800"}`}>{item.input_format === "pdf" ? <FileText size={19} /> : <FileType2 size={19} />}</span><span className="min-w-0"><span className="block max-w-[340px] truncate font-medium">{item.original_filename}</span><span className="mt-0.5 block text-xs uppercase text-slate-400">{item.input_format} · Version {item.version_number}</span></span></Link></td><td className="whitespace-nowrap px-5 py-4 text-slate-600">{formatDate(item.created_at)}</td><td className="px-5 py-4"><StatusBadge status={item.processing_status} /></td><td className="px-5 py-4"><div className="flex items-center justify-end gap-1"><Button variant="ghost" size="sm" asChild><Link href={`/manuscripts/${item.id}`}>Open <ArrowRight size={15} /></Link></Button><DeleteManuscript id={item.id} name={item.original_filename} compact /></div></td></tr>)}</tbody></table></div>
    <div className="divide-y divide-slate-100 md:hidden">{items.map((item) => <div key={item.id} className="p-4"><div className="flex items-start justify-between gap-2"><Link href={`/manuscripts/${item.id}`} className="min-w-0 font-semibold text-slate-900 hover:text-[#173a5e]"><span className="block truncate">{item.original_filename}</span><span className="mt-1 block text-xs font-normal uppercase text-slate-500">{item.input_format} · {formatDate(item.created_at)}</span></Link><DeleteManuscript id={item.id} name={item.original_filename} compact /></div><div className="mt-3 flex items-center justify-between"><StatusBadge status={item.processing_status} /><Link href={`/manuscripts/${item.id}`} aria-label={`Open ${item.original_filename}`} className="text-[#315d81]"><ArrowRight size={18} /></Link></div></div>)}</div>
  </Card>;
}
