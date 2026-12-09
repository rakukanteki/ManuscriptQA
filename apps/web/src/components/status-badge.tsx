import { CheckCircle2, Clock3, CircleAlert, CircleDashed } from "lucide-react";
import { Badge } from "@/components/ui/badge";

export function StatusBadge({ status }: { status: string }) {
  if (status === "succeeded") return <Badge className="border-emerald-200 bg-emerald-50 text-emerald-800"><CheckCircle2 size={13} />Text extracted</Badge>;
  if (status === "failed") return <Badge className="border-red-200 bg-red-50 text-red-800"><CircleAlert size={13} />Processing failed</Badge>;
  if (status === "queued" || status === "running") return <Badge className="border-amber-200 bg-amber-50 text-amber-800"><Clock3 size={13} />{status === "queued" ? "Queued" : "Processing"}</Badge>;
  return <Badge className="border-slate-200 bg-slate-50 text-slate-600"><CircleDashed size={13} />Not started</Badge>;
}
