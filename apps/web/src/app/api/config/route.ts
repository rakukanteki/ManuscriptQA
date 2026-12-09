import { uploadLimit } from "@/lib/server-backend";

export const runtime = "nodejs";

export async function GET() {
  return Response.json({ max_upload_bytes: uploadLimit() }, { headers: { "Cache-Control": "no-store" } });
}
