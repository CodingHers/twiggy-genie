import { getCsrfToken } from "./client";

export interface ChatHistoryItem {
  role: "user" | "assistant";
  content: string;
}

export interface ChatEvent {
  event: string;
  data: Record<string, unknown>;
}

function parseBlock(block: string, onEvent: (event: ChatEvent) => void): void {
  for (const line of block.split("\n")) {
    if (!line.startsWith("data: ")) continue;
    try {
      onEvent(JSON.parse(line.slice("data: ".length)) as ChatEvent);
    } catch {
      // Ignore malformed/partial frames; the next block resynchronises.
    }
  }
}

/**
 * Streams one chat turn from POST /api/chat (SSE over fetch).
 * Buffers partial chunks across reads so frames split anywhere parse.
 */
export async function streamChat(
  message: string,
  history: ChatHistoryItem[],
  onEvent: (event: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const csrf = getCsrfToken();
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const response = await fetch("/api/chat", {
    method: "POST",
    credentials: "include",
    headers,
    body: JSON.stringify({ message, history }),
    signal,
  });
  if (!response.ok || !response.body) {
    throw new Error(`chat request failed (${response.status})`);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      parseBlock(buffer.slice(0, boundary), onEvent);
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf("\n\n");
    }
  }
  buffer += decoder.decode();
  if (buffer.trim()) parseBlock(buffer, onEvent);
}
