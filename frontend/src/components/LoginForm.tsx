"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition, type FormEvent } from "react";

import { resendCode, signIn, signUp, verifyEmail, type AuthResult } from "@/app/actions/auth";
import Logo from "@/components/Logo";

type Mode = "signin" | "signup" | "verify";

const inputClass = "input";

export default function LoginForm() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("signin");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  const handle = (result: AuthResult) => {
    if (result.ok) {
      router.replace("/");
      router.refresh();
      return;
    }
    if (result.needsVerification) {
      setMode("verify");
      setInfo(`We sent a 6-digit code to ${email}.`);
    }
    setError(result.error ?? null);
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    startTransition(async () => {
      if (mode === "signin") handle(await signIn(email, password));
      else if (mode === "signup") handle(await signUp(name, email, password));
      else handle(await verifyEmail(email, code.trim()));
    });
  };

  const title = { signin: "Sign in", signup: "Create an account", verify: "Verify your email" }[mode];
  const button = { signin: "Sign in", signup: "Sign up", verify: "Verify and continue" }[mode];

  return (
    <section className="card w-full max-w-sm !p-8">
      <div className="flex justify-center">
        <Logo className="h-14 w-14" />
      </div>
      <h1 className="title-gradient mt-4 text-center text-2xl font-extrabold tracking-tight">
        AI Kubernetes Agent
      </h1>
      <p className="mt-1.5 text-center text-sm text-slate-400">{title}</p>

      <form onSubmit={onSubmit} className="mt-6 space-y-3">
        {mode === "signup" && (
          <input className={inputClass} placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} />
        )}
        {mode !== "verify" && (
          <>
            <input className={inputClass} type="email" placeholder="Email" required autoComplete="email"
                   value={email} onChange={(e) => setEmail(e.target.value)} />
            <input className={inputClass} type="password" placeholder="Password" required minLength={6}
                   autoComplete={mode === "signup" ? "new-password" : "current-password"}
                   value={password} onChange={(e) => setPassword(e.target.value)} />
          </>
        )}
        {mode === "verify" && (
          <input className={`${inputClass} text-center tracking-[0.5em]`} placeholder="123456" inputMode="numeric"
                 maxLength={6} required value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
        )}

        {info && <p className="text-sm text-sky-300">{info}</p>}
        {error && <p className="rounded-lg border border-red-400/30 bg-red-500/10 px-3 py-2 text-sm text-red-200" role="alert">{error}</p>}

        <button type="submit" disabled={pending}
                className="btn-primary w-full">
          {pending ? "Please wait..." : button}
        </button>
      </form>

      <div className="mt-5 border-t border-white/10 pt-4 text-center text-sm text-slate-400">
        {mode === "signin" && (
          <button className="text-cyan-400 transition hover:text-cyan-300 hover:underline" onClick={() => { setMode("signup"); setError(null); }}>
            No account? Sign up
          </button>
        )}
        {mode === "signup" && (
          <button className="text-cyan-400 transition hover:text-cyan-300 hover:underline" onClick={() => { setMode("signin"); setError(null); }}>
            Already have an account? Sign in
          </button>
        )}
        {mode === "verify" && (
          <button className="text-cyan-400 transition hover:text-cyan-300 hover:underline" disabled={pending}
                  onClick={() => startTransition(async () => {
                    const result = await resendCode(email);
                    setError(result.error ?? null);
                    setInfo(result.ok ? `New code sent to ${email}.` : null);
                  })}>
            Resend code
          </button>
        )}
      </div>
    </section>
  );
}
