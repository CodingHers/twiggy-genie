import { afterEach, describe, expect, it, vi } from "vitest";
import { streamChat, type ChatEvent } from "./chat";

function streamFrom(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("streamChat", () => {
  it("parses SSE frames split across chunk boundaries", async () => {
    const frame1 = 'data: {"event":"message_start","data":{}}\n\n';
    const frame2 =
      'data: {"event":"text_delta","data":{"content":"hello"}}\n\n';
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        body: streamFrom([frame1.slice(0, 10), frame1.slice(10) + frame2]),
      })),
    );
    const events: ChatEvent[] = [];
    await streamChat("hi", [], (e) => events.push(e));
    expect(events.map((e) => e.event)).toEqual(["message_start", "text_delta"]);
    expect(events[1].data.content).toBe("hello");
  });

  it("throws on a non-ok response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 401, body: null })),
    );
    await expect(streamChat("hi", [], () => {})).rejects.toThrow(/401/);
  });
});
