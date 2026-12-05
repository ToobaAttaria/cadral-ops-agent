"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { login } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setIsSubmitting(true);
    try {
      await login(email, password);
      router.replace("/dashboard");
    } catch (loginError) {
      setError(
        loginError instanceof Error
          ? loginError.message
          : "Unable to sign in. Please try again."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10">
      <section className="w-full max-w-[420px] rounded-xl border border-line bg-white p-8 shadow-sm">
        <div className="mb-8">
          <div className="mb-6 flex h-10 w-10 items-center justify-center rounded-lg bg-primary text-lg font-bold text-white">
            C
          </div>
          <p className="mb-2 text-xs font-bold uppercase tracking-[0.12em] text-accent">
            Operations workspace
          </p>
          <h1 className="text-[30px] font-bold leading-[38px] text-ink">
            Sign in to Cadral
          </h1>
          <p className="mt-2 text-sm text-muted">
            Use your administrator or agent account.
          </p>
        </div>

        <form className="space-y-5" onSubmit={handleSubmit}>
          <label className="block space-y-2 text-sm font-semibold text-ink">
            Email address
            <input
              autoComplete="username"
              className="h-11 w-full rounded-lg border border-line bg-white px-3 font-normal text-ink placeholder:text-stone-400"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
          </label>
          <label className="block space-y-2 text-sm font-semibold text-ink">
            Password
            <input
              autoComplete="current-password"
              className="h-11 w-full rounded-lg border border-line bg-white px-3 font-normal text-ink placeholder:text-stone-400"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </label>
          {error ? (
            <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-danger" role="alert">
              {error}
            </p>
          ) : null}
          <button
            className="h-11 w-full rounded-lg bg-primary px-4 font-semibold text-white transition-colors hover:bg-primary-hover disabled:cursor-not-allowed disabled:opacity-60"
            type="submit"
            disabled={isSubmitting}
          >
            {isSubmitting ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className="mt-6 text-xs leading-5 text-muted">
          Your session is held in an HttpOnly cookie; this dashboard does not
          save access tokens in browser storage.
        </p>
      </section>
    </main>
  );
}
