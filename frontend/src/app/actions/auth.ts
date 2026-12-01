"use server";

import { createAuthActions, createServerClient } from "@insforge/sdk/ssr";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

// Auth runs on the server so the refresh token can be stored in an httpOnly cookie.
// These actions only return safe data (never tokens) to the browser.

export type AuthResult = { ok: boolean; error?: string; needsVerification?: boolean };

async function auth() {
  return createAuthActions({ cookies: await cookies() });
}

function message(error: { message?: string } | null, fallback: string) {
  return error?.message || fallback;
}

export async function signIn(email: string, password: string): Promise<AuthResult> {
  const { data, error } = await (await auth()).signInWithPassword({ email, password });
  if (error?.statusCode === 403) {
    // Email not verified yet: send a fresh code and show the code form.
    await resendCode(email);
    return { ok: false, needsVerification: true, error: "Please verify your email first. We sent you a code." };
  }
  if (error || !data?.user) return { ok: false, error: message(error, "Sign in failed") };
  return { ok: true };
}

export async function signUp(name: string, email: string, password: string): Promise<AuthResult> {
  const { data, error } = await (await auth()).signUp({ name, email, password });
  if (error) return { ok: false, error: message(error, "Sign up failed") };
  if (data?.requireEmailVerification) return { ok: false, needsVerification: true };
  return { ok: true };
}

export async function verifyEmail(email: string, otp: string): Promise<AuthResult> {
  const { data, error } = await (await auth()).verifyEmail({ email, otp });
  if (error || !data?.user) return { ok: false, needsVerification: true, error: message(error, "Invalid or expired code") };
  return { ok: true }; // verifyEmail also signs the user in
}

/** Send a new 6-digit verification code to the email address. */
export async function resendCode(email: string): Promise<AuthResult> {
  const insforge = createServerClient({ cookies: await cookies() });
  const { error } = await insforge.auth.resendVerificationEmail({ email });
  return error ? { ok: false, error: message(error, "Could not send a new code") } : { ok: true };
}

export async function signOut() {
  await (await auth()).signOut();
  redirect("/login");
}
