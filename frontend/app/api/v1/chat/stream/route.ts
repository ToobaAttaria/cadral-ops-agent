export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backendInternalUrl = (
  process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

export async function POST(request: Request): Promise<Response> {
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  const idempotencyKey = request.headers.get("idempotency-key");
  if (contentType) headers.set("content-type", contentType);
  if (idempotencyKey) headers.set("idempotency-key", idempotencyKey);

  const upstream = await fetch(
    `${backendInternalUrl}/api/v1/chat/stream`,
    {
      method: "POST",
      headers,
      body: await request.arrayBuffer(),
      cache: "no-store",
    }
  );
  const responseHeaders = new Headers();
  for (const name of ["content-type", "cache-control", "x-accel-buffering"]) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}
