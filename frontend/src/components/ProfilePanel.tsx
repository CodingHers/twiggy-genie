import { useState, type FormEvent } from "react";
import { updateProfile, type UserProfileData } from "../api/client";

const DIETS = ["veg", "jain", "eggetarian", "nonveg"] as const;

interface Props {
  profile: UserProfileData;
  onSaved: (profile: UserProfileData) => void;
}

export default function ProfilePanel({ profile, onSaved }: Props) {
  const [diet, setDiet] = useState(profile.diet);
  const [allergens, setAllergens] = useState(profile.allergens.join(", "));
  const [city, setCity] = useState(profile.city);
  const [address, setAddress] = useState(profile.address_line ?? "");
  const [budget, setBudget] = useState(
    profile.default_budget_paise === null
      ? ""
      : String(profile.default_budget_paise / 100),
  );
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  // Parent remounts this panel (key=profile_version) after saves, so
  // initial state from props is always current — no sync effect needed.
  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSaved(false);
    setBusy(true);
    try {
      const updated = await updateProfile({
        diet,
        allergens: allergens
          .split(",")
          .map((a) => a.trim())
          .filter(Boolean),
        city,
        address_line: address.trim() === "" ? null : address,
        default_budget_rupees: budget.trim() === "" ? null : Number(budget),
      });
      onSaved(updated);
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "could not save profile");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-label="Profile">
      <h3>Profile{profile.email ? ` — ${profile.email}` : ""}</h3>
      <form onSubmit={(e) => void handleSubmit(e)}>
        <label>
          Diet
          <select value={diet} onChange={(e) => setDiet(e.target.value)}>
            {DIETS.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </label>
        <label>
          Allergens (comma-separated)
          <input
            value={allergens}
            onChange={(e) => setAllergens(e.target.value)}
            placeholder="peanut, dairy"
          />
        </label>
        <label>
          City
          <input value={city} onChange={(e) => setCity(e.target.value)} required />
        </label>
        <label>
          Delivery address (optional)
          <input value={address} onChange={(e) => setAddress(e.target.value)} />
        </label>
        <label>
          Default budget (₹, optional)
          <input
            type="number"
            min="1"
            value={budget}
            onChange={(e) => setBudget(e.target.value)}
          />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {saved && <p className="hint">Saved.</p>}
        <button type="submit" className="btn primary" disabled={busy}>
          {busy ? "Saving…" : "Save profile"}
        </button>
      </form>
    </section>
  );
}
