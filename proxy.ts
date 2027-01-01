import { NextRequest, NextResponse } from "next/server";

const hosts = new Set(["localhost:3000", "127.0.0.1:3000", "[::1]:3000"]);

// Check the original authority before Next changes Host for the upstream API.
// Only this branch can reach the API. There is no unconditional config rewrite.
export function proxy(request: NextRequest) {
  const host = request.headers.get("host")?.toLowerCase();
  const origin = request.headers.get("origin")?.toLowerCase();
  const site = request.headers.get("sec-fetch-site");
  const { pathname, search } = request.nextUrl;
  // Bookmarks and links may open the UI. Never extend this exception to a
  // fetch, frame, mutation, or API endpoint, even if it requests HTML.
  const openingStudio =
    request.method === "GET" &&
    pathname === "/" &&
    request.headers.get("sec-fetch-mode") === "navigate" &&
    request.headers.get("sec-fetch-dest") === "document" &&
    (site === "cross-site" || site === "same-site");
  if (
    !host ||
    !hosts.has(host) ||
    (origin !== undefined && origin !== `http://${host}`) ||
    (site !== null &&
      site !== "same-origin" &&
      site !== "none" &&
      !openingStudio)
  ) {
    return new NextResponse("Local requests only", { status: 403 });
  }

  if (pathname === "/api" || pathname.startsWith("/api/")) {
    const upstream = new URL("http://127.0.0.1:8010");
    upstream.pathname = pathname;
    upstream.search = search;
    return NextResponse.rewrite(upstream);
  }
  return NextResponse.next();
}
