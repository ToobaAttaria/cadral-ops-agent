"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

import {
  getConversations,
  getCurrentUser,
  PublicUser
} from "@/lib/api";

type QueueCounts = {
  open: number;
  escalated: number;
  pending_review: number;
};

const QUEUES: Array<{
  key: keyof QueueCounts;
  label: string;
  description: string;
  valueClass: string;
}> = [
  {
    key: "open",
    label: "Open conversations",
    description: "Waiting for a support response",
    valueClass: "text-primary"
  },
  {
    key: "escalated",
    label: "Escalated",
    description: "Needs a human follow-up",
    valueClass: "text-red-700"
  },
  {
    key: "pending_review",
    label: "Pending review",
    description: "Awaiting an approve, edit, or reject decision",
    valueClass: "text-amber-800"
  }
];

export default function DashboardPage() {
  const [user, setUser] = useState<PublicUser | null>(null);
  const [counts, setCounts] = useState<QueueCounts | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadId, setReloadId] = useState(0);

  useEffect(() => {
    let active = true;
    const loadOverview = async () => {
      setIsLoading(true);
      setError("");
      try {
        const [
          currentUser,
          openQueue,
          escalatedQueue,
          reviewQueue
        ] = await Promise.all([
          getCurrentUser(),
          getConversations({ page: 1, limit: 1, status: "open" }),
          getConversations({ page: 1, limit: 1, status: "escalated" }),
          getConversations({ page: 1, limit: 1, status: "pending_review" })
        ]);
        if (active) {
          setUser(currentUser);
          setCounts({
            open: openQueue.total,
            escalated: escalatedQueue.total,
            pending_review: reviewQueue.total
          });
        }
      } catch (loadError) {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Unable to load the operations overview."
          );
          setCounts(null);
        }
      } finally {
        if (active) setIsLoading(false);
      }
    };
    void loadOverview();
    return () => {
      active = false;
    };
  }, [reloadId]);

  const isAdmin = user?.role === "admin";

  return (
    <section>
      <p className="text-xs font-bold uppercase tracking-[0.12em] text-accent">
        {isAdmin ? "Admin overview" : "Team overview"}
      </p>
      <h1 className="mt-2 text-[30px] font-bold leading-[38px] text-ink">
        {isAdmin ? "Operations dashboard" : "Your support workspace"}
      </h1>
      <p className="mt-2 max-w-2xl text-sm text-muted">
        {isAdmin
          ? "Monitor the live queues and open analytics for operational performance."
          : "Review customer requests, prioritise escalations, and complete pending replies."}
      </p>

      {error ? (
        <div
          className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"
          role="alert"
        >
          <span>{error}</span>
          <button
            className="rounded-lg border border-red-300 px-3 py-2 font-semibold hover:bg-red-100"
            onClick={() => setReloadId((current) => current + 1)}
            type="button"
          >
            Retry
          </button>
        </div>
      ) : null}

      <div
        aria-label="Conversation queue counts"
        aria-live="polite"
        className="mt-8 grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
      >
        {QUEUES.map((queue) => (
          <article
            className="rounded-2xl border border-line bg-white p-5 shadow-sm"
            key={queue.key}
          >
            <h2 className="text-sm font-semibold text-secondary">
              {queue.label}
            </h2>
            <p className={`mt-3 text-3xl font-bold ${queue.valueClass}`}>
              {isLoading ? "…" : counts ? counts[queue.key] : "—"}
            </p>
            <p className="mt-2 text-sm text-muted">{queue.description}</p>
            <Link
              className="mt-4 inline-flex min-h-10 items-center font-semibold text-primary hover:underline"
              href="/dashboard/conversations"
            >
              View inbox
            </Link>
          </article>
        ))}
      </div>

      <div className="mt-6 flex flex-wrap gap-3">
        <Link
          className="inline-flex min-h-11 items-center rounded-lg bg-primary px-4 font-semibold text-white hover:bg-primary-hover"
          href="/dashboard/conversations"
        >
          Open conversations
        </Link>
        {isAdmin ? (
          <Link
            className="inline-flex min-h-11 items-center rounded-lg border border-line bg-white px-4 font-semibold text-primary hover:bg-stone-50"
            href="/dashboard/analytics"
          >
            View analytics
          </Link>
        ) : null}
      </div>
    </section>
  );
}
