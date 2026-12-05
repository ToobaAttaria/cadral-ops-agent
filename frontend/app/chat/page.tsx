"use client";

import { FormEvent, useEffect, useState, useSyncExternalStore } from "react";
import {
  acknowledgeWebReply,
  ChatStreamCompletion,
  getQueuedWebReplies,
  streamChatMessage
} from "@/lib/api";
import { deduplicateMessagesById } from "@/lib/chat-messages";

type ChatMessage = {
  id: string;
  sender: "customer" | "assistant";
  text: string;
  citations: ChatStreamCompletion["citations"];
  deliveryStatus?: "queued" | "sent" | "pending_review";
  isStreaming?: boolean;
};

const EMAIL_STORAGE_KEY = "cadral-customer-email";
const EMAIL_STORAGE_EVENT = "cadral-customer-email-change";
const SUGGESTED_QUESTIONS = [
  "Where is my order?",
  "How do I return an item?",
  "What are the delivery options?"
];

function getSavedEmail(): string {
  return window.localStorage.getItem(EMAIL_STORAGE_KEY) ?? "";
}

function subscribeToSavedEmail(onStoreChange: () => void): () => void {
  window.addEventListener("storage", onStoreChange);
  window.addEventListener(EMAIL_STORAGE_EVENT, onStoreChange);
  return () => {
    window.removeEventListener("storage", onStoreChange);
    window.removeEventListener(EMAIL_STORAGE_EVENT, onStoreChange);
  };
}

function deliveryStatusStyle(status: ChatMessage["deliveryStatus"]): string {
  if (status === "sent") return "bg-emerald-50 text-emerald-700";
  return "bg-amber-50 text-amber-800";
}

export default function ChatPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string>();
  const [text, setText] = useState("");
  const email = useSyncExternalStore(
    subscribeToSavedEmail,
    getSavedEmail,
    () => ""
  );
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState("");
  const [deliveryError, setDeliveryError] = useState("");

  useEffect(() => {
    if (!conversationId) return;
    let active = true;
    let isPolling = false;

    const pollQueuedReplies = async () => {
      if (isPolling) return;
      isPolling = true;
      try {
        const { items } = await getQueuedWebReplies(conversationId);
        for (const reply of items) {
          if (!active) return;
          setMessages((current) => {
            const existing = current.some((message) => message.id === reply.id);
            const delivered: ChatMessage = {
              id: reply.id,
              sender: "assistant",
              text: reply.text,
              citations: reply.citations,
              deliveryStatus: "queued"
            };
            return deduplicateMessagesById(
              existing
                ? current.map((message) =>
                    message.id === reply.id ? delivered : message
                  )
                : [...current, delivered]
            );
          });
          await acknowledgeWebReply(conversationId, reply.id);
          setMessages((current) =>
            current.map((message) =>
              message.id === reply.id
                ? { ...message, deliveryStatus: "sent" }
                : message
            )
          );
        }
        if (active) setDeliveryError("");
      } catch (pollError) {
        if (active) {
          setDeliveryError(
            pollError instanceof Error
              ? pollError.message
              : "An approved reply could not be confirmed."
          );
        }
      } finally {
        isPolling = false;
      }
    };

    void pollQueuedReplies();
    const timer = window.setInterval(() => void pollQueuedReplies(), 3000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [conversationId]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const messageText = text.trim();
    if (!messageText || isSending) return;

    const timestamp = Date.now();
    const assistantId = `assistant-${timestamp}`;
    setMessages((current) => [
      ...current,
      {
        id: `customer-${timestamp}`,
        sender: "customer",
        text: messageText,
        citations: []
      },
      {
        id: assistantId,
        sender: "assistant",
        text: "",
        citations: [],
        isStreaming: true
      }
    ]);
    setText("");
    setError("");
    setIsSending(true);

    try {
      const completion = await streamChatMessage(
        {
          channel: "web",
          text: messageText,
          conversation_id: conversationId,
          customer_email_or_id: email.trim() || undefined
        },
        (token) => {
          setMessages((current) =>
            current.map((message) =>
              message.id === assistantId
                ? { ...message, text: message.text + token }
                : message
            )
          );
        }
      );
      setConversationId(completion.conversation_id);
      setMessages((current) =>
        deduplicateMessagesById(
          current.map((message) =>
            message.id === assistantId
              ? {
                  ...message,
                  id: completion.message_id,
                  text:
                    completion.status === "pending_review"
                      ? "Your reply is awaiting a support review."
                      : message.text,
                  citations: completion.citations,
                  deliveryStatus:
                    completion.status === "pending_review"
                      ? "pending_review"
                      : "queued",
                  isStreaming: false
                }
              : message
          )
        )
      );
      if (completion.status !== "pending_review") {
        try {
          await acknowledgeWebReply(
            completion.conversation_id,
            completion.message_id
          );
          setMessages((current) =>
            current.map((message) =>
              message.id === completion.message_id
                ? { ...message, deliveryStatus: "sent" }
                : message
            )
          );
          setDeliveryError("");
        } catch (acknowledgementError) {
          setDeliveryError(
            acknowledgementError instanceof Error
              ? acknowledgementError.message
              : "The reply was shown, but delivery could not be confirmed."
          );
        }
      }
    } catch (sendError) {
      setMessages((current) =>
        current.filter((message) => message.id !== assistantId)
      );
      setError(
        sendError instanceof Error
          ? sendError.message
          : "The message could not be sent."
      );
    } finally {
      setIsSending(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col bg-canvas px-4 py-6 sm:px-6">
      <header className="border-b border-line pb-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.12em] text-accent">
              Northfield Home &amp; Living
            </p>
            <h1 className="mt-2 text-2xl font-bold text-ink">Customer support</h1>
            <p className="mt-1 text-sm text-muted">
              Ask a question and our assistant will reply.
            </p>
          </div>
          <button
            className="min-h-10 rounded-lg border border-line bg-white px-4 text-sm font-semibold text-ink hover:bg-stone-50"
            type="button"
            disabled={isSending}
            onClick={() => {
              setMessages([]);
              setConversationId(undefined);
              setText("");
              setError("");
              setDeliveryError("");
            }}
          >
            New chat
          </button>
        </div>
      </header>

      <section
        className="flex-1 space-y-4 py-6"
        aria-live="polite"
        aria-label="Chat messages"
      >
        {messages.length ? (
          messages.map((message) => (
            <article
              key={message.id}
              className={`max-w-[90%] rounded-2xl border p-4 shadow-sm ${
                message.sender === "customer"
                  ? "ml-auto border-primary/20 bg-primary/10"
                  : "border-line bg-white"
              }`}
            >
              <p className="mb-2 text-xs font-bold capitalize text-secondary">
                {message.sender === "customer" ? "You" : "Cadral assistant"}
              </p>
              {message.deliveryStatus ? (
                <span
                  className={`mb-2 inline-flex rounded-full px-2 py-1 text-[11px] font-semibold ${deliveryStatusStyle(
                    message.deliveryStatus
                  )}`}
                >
                  {message.deliveryStatus === "pending_review"
                    ? "Pending review"
                    : message.deliveryStatus}
                </span>
              ) : null}
              <p className="whitespace-pre-wrap break-words leading-6 text-ink">
                {message.text ||
                  (message.isStreaming ? "Thinking…" : "No reply text.")}
              </p>
              {message.isStreaming && message.text ? (
                <span className="mt-2 inline-flex items-center gap-2 text-xs font-semibold text-accent">
                  <span className="h-2 w-2 animate-pulse rounded-full bg-accent" />
                  Replying
                </span>
              ) : null}
              {message.citations.length ? (
                <div className="mt-3 border-t border-line pt-3">
                  <p className="mb-2 text-xs font-semibold text-secondary">
                    Sources
                  </p>
                  <ul className="flex flex-wrap gap-2">
                    {message.citations.map((citation, index) => {
                      const label = `${citation.source}${
                        citation.page !== null && citation.page !== undefined
                          ? ` · page ${citation.page}`
                          : ""
                      }`;
                      return (
                        <li key={citation.id ?? `${citation.source}-${index}`}>
                          {/^https?:\/\//i.test(citation.source) ? (
                            <a
                              className="inline-flex max-w-full rounded-full border border-line bg-stone-50 px-3 py-1 text-xs text-primary underline"
                              href={citation.source}
                              rel="noreferrer"
                              target="_blank"
                            >
                              {label}
                            </a>
                          ) : (
                            <span className="inline-flex max-w-full rounded-full border border-line bg-stone-50 px-3 py-1 text-xs text-secondary">
                              {label}
                            </span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ) : null}
            </article>
          ))
        ) : (
          <div className="rounded-2xl border border-line bg-white p-6 shadow-sm sm:p-8">
            <p className="text-xs font-bold uppercase tracking-wide text-accent">
              Northfield Home &amp; Living
            </p>
            <p className="mt-2 text-xl font-semibold text-ink">
              Hello! What can we help you with today?
            </p>
            <p className="mt-2 text-sm text-muted">
              Choose a starting point or type your question below.
            </p>
            <div className="mt-5 flex flex-wrap gap-2">
              {SUGGESTED_QUESTIONS.map((question) => (
                <button
                  className="min-h-10 rounded-full border border-line bg-canvas px-4 py-2 text-left text-sm font-medium text-secondary transition-colors hover:border-primary/40 hover:bg-primary/5"
                  key={question}
                  onClick={() => setText(question)}
                  type="button"
                >
                  {question}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      {error ? (
        <p className="mb-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
      {deliveryError ? (
        <p
          className="mb-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"
          role="status"
        >
          Delivery confirmation is pending. This chat will retry automatically.
        </p>
      ) : null}

      <form
        className="sticky bottom-0 border-t border-line bg-canvas py-4"
        onSubmit={handleSubmit}
      >
        <input
          className="mb-3 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink"
          type="email"
          placeholder="Your email (used at checkout)"
          maxLength={255}
          value={email}
          onChange={(event) => {
            const value = event.target.value;
            if (value) {
              window.localStorage.setItem(EMAIL_STORAGE_KEY, value);
            } else {
              window.localStorage.removeItem(EMAIL_STORAGE_KEY);
            }
            window.dispatchEvent(new Event(EMAIL_STORAGE_EVENT));
          }}
          disabled={isSending}
        />
        <label className="sr-only" htmlFor="chat-message">
          Type your message
        </label>
        <div className="flex items-end gap-3">
          <textarea
            id="chat-message"
            className="min-h-12 flex-1 resize-y rounded-lg border border-line bg-white px-3 py-3 text-ink"
            placeholder="Type your message…"
            rows={2}
            maxLength={10000}
            value={text}
            onChange={(event) => setText(event.target.value)}
            disabled={isSending}
          />
          <button
            className="min-h-12 rounded-lg bg-primary px-5 font-semibold text-white hover:bg-primary-hover disabled:cursor-not-allowed disabled:opacity-60"
            type="submit"
            disabled={isSending || !text.trim()}
          >
            {isSending ? "Sending…" : "Send"}
          </button>
        </div>
      </form>
    </main>
  );
}
