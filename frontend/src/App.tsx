import { useEffect, useState } from "react";
import * as api from "./api";
import { Ordering } from "./Ordering";
import { Welcome } from "./Welcome";

export function App() {
  const [profile, setProfile] = useState<api.Profile | null>(null);
  const [loading, setLoading] = useState(api.getToken() !== null);
  const [error, setError] = useState("");

  async function loadProfile() {
    setLoading(true);
    setError("");
    try {
      setProfile(await api.getProfile());
    } catch (problem) {
      const { status, message } = problem as api.ApiError;
      if (status === 401) api.setToken(null); // the token expired
      else setError(message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (api.getToken()) void loadProfile();
  }, []);

  function logOut() {
    api.setToken(null);
    setProfile(null);
  }

  if (loading) return <p className="page-note" role="status">Loading Twiggy…</p>;
  if (error) {
    return (
      <div className="page-note" role="alert">
        <p>{error}</p>
        <button className="button" onClick={loadProfile}>Try again</button>
      </div>
    );
  }
  if (!profile) {
    return <Welcome onToken={(token) => { api.setToken(token); void loadProfile(); }} />;
  }
  return <Ordering profile={profile} onProfile={setProfile} onLogOut={logOut} />;
}
