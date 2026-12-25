import { type FormEvent, useState } from "react";
import * as api from "./api";
import { EMPTY_PROFILE, ProfileFields } from "./ProfileFields";

export function Welcome({ onToken }: { onToken: (token: string) => void }) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [account, setAccount] = useState({ name: "", email: "", password: "" });
  const [profile, setProfile] = useState(EMPTY_PROFILE);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function enter(request: () => Promise<{ token: string }>) {
    setBusy(true);
    setError("");
    try {
      onToken((await request()).token);
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void enter(() =>
      mode === "login"
        ? api.logIn(account.email, account.password)
        : api.signUp({ ...account, ...profile }),
    );
  }

  const field = (name: keyof typeof account) => ({
    value: account[name],
    required: true,
    onChange: (e: { target: { value: string } }) => setAccount({ ...account, [name]: e.target.value }),
  });

  return (
    <main className="welcome">
      <section className="welcome-intro">
        <img src="/leaf.svg" alt="" width={48} height={48} />
        <h1>Tell Genie what you feel like eating.</h1>
        <p>
          “Something spicy under ₹300 in 30 minutes.” Genie finds it, keeps to your diet and allergies,
          and orders only after you say yes.
        </p>
        <button className="button" disabled={busy} onClick={() => enter(api.startDemo)}>
          Try it without an account
        </button>
        <p className="hint">The demo is vegetarian, peanut-free, in Bengaluru, with a ₹500 budget. You can change all of it.</p>
      </section>

      <form className="card" onSubmit={submit}>
        <h2>{mode === "login" ? "Log in" : "Create your account"}</h2>
        {mode === "signup" && (
          <label className="field">Name<input {...field("name")} maxLength={80} autoComplete="name" /></label>
        )}
        <label className="field">Email<input {...field("email")} type="email" autoComplete="email" /></label>
        <label className="field">
          Password
          <input
            {...field("password")} type="password" minLength={8} maxLength={128}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
          />
          {mode === "signup" && <span className="hint">At least 8 characters.</span>}
        </label>
        {mode === "signup" && <ProfileFields value={profile} onChange={setProfile} />}
        {error && <p className="error" role="alert">{error}</p>}
        <button className="button secondary" disabled={busy}>{mode === "login" ? "Log in" : "Create account"}</button>
        <button
          type="button" className="link"
          onClick={() => { setMode(mode === "login" ? "signup" : "login"); setError(""); }}
        >
          {mode === "login" ? "New here? Create an account" : "Have an account? Log in"}
        </button>
      </form>
    </main>
  );
}
