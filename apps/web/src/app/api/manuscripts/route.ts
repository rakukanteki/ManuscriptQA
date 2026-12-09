import { proxyBackend } from "@/lib/server-backend";

export const runtime = "nodejs";

export async function GET(request: Request) {
  const incoming = new URL(request.url);
  const limit = incoming.searchParams.get("limit") ?? "20";
  const offset = incoming.searchParams.get("offset") ?? "0";
  return proxyBackend(`/manuscripts?limit=${encodeURIComponent(limit)}&offset=${encodeURIComponent(offset)}`);
}

export async function POST(request: Request) {
  try {
    const incoming = await request.formData();
    const file = incoming.get("file");
    if (!(file instanceof File)) {
      return Response.json({ error: { code: "missing_file", message: "Select a PDF or DOCX file." } }, { status: 400 });
    }
    const form = new FormData();
    form.set("file", file, file.name);
    const projectId = incoming.get("project_id");
    if (typeof projectId === "string" && projectId.trim()) form.set("project_id", projectId.trim());
    return proxyBackend("/manuscripts", { method: "POST", body: form });
  } catch {
    return Response.json({ error: { code: "invalid_upload", message: "The upload could not be read." } }, { status: 400 });
  }
}
