import { useState } from "react";
import { api, session } from "../api.js";

export default function AuthScreen({ onSignedIn }) {
  const [mode, setMode] = useState("register"); // "register" | "login"
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function authenticate() {
    setError("");
    setBusy(true);
    try {
      const call = mode === "register" ? api.register : api.login;
      const { access_token } = await call(email.trim(), password);
      session.save(access_token);
      onSignedIn(await api.me());
    } catch {
      setError(
        mode === "register"
          ? "We couldn't create your account. Check your details or try signing in."
          : "We couldn't sign you in. Check your details and try again."
      );
    } finally {
      setBusy(false);
    }
  }

  function submit(event) {
    event.preventDefault();
    authenticate();
  }

  const registering = mode === "register";
  return (
    <main className="auth">
      <form className="auth-card" onSubmit={submit}>
        <h1>Ask your documents</h1>
        <p className="auth-lead">
          Upload PDFs, Word files or text, then get answers with the exact pages they came from.
        </p>

        <label>
          Email
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
            required
          />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={registering ? "new-password" : "current-password"}
            minLength={8}
            required
          />
          {registering && <span className="hint">At least 8 characters.</span>}
        </label>

        {error && (
          <div className="inline-notice auth-error" role="alert">
            <p>{error}</p>
            <button type="button" className="notice-retry" onClick={authenticate} disabled={busy}>
              Retry
            </button>
          </div>
        )}

        <button className="btn btn-primary btn-block" disabled={busy}>
          {busy ? "Please wait" : registering ? "Create account" : "Sign in"}
        </button>

        <p className="auth-switch">
          {registering ? "Already have an account?" : "New here?"}{" "}
          <button
            type="button"
            className="link"
            onClick={() => {
              setMode(registering ? "login" : "register");
              setError("");
            }}
          >
            {registering ? "Sign in" : "Create an account"}
          </button>
        </p>
      </form>
    </main>
  );
}
