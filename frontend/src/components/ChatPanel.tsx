import { useRef, useState, type FormEvent } from "react";
import { streamChat, type ChatEvent, type ChatHistoryItem } from "../api/chat";
import {
  approveCheckout,
  placeCheckout,
  type CheckoutPreviewData,
} from "../api/client";
import CheckoutPreview from "./CheckoutPreview";

interface ToolTrace {
  id: string;
  name: string;
  status: "running" | "done";
  argsText: string;
  resultText?: string;
}

interface ChatMessage {
  id: number;
  role: "user" | "assistant" | "system";
  text: string;
  tools: ToolTrace[];
  preview: CheckoutPreviewData | null;
}

interface Props {
  onOrderPlaced: () => void;
}

function stringifyShort(value: unknown): string {
  try {
    const text = JSON.stringify(value, null, 2) ?? "";
    return text.length > 600 ? `${text.slice(0, 600)}…` : text;
  } catch {
    return String(value);
  }
}

export default function ChatPanel({ onOrderPlaced }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const historyRef = useRef<ChatHistoryItem[]>([]);
  const abortRef = useRef<AbortController | null>(null);
  const nextId = useRef(1);

  function patchAssistant(id: number, patch: (m: ChatMessage) => ChatMessage) {
    setMessages((prev) => prev.map((m) => (m.id === id ? patch(m) : m)));
  }

  async function handleApprove(preview: CheckoutPreviewData, ack: boolean) {
    await approveCheckout(preview.confirmation_id, ack);
    const placed = await placeCheckout(preview.confirmation_id, ack);
    const id = nextId.current++;
    setMessages((prev) => [
      ...prev,
      {
        id,
        role: "system",
        text: `Order placed (${placed.id}) — status ${placed.status}. Track it in your orders.`,
        tools: [],
        preview: null,
      },
    ]);
    onOrderPlaced();
  }

  async function send(text: string) {
    const userId = nextId.current++;
    const assistantId = nextId.current++;
    const historySnapshot = [...historyRef.current];
    historyRef.current.push({ role: "user", content: text });
    setMessages((prev) => [
      ...prev,
      { id: userId, role: "user", text, tools: [], preview: null },
      { id: assistantId, role: "assistant", text: "", tools: [], preview: null },
    ]);
    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;
    let assistantText = "";
    const previewHolder: { value: CheckoutPreviewData | null } = { value: null };
    let sawErrorEvent = false;

    const onEvent = (event: ChatEvent) => {
      const data = event.data;
      if (event.event === "text_delta") {
        const delta = String(data.content ?? "");
        assistantText += delta;
        patchAssistant(assistantId, (m) => ({ ...m, text: m.text + delta }));
      } else if (event.event === "tool_call_started") {
        const trace: ToolTrace = {
          id: String(data.tool_call_id ?? ""),
          name: String(data.tool_name ?? "tool"),
          status: "running",
          argsText: stringifyShort(data.args),
        };
        patchAssistant(assistantId, (m) => ({ ...m, tools: [...m.tools, trace] }));
      } else if (event.event === "tool_call_completed") {
        const callId = String(data.tool_call_id ?? "");
        patchAssistant(assistantId, (m) => ({
          ...m,
          tools: m.tools.map((t) =>
            t.id === callId
              ? { ...t, status: "done", resultText: stringifyShort(data.content) }
              : t,
          ),
        }));
      } else if (event.event === "approval_required") {
        previewHolder.value = data.preview as CheckoutPreviewData;
        const preview = previewHolder.value;
        patchAssistant(assistantId, (m) => ({ ...m, preview }));
      } else if (event.event === "error") {
        sawErrorEvent = true;
        const id = nextId.current++;
        const code = String(data.code ?? "error");
        const text =
          code === "provider_error_recoverable"
            ? "The assistant hit a provider hiccup after updating your cart. Your cart is saved — say “continue with checkout” and I’ll preview your order."
            : code === "tool_step_limit"
              ? "That took too many steps, so I stopped. Please try asking for one specific dish."
              : code === "model_not_configured"
                ? "The assistant is not configured yet. Please try again later."
                : "Something went wrong while I was working on that. Your cart is unchanged — please try again in a moment.";
        setMessages((prev) => [
          ...prev,
          { id, role: "system", text, tools: [], preview: null },
        ]);
      }
    };

    try {
      await streamChat(text, historySnapshot, onEvent, controller.signal);
    } catch (err) {
      const id = nextId.current++;
      const aborted = controller.signal.aborted;
      setMessages((prev) => [
        ...prev,
        {
          id,
          role: "system",
          text: aborted
            ? "Stopped."
            : `Connection problem: ${err instanceof Error ? err.message : "request failed"}`,
          tools: [],
          preview: null,
        },
      ]);
      if (sawErrorEvent) return;
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
    const summary =
      assistantText ||
      (previewHolder.value
        ? `Order preview ready, total ${(previewHolder.value.total_paise / 100).toFixed(2)} rupees.`
        : "");
    if (summary) historyRef.current.push({ role: "assistant", content: summary });
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const text = input.trim();
    if (!text || streaming) return;
    setInput("");
    void send(text);
  }

  return (
    <section className="chat-panel" aria-label="Chat">
      <div className="messages" aria-live="polite">
        {messages.length === 0 && (
          <p className="hint">
            Try: “order something spicy under 300 rupees, no peanuts, I am vegetarian”
          </p>
        )}
        {messages.map((m) => (
          <div key={m.id} className={`msg msg-${m.role}`}>
            {m.text && <p className="msg-text">{m.text}</p>}
            {m.tools.length > 0 && (
              <div className="tool-traces">
                {m.tools.map((t) => (
                  <details key={t.id || t.name} className="tool-trace">
                    <summary>
                      {t.name} — {t.status === "running" ? "running…" : "done"}
                    </summary>
                    <pre>args: {t.argsText}</pre>
                    {t.resultText && <pre>result: {t.resultText}</pre>}
                  </details>
                ))}
              </div>
            )}
            {m.preview && (
              <CheckoutPreview
                preview={m.preview}
                onApprove={(ack) => handleApprove(m.preview as CheckoutPreviewData, ack)}
              />
            )}
          </div>
        ))}
      </div>
      <form className="composer" onSubmit={handleSubmit}>
        <label className="sr-only" htmlFor="chat-input">
          Message Genie
        </label>
        <input
          id="chat-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask for food…"
          disabled={streaming}
        />
        {streaming ? (
          <button type="button" className="btn" onClick={() => abortRef.current?.abort()}>
            Stop
          </button>
        ) : (
          <button type="submit" className="btn primary" disabled={!input.trim()}>
            Send
          </button>
        )}
      </form>
    </section>
  );
}
