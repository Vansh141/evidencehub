/**
 * Same-origin proxy to the EvidenceHub API, used when the web app and the API run on
 * different hosts (e.g. two Render services). The browser talks only to this origin,
 * so the session cookie is first-party and no CORS is needed.
 *
 * Enabled by building with NEXT_PUBLIC_API_URL=/api and setting API_PROXY_TARGET at
 * runtime (e.g. https://evidencehub-api.onrender.com). Local development calls the API
 * directly and never hits this route.
 */
import type { NextRequest } from "next/server";

// Request headers worth forwarding. Everything else (host, connection, ...) is dropped.
const FORWARD_REQUEST = [
  "accept",
  "content-type",
  "cookie",
  "x-requested-with",
  "x-request-id",
  "user-agent",
];
// Response headers that must not be copied: the body is re-sent decoded and re-framed.
const DROP_RESPONSE = new Set([
  "connection",
  "content-encoding",
  "content-length",
  "keep-alive",
  "transfer-encoding",
  "set-cookie",
]);

function errorResponse(status: number, code: string, message: string): Response {
  return Response.json({ error: { code, message, details: {}, request_id: null } }, { status });
}

function target(): string | null {
  const value = process.env.API_PROXY_TARGET?.trim().replace(/\/$/, "");
  return value ? value : null;
}

async function proxy(
  request: NextRequest,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const base = target();
  if (!base) {
    return errorResponse(503, "proxy_not_configured", "API_PROXY_TARGET is not set.");
  }
  const { path } = await ctx.params;
  const url = `${base}/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;

  const headers = new Headers();
  for (const name of FORWARD_REQUEST) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const forwardedFor = request.headers.get("x-forwarded-for");
  if (forwardedFor) headers.set("x-forwarded-for", forwardedFor);

  const hasBody = !["GET", "HEAD"].includes(request.method);
  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      redirect: "manual",
      cache: "no-store",
      signal: request.signal,
      // Required by Node's fetch when streaming a request body.
      ...(hasBody ? { duplex: "half" } : {}),
    } as RequestInit);
  } catch {
    return errorResponse(
      502,
      "api_unreachable",
      "The API is starting up or unreachable. Please try again in a minute.",
    );
  }

  const out = new Headers();
  upstream.headers.forEach((value, name) => {
    if (!DROP_RESPONSE.has(name.toLowerCase())) out.set(name, value);
  });
  for (const cookie of upstream.headers.getSetCookie()) out.append("set-cookie", cookie);
  // Keep Next's gzip from buffering Server-Sent Events (chat answers stream token by token).
  if (out.get("content-type")?.startsWith("text/event-stream")) {
    out.set("cache-control", "no-cache, no-transform");
  }
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

export const GET = proxy;
export const HEAD = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const PUT = proxy;
export const DELETE = proxy;
