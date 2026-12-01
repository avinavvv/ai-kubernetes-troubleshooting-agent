"use client";

import { DEFAULT_ACCESS_TOKEN_COOKIE, createBrowserClient } from "@insforge/sdk/ssr";

// Browser InsForge client: reads the access-token cookie and is used for history (database) and realtime.
export const insforge = createBrowserClient();

// Refresh a bit before the token really expires.
const EXPIRY_LEEWAY_SECONDS = 60;

function readAccessTokenCookie(): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${DEFAULT_ACCESS_TOKEN_COOKIE}=([^;]+)`));
  return match ? decodeURIComponent(match[1]) : null;
}

/** True if the JWT's expiry time is still far enough in the future. The backend does the real verification. */
function isFresh(token: string): boolean {
  try {
    const payload = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const { exp } = JSON.parse(atob(payload.padEnd(Math.ceil(payload.length / 4) * 4, "=")));
    return typeof exp === "number" && exp - EXPIRY_LEEWAY_SECONDS > Date.now() / 1000;
  } catch {
    return false;
  }
}

/**
 * A usable access token for calling our FastAPI backend, or null if the user must sign in again.
 *
 * Don't use insforge.auth.getCurrentUser() for this: in the browser it asks InsForge itself to refresh the
 * session, which fails because the refresh cookie belongs to this app. We refresh through our own
 * /api/auth/refresh route instead, which can read that httpOnly cookie.
 */
export async function getAccessToken(): Promise<string | null> {
  const current = readAccessTokenCookie();
  if (current && isFresh(current)) return current;

  const response = await fetch("/api/auth/refresh", { method: "POST", credentials: "include" });
  if (!response.ok) return null;
  const { accessToken } = (await response.json()) as { accessToken?: string };
  if (!accessToken) return null;
  insforge.setAccessToken(accessToken); // keep history and realtime on the new token too
  return accessToken;
}
