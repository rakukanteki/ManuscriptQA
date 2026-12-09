import { proxyBackend } from "@/lib/server-backend";

export const runtime = "nodejs";

type RouteContext = { params: Promise<{ path: string[] }> };
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const allowedDetails = new Set(["versions", "processing", "file", "parse", "extraction"]);
const extractionChildren = new Set(["summary", "sections", "citations", "references", "warnings", "anchor"]);

function safePath(parts: string[]): string | null {
  if (!UUID_RE.test(parts[0] ?? "")) return null;
  if (parts.length === 1) return `/manuscripts/${parts[0]}`;
  if (parts.length === 2 && allowedDetails.has(parts[1])) return `/manuscripts/${parts[0]}/${parts[1]}`;
  if (parts.length === 3 && parts[1] === "extraction" && extractionChildren.has(parts[2])) return `/manuscripts/${parts[0]}/extraction/${parts[2]}`;
  if (parts.length === 3 && parts[1] === "parse" && parts[2] === "retry") return `/manuscripts/${parts[0]}/parse/retry`;
  return null;
}

export async function GET(request: Request, context: RouteContext) {
  const parts = (await context.params).path;
  const path = safePath(parts);
  if (!path) return Response.json({ error: { code: "invalid_path", message: "Unknown manuscript route." } }, { status: 404 });
  const download = parts[1] === "file" && new URL(request.url).searchParams.get("download") === "1";
  const search = parts[1] === "extraction" && parts[2] === "anchor" ? new URL(request.url).search : "";
  return proxyBackend(`${path}${download ? "?download=true" : search}`);
}

export async function POST(_request: Request, context: RouteContext) {
  const parts = (await context.params).path;
  const path = safePath(parts);
  if (!path || parts[1] !== "parse" || parts.length > 3) return Response.json({ error: { code: "invalid_path", message: "Unknown manuscript route." } }, { status: 404 });
  return proxyBackend(path, { method: "POST" });
}

export async function DELETE(_request: Request, context: RouteContext) {
  const parts = (await context.params).path;
  const path = safePath(parts);
  if (!path || parts.length !== 1) return Response.json({ error: { code: "invalid_path", message: "Unknown manuscript route." } }, { status: 404 });
  return proxyBackend(path, { method: "DELETE" });
}
