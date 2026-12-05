export function deduplicateMessagesById<T extends { id: string }>(
  messages: T[]
): T[] {
  const uniqueMessages = new Map<string, T>();
  for (const message of messages) {
    if (!uniqueMessages.has(message.id)) {
      uniqueMessages.set(message.id, message);
    }
  }
  return Array.from(uniqueMessages.values());
}
