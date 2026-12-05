import assert from "node:assert/strict";
import test from "node:test";

import { deduplicateMessagesById } from "../lib/chat-messages.ts";

test("keeps a streamed reply once when polling returns the same message id", () => {
  const customerMessage = { id: "customer-1", sender: "customer", text: "Question" };
  const streamedReply = {
    id: "reply-1",
    sender: "assistant",
    text: "I don't know",
    deliveryStatus: "queued"
  };
  const queuedReply = {
    id: "reply-1",
    sender: "assistant",
    text: "I don't know",
    deliveryStatus: "queued"
  };

  const messages = deduplicateMessagesById([
    customerMessage,
    streamedReply,
    queuedReply
  ]);

  assert.deepEqual(messages, [customerMessage, streamedReply]);
});
