import Link from "next/link";

export default function HomePage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-canvas px-4 py-12">
      <section className="w-full max-w-2xl rounded-2xl border border-line bg-white p-8 shadow-sm sm:p-12">
        <p className="text-xs font-bold uppercase tracking-[0.12em] text-accent">
          Northfield Home &amp; Living
        </p>
        <h1 className="mt-3 text-3xl font-bold text-ink">
          How can we help?
        </h1>
        <p className="mt-3 max-w-xl text-sm leading-6 text-muted">
          Get help with orders, delivery, returns, and product questions, or
          sign in to manage customer conversations.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link
            className="rounded-lg bg-primary px-5 py-3 font-semibold text-white hover:bg-primary-hover"
            href="/chat"
          >
            Customer chat
          </Link>
          <Link
            className="rounded-lg border border-line px-5 py-3 font-semibold text-ink hover:bg-stone-50"
            href="/login"
          >
            Staff login
          </Link>
        </div>
      </section>
    </main>
  );
}
