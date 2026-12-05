export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const backendInternalUrl = (
  process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

export async function GET(request: Request): Promise<Response> {
  const requestUrl = new URL(request.url);
  const headers = new Headers();
  for (const name of ["accept", "cookie", "last-event-id"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  const upstream = await fetch(
    `${backendInternalUrl}/api/v1/conversations/stream${requestUrl.search}`,
    { headers, cache: "no-store" }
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
