import { NextRequest, NextResponse } from "next/server";

export const maxDuration = 60;

type RouteContext = {
  params: Promise<{ path: string[] }>;
};

function resolveBackendBaseUrl(): string | null {
  const raw = (
    process.env.BACKEND_URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    (process.env.NODE_ENV !== "production" ? "http://localhost:8000" : "")
  )
    .trim()
    .replace(/\/+$/, "");

  if (!raw) {
    return null;
  }

  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }
    return parsed.toString().replace(/\/+$/, "");
  } catch {
    return null;
  }
}

function getServerApiKey(): string {
  return (
    process.env.KIRANAPAY_API_KEY ||
    process.env.NEXT_PUBLIC_API_KEY ||
    ""
  ).trim();
}

async function proxyToBackend(
  request: NextRequest,
  context: RouteContext
): Promise<NextResponse> {
  const backendBase = resolveBackendBaseUrl();
  if (!backendBase) {
    return NextResponse.json(
      {
        detail:
          "Backend URL is not configured. Set BACKEND_URL in your Vercel environment variables.",
      },
      { status: 500 }
    );
  }

  const { path } = await context.params;
  if (
    !Array.isArray(path) ||
    path.length < 2 ||
    path[0] !== "api" ||
    path.some((seg) => !seg || seg === "." || seg === ".." || seg.includes("\\"))
  ) {
    return NextResponse.json({ detail: "Invalid API path." }, { status: 400 });
  }

  const targetUrl = new URL(
    `${backendBase}/${path.map((segment) => encodeURIComponent(segment)).join("/")}`
  );
  request.nextUrl.searchParams.forEach((value, key) => {
    targetUrl.searchParams.append(key, value);
  });

  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) {
    headers.set("content-type", contentType);
  }
  const accept = request.headers.get("accept");
  if (accept) {
    headers.set("accept", accept);
  }
  const forwardedFor = request.headers.get("x-forwarded-for");
  if (forwardedFor) {
    headers.set("x-forwarded-for", forwardedFor);
  }

  const apiKey = getServerApiKey();
  if (apiKey) {
    headers.set("X-API-Key", apiKey);
  }

  let body: ArrayBuffer | undefined;
  if (request.method !== "GET" && request.method !== "HEAD") {
    const buffer = await request.arrayBuffer();
    if (buffer.byteLength > 0) {
      body = buffer;
    }
  }

  let upstream: Response;
  try {
    upstream = await fetch(targetUrl, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      {
        detail:
          "Unable to reach the KiranaPay Guard backend service. Verify BACKEND_URL and backend health.",
      },
      { status: 502 }
    );
  }

  const responseHeaders = new Headers();
  const upstreamContentType = upstream.headers.get("content-type");
  if (upstreamContentType) {
    responseHeaders.set("content-type", upstreamContentType);
  }
  const contentDisposition = upstream.headers.get("content-disposition");
  if (contentDisposition) {
    responseHeaders.set("content-disposition", contentDisposition);
  }
  responseHeaders.set("cache-control", "no-store");

  return new NextResponse(upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
}

export async function GET(
  request: NextRequest,
  context: RouteContext
): Promise<NextResponse> {
  return proxyToBackend(request, context);
}

export async function POST(
  request: NextRequest,
  context: RouteContext
): Promise<NextResponse> {
  return proxyToBackend(request, context);
}

export async function DELETE(
  request: NextRequest,
  context: RouteContext
): Promise<NextResponse> {
  return proxyToBackend(request, context);
}
