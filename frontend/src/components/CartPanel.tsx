import { useEffect, useState } from "react";
import {
  clearCart,
  formatRupees,
  getCart,
  removeCartItem,
  setCartQuantity,
  type CartData,
} from "../api/client";

interface Props {
  refreshKey: number;
}

/** Cart panel. All amounts come from the backend verbatim. */
export default function CartPanel({ refreshKey }: Props) {
  const [cart, setCart] = useState<CartData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await getCart();
        if (!cancelled) {
          setCart(data);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "could not load cart");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshKey]);

  async function act(fn: () => Promise<CartData>) {
    setBusy(true);
    setError(null);
    try {
      setCart(await fn());
    } catch (err) {
      setError(err instanceof Error ? err.message : "cart update failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-label="Cart">
      <h3>Cart</h3>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {cart === null && !error && <p>Loading cart…</p>}
      {cart !== null && cart.items.length === 0 && (
        <p className="hint">Your cart is empty.</p>
      )}
      {cart !== null && cart.items.length > 0 && (
        <>
          <ul className="cart-items">
            {cart.items.map((item) => (
              <li key={item.dish_id}>
                <span className="item-name">
                  {item.name} ({item.restaurant_id})
                </span>
                <span className="qty-controls">
                  <button
                    type="button"
                    aria-label={`Decrease quantity of ${item.name}`}
                    disabled={busy}
                    onClick={() =>
                      void act(() => setCartQuantity(item.dish_id, item.quantity - 1))
                    }
                  >
                    −
                  </button>
                  <span>{item.quantity}</span>
                  <button
                    type="button"
                    aria-label={`Increase quantity of ${item.name}`}
                    disabled={busy}
                    onClick={() =>
                      void act(() => setCartQuantity(item.dish_id, item.quantity + 1))
                    }
                  >
                    +
                  </button>
                </span>
                <span>{formatRupees(item.line_total_paise)}</span>
                <button
                  type="button"
                  className="btn small"
                  disabled={busy}
                  onClick={() => void act(() => removeCartItem(item.dish_id))}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
          <dl className="totals">
            <div>
              <dt>Subtotal</dt>
              <dd>{formatRupees(cart.subtotal_paise)}</dd>
            </div>
            <div>
              <dt>Fee</dt>
              <dd>{formatRupees(cart.fee_paise)}</dd>
            </div>
            <div>
              <dt>Tax</dt>
              <dd>{formatRupees(cart.tax_paise)}</dd>
            </div>
            <div className="grand-total">
              <dt>Total</dt>
              <dd>{formatRupees(cart.total_paise)}</dd>
            </div>
          </dl>
          <p className="eta">
            {cart.eta_minutes === null
              ? "Delivery estimate unavailable"
              : cart.travel_unavailable
                ? `Prep ~${cart.eta_minutes} min (travel unavailable)`
                : `Estimated delivery ~${cart.eta_minutes} min`}
          </p>
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => void act(() => clearCart())}
          >
            Clear cart
          </button>
        </>
      )}
    </section>
  );
}
