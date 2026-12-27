import { useState } from "react";
import { formatRupees, type CheckoutPreviewData } from "../api/client";

interface Props {
  preview: CheckoutPreviewData;
  onApprove: (highValueAck: boolean) => Promise<void>;
}

/**
 * Itemised backend preview with the explicit approval action.
 * Totals are rendered verbatim from the backend — never computed here.
 * Orders above Rs 2,000 additionally require the acknowledgement box.
 */
export default function CheckoutPreview({ preview, onApprove }: Props) {
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleApprove() {
    setBusy(true);
    setError(null);
    try {
      await onApprove(ack);
    } catch (err) {
      setError(err instanceof Error ? err.message : "approval failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="checkout-preview" aria-label="Checkout preview">
      <h4>Order preview — please confirm</h4>
      <table>
        <thead>
          <tr>
            <th>Item</th>
            <th>Qty</th>
            <th>Amount</th>
          </tr>
        </thead>
        <tbody>
          {preview.items.map((item) => (
            <tr key={item.dish_id}>
              <td>{item.name}</td>
              <td>{item.quantity}</td>
              <td>{formatRupees(item.line_total_paise)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="totals">
        <div>
          <dt>Subtotal</dt>
          <dd>{formatRupees(preview.subtotal_paise)}</dd>
        </div>
        <div>
          <dt>Fee</dt>
          <dd>{formatRupees(preview.fee_paise)}</dd>
        </div>
        <div>
          <dt>Tax</dt>
          <dd>{formatRupees(preview.tax_paise)}</dd>
        </div>
        <div className="grand-total">
          <dt>Total</dt>
          <dd>{formatRupees(preview.total_paise)}</dd>
        </div>
      </dl>
      <p className="eta">
        {preview.travel_unavailable
          ? `Prep time ~${preview.eta_minutes} min (delivery travel unavailable)`
          : `Estimated delivery ~${preview.eta_minutes} min`}
      </p>
      {preview.high_value && (
        <label className="ack-row">
          <input
            type="checkbox"
            checked={ack}
            onChange={(e) => setAck(e.target.checked)}
          />
          I confirm this order is above {"\u20B9"}2,000 and want to place it
          at this total.
        </label>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button
        type="button"
        className="btn primary"
        disabled={busy || (preview.high_value && !ack)}
        onClick={() => void handleApprove()}
      >
        {busy ? "Placing order…" : "Approve & place order"}
      </button>
    </section>
  );
}
