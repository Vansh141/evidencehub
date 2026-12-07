import type { ChatEvent } from "@evidencehub/shared";

import { apiFetch } from "./api";

/**
 * POST /chat and parse the Server-Sent Events stream. EventSource only supports GET,
 * so we read the response body and split on blank lines ourselves.
 */
export async function streamChat(
  question: string,
  conversationId: string | null,
  onEvent: (event: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await apiFetch("/chat", {
    method: "POST",
    body: JSON.stringify({ question, conversation_id: conversationId }),
    headers: { Accept: "text/event-stream" },
    signal,
  });
  if (!response.body) throw new Error("Streaming is not supported by this browser.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const raw = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      for (const line of raw.split("\n")) {
        if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)) as ChatEvent);
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
}
