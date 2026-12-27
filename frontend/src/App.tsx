import { useEffect, useState } from "react";
import { logout, me, setCsrfToken, type UserProfileData } from "./api/client";
import AuthPanel from "./components/AuthPanel";
import CartPanel from "./components/CartPanel";
import ChatPanel from "./components/ChatPanel";
import OrdersPanel from "./components/OrdersPanel";
import ProfilePanel from "./components/ProfilePanel";
import "./App.css";

export default function App() {
  const [profile, setProfile] = useState<UserProfileData | null>(null);
  const [checking, setChecking] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    me()
      .then((p) => {
        if (!cancelled) setProfile(p);
      })
      .catch(() => {
        if (!cancelled) setProfile(null);
      })
      .finally(() => {
        if (!cancelled) setChecking(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleLogout() {
    try {
      await logout();
    } catch {
      // Even if the server call fails, drop local auth state.
    }
    setCsrfToken(null);
    setProfile(null);
  }

  if (checking) {
    return <main className="auth-panel">Loading…</main>;
  }

  if (profile === null) {
    return <AuthPanel onAuthed={setProfile} />;
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <h1>Twiggy + Genie</h1>
        <span className="user-email">{profile.email ?? profile.city}</span>
        <button type="button" className="btn" onClick={() => void handleLogout()}>
          Log out
        </button>
      </header>
      <main className="layout">
        <ChatPanel
          onOrderPlaced={() => setRefreshKey((k) => k + 1)}
        />
        <aside className="side-column">
          <ProfilePanel
            key={`${profile.email ?? profile.city}-${profile.profile_version}`}
            profile={profile}
            onSaved={setProfile}
          />
          <CartPanel refreshKey={refreshKey} />
          <OrdersPanel refreshKey={refreshKey} />
        </aside>
      </main>
    </div>
  );
}
