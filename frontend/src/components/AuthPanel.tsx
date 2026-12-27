import { useState, type FormEvent } from "react";
import {
  ApiError,
  login,
  signup,
  type UserProfileData,
} from "../api/client";

const DIETS = ["veg", "jain", "eggetarian", "nonveg"] as const;

interface Props {
  onAuthed: (profile: UserProfileData) => void;
}

export default function AuthPanel({ onAuthed }: Props) {
  const [mode, setMode] = useState<"login" | "signup">("signup");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [diet, setDiet] = useState<string>("veg");
  const [allergens, setAllergens] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [address, setAddress] = useState("");
  const [budget, setBudget] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const profile =
        mode === "signup"
          ? await signup({
              email,
              password,
              diet,
              allergens: allergens
                .split(",")
                .map((a) => a.trim())
                .filter(Boolean),
              city,
              address_line: address.trim() === "" ? null : address.trim(),
              budget: budget.trim() === "" ? null : Number(budget),
            })
          : await login(email, password);
      onAuthed(profile);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : err instanceof Error
            ? err.message
            : "authentication failed",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-panel">
      <h1>Twiggy + Genie</h1>
      <p>Order food with your AI assistant — safely, every time.</p>
      <div className="mode-tabs" role="tablist" aria-label="Authentication mode">
        <button
          type="button"
          role="tab"
          aria-selected={mode === "signup"}
          className={mode === "signup" ? "active" : ""}
          onClick={() => setMode("signup")}
        >
          Sign up
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === "login"}
          className={mode === "login" ? "active" : ""}
          onClick={() => setMode("login")}
        >
          Log in
        </button>
      </div>
      <form onSubmit={(e) => void handleSubmit(e)}>
        <label>
          Email
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
          />
        </label>
        <label>
          Password
          <input
            type="password"
            required
            minLength={mode === "signup" ? 12 : 1}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "signup" ? "new-password" : "current-password"}
          />
        </label>
        {mode === "signup" && (
          <>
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
              <input
                required
                value={city}
                onChange={(e) => setCity(e.target.value)}
              />
            </label>
            <label>
              Delivery address (optional)
              <input
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                autoComplete="street-address"
                placeholder="Flat / street / area"
              />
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
          </>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="btn primary" disabled={busy}>
          {busy ? "Please wait…" : mode === "signup" ? "Create account" : "Log in"}
        </button>
      </form>
    </main>
  );
}
