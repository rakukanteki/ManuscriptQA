"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

export function DeleteManuscript({ id, name, onDeleted, compact = false }: { id: string; name: string; onDeleted?: () => void; compact?: boolean }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => api.remove(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["manuscripts"] });
      onDeleted?.();
    },
    onError: (problem) => setError(problem instanceof ApiError ? problem.message : "Deletion failed. Try again."),
  });
  return <div className="inline-flex flex-col items-end gap-1">
    <ConfirmDialog
      title="Delete manuscript?"
      description={`This permanently removes “${name}” and its local original and extracted text. This action cannot be undone.`}
      trigger={<Button type="button" variant="ghost" size={compact ? "icon" : "sm"} className="text-slate-500 hover:text-red-700" aria-label={`Delete ${name}`}><Trash2 size={16} />{compact ? null : "Delete"}</Button>}
      confirmLabel="Delete manuscript"
      onConfirm={() => mutation.mutate()}
      busy={mutation.isPending}
    />
    {error && <span role="alert" className="max-w-48 text-xs text-red-700">{error}</span>}
  </div>;
}
