import { NextRequest, NextResponse } from "next/server";

// Route protection: unauthenticated visitors are sent to /login. The API still verifies
// every token server-side; this only avoids rendering protected pages for signed-out users.
const PUBLIC = ["/", "/login", "/register", "/forgot-password", "/auth/callback"];

export function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;
  if (PUBLIC.includes(pathname) || pathname.startsWith("/_next") || pathname.startsWith("/api") || pathname.includes(".")) {
    return NextResponse.next();
  }
  const hasSession = req.cookies.has("sm_access") || req.cookies.has("sm_refresh");
  if (!hasSession) {
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.searchParams.set("next", pathname);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = { matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"] };
