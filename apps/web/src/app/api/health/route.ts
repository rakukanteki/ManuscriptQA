import { proxyBackend } from "@/lib/server-backend";

export const runtime = "nodejs";

export async function GET() {
  return proxyBackend("/health/ready");
}
