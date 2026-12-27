import { useCallback, useEffect, useState } from "react";
import {
  cancelOrder,
  formatRupees,
  getOrder,
  listOrders,
  type OrderDetailData,
  type OrderSummaryData,
} from "../api/client";

const CANCELLABLE = new Set(["PLACED", "ACCEPTED"]);

interface Props {
  refreshKey: number;
}

export default function OrdersPanel({ refreshKey }: Props) {
  const [orders, setOrders] = useState<OrderSummaryData[]>([]);
  const [selected, setSelected] = useState<OrderDetailData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadList = useCallback(async () => {
    try {
      setOrders(await listOrders());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "could not load orders");
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await listOrders();
        if (!cancelled) {
          setOrders(data);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "could not load orders");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshKey]);

  async function select(orderId: string) {
    setBusy(true);
    setError(null);
    try {
      setSelected(await getOrder(orderId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "could not load order");
    } finally {
      setBusy(false);
    }
  }

  async function cancel(orderId: string) {
    setBusy(true);
    setError(null);
    try {
      await cancelOrder(orderId);
      await loadList();
      setSelected(await getOrder(orderId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "could not cancel order");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-label="Orders">
      <h3>Your orders</h3>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {orders.length === 0 && (
        <p className="hint">No orders yet. Place one from the chat.</p>
      )}
      <ul className="order-list">
        {orders.map((o) => (
          <li key={o.id}>
            <button
              type="button"
              className="order-row"
              onClick={() => void select(o.id)}
            >
              <span>
                {o.restaurant_id} — {o.status}
              </span>
              <span>{formatRupees(o.total_paise)}</span>
            </button>
          </li>
        ))}
      </ul>
      {selected && (
        <div className="order-detail">
          <h4>
            Order {selected.order.id.slice(0, 8)}… — {selected.order.status}
          </h4>
          <ul>
            {selected.items.map((i) => (
              <li key={i.dish_id}>
                {i.name} × {i.quantity} — {formatRupees(i.line_total_paise)}
              </li>
            ))}
          </ul>
          <ol className="history">
            {selected.history.map((h, idx) => (
              <li key={idx}>
                {h.from_status ? `${h.from_status} → ` : ""}
                {h.to_status} · {new Date(h.created_at).toLocaleString("en-IN")}
              </li>
            ))}
          </ol>
          {CANCELLABLE.has(selected.order.status) && (
            <button
              type="button"
              className="btn danger"
              disabled={busy}
              onClick={() => void cancel(selected.order.id)}
            >
              Cancel order
            </button>
          )}
        </div>
      )}
    </section>
  );
}
