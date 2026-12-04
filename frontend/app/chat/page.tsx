"use client";

import { FormEvent, useState } from "react";
import { ChatStreamCompletion, streamChatMessage } from "@/lib/api";

type ChatMessage = {
  id: string;
  sender: "customer" | "assistant";
  text: string;
  citations: ChatStreamCompletion["citations"];
  isStreaming?: boolean;
};

export default function ChatPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string>();
  const [text, setText] = useState("");
  const [email, setEmail] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState("");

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
        current.map((message) =>
          message.id === assistantId
            ? {
                ...message,
                id: completion.message_id,
                citations: completion.citations,
                isStreaming: false
              }
            : message
        )
      );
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
        <p className="text-xs font-bold uppercase tracking-[0.12em] text-accent">
          Northfield Home &amp; Living
        </p>
        <h1 className="mt-2 text-2xl font-bold text-ink">Customer support</h1>
        <p className="mt-1 text-sm text-muted">
          Ask a question and our assistant will reply.
        </p>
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
              className={`max-w-[90%] rounded-xl border p-4 ${
                message.sender === "customer"
                  ? "ml-auto border-blue-100 bg-blue-50"
                  : "border-line bg-white"
              }`}
            >
              <p className="mb-2 text-xs font-bold capitalize text-secondary">
                {message.sender === "customer" ? "You" : "Cadral assistant"}
              </p>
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
                <ul className="mt-3 space-y-1 border-t border-line pt-3 text-xs text-muted">
                  {message.citations.map((citation, index) => (
                    <li key={citation.id ?? `${citation.source}-${index}`}>
                      Source: {citation.source}
                      {citation.page !== null && citation.page !== undefined
                        ? ` · page ${citation.page}`
                        : ""}
                    </li>
                  ))}
                </ul>
              ) : null}
            </article>
          ))
        ) : (
          <div className="rounded-xl border border-dashed border-line bg-white p-8 text-center">
            <p className="font-semibold text-ink">How can we help?</p>
            <p className="mt-2 text-sm text-muted">
              Your conversation will appear here.
            </p>
          </div>
        )}
      </section>

      {error ? (
        <p className="mb-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-danger" role="alert">
          {error}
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
          onChange={(event) => setEmail(event.target.value)}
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
