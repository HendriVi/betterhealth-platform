import { useState } from "react";
import { api } from "./api";
import { Brand, ArrowIcon, Button, Field, Form, Tag } from "./components";
import { AccountSecurity } from "./Care";
import InstallApp from "./InstallApp";
const demoPassword =
  (import.meta as unknown as { env?: Record<string, string | undefined> }).env
    ?.VITE_DEV_DEMO_PASSWORD ?? "";
export default function Auth({
  onLogin,
  sandbox,
  locale,
  changeLocale,
}: {
  onLogin: () => void;
  sandbox: boolean;
  locale: string;
  changeLocale: () => void;
}) {
  const fragment = new URLSearchParams(location.hash.slice(1));
  const [mode, setMode] = useState(
      fragment.get("purpose") === "verify"
        ? "verify"
        : fragment.get("purpose") === "reset"
          ? "recovery"
          : "login",
    ),
    [token, setToken] = useState(fragment.get("token") || ""),
    [email, setEmail] = useState(""),
    [message, setMessage] = useState(""),
    [demoBusy, setDemoBusy] = useState(false);
  const demo = async (clinical: boolean, followup = false) => {
    if (!demoPassword) {
      setMessage(
        "Synthetic demonstration sign-in is unavailable in this build. Use your account invitation to sign in.",
      );
      return;
    }
    setDemoBusy(true);
    setMessage("");
    try {
      const result = await api<{ mfa_setup_required: boolean }>(
        "/auth/browser/login",
        "POST",
        {
          email: clinical
            ? "synthetic-clinician@example.com"
            : followup
              ? "synthetic-patient-02@example.com"
              : "synthetic-patient-01@example.com",
          password: demoPassword,
        },
      );
      if (result.mfa_setup_required) setMode("mfa");
      else onLogin();
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setDemoBusy(false);
    }
  };
  return (
    <div className="auth-page">
      <header>
        <Brand />
        <Tag>
          {sandbox ? "Synthetic development demo" : "Private care workspace"}
        </Tag>
        <div className="auth-app-tools">
          <InstallApp locale={locale} />
          <button
            className="text-button"
            aria-label="Change interface language"
            onClick={changeLocale}
          >
            {locale === "de" ? "DE / EN" : "EN / DE"}
          </button>
        </div>
      </header>
      <main className="auth-grid">
        <section className="auth-story">
          <p className="eyebrow">AARAU · SWITZERLAND</p>
          <h1>
            Your care,
            <br />
            connected.
          </h1>
          <p>
            A clear view of your nutrition, daily rhythm and progress. Together
            with your clinical team.
          </p>
          <div className="auth-principles">
            <span>
              01 <b>Understand your baseline</b>
            </span>
            <span>
              02 <b>Follow a reviewed plan</b>
            </span>
            <span>
              03 <b>See what changes</b>
            </span>
          </div>
          <p className="fine">
            {sandbox ? "Demonstration with fictional accounts. " : ""}Research
            predictions are not part of your care plan.
          </p>
        </section>
        <section className="auth-form">
          <p className="eyebrow">BETTERHEALTH ACCOUNT</p>
          <h2>
            {mode === "login"
              ? "Welcome back"
              : mode === "register"
                ? "Create your account"
                : mode === "verify"
                  ? "Verify your email"
                  : mode === "invite"
                    ? "Accept invitation"
                    : "Account recovery"}
          </h2>
          <p>
            {mode === "login"
              ? "Sign in to your personal care workspace."
              : "Development sandbox · no real patient enrollment."}
          </p>
          {mode === "mfa" ? (
            <AccountSecurity completed={onLogin} />
          ) : mode === "login" ? (
            <>
              <Form
                label="Sign in"
                onSave={async (f) => {
                  const result = await api<{ mfa_setup_required: boolean }>(
                    "/auth/browser/login",
                    "POST",
                    {
                      email: f.get("email"),
                      password: f.get("password"),
                      otp: f.get("otp") || null,
                    },
                  );
                  if (result.mfa_setup_required) setMode("mfa");
                  else onLogin();
                }}
              >
                <Field label="Email address">
                  <input
                    name="email"
                    type="email"
                    autoComplete="username"
                    required
                    defaultValue={email}
                  />
                </Field>
                <Field label="Password">
                  <input
                    name="password"
                    type="password"
                    autoComplete="current-password"
                    required
                  />
                </Field>
                <details>
                  <summary>Two-factor authentication</summary>
                  <Field label="Authenticator code">
                    <input
                      name="otp"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                    />
                  </Field>
                </details>
              </Form>
              <div className="auth-links">
                <button
                  className="text-button"
                  onClick={() => setMode("register")}
                >
                  Create an account
                </button>
                <button
                  className="text-button"
                  onClick={() => setMode("recovery")}
                >
                  Forgot password?
                </button>
                <button
                  className="text-button"
                  onClick={() => setMode("invite")}
                >
                  Accept invitation
                </button>
              </div>
              {sandbox && (
                <div className="demo-login">
                  <span className="eyebrow">EXPLORE THE WORKING DEMO</span>
                  <Button
                    disabled={demoBusy}
                    secondary
                    onClick={() => void demo(false)}
                  >
                    Open client demo <ArrowIcon />
                  </Button>
                  <Button
                    disabled={demoBusy}
                    secondary
                    onClick={() => void demo(false, true)}
                  >
                    Open follow-up demo <ArrowIcon />
                  </Button>
                  <Button
                    disabled={demoBusy}
                    secondary
                    onClick={() => void demo(true)}
                  >
                    Open clinician demo <ArrowIcon />
                  </Button>
                </div>
              )}
            </>
          ) : mode === "register" ? (
            <Form
              label={sandbox ? "Create demo account" : "Create account"}
              onSave={async (f) => {
                const r = await api<{ development_token?: string }>(
                  "/auth/browser/register",
                  "POST",
                  {
                    email: f.get("email"),
                    password: f.get("password"),
                    label: f.get("label"),
                    age: Number(f.get("age")),
                    consent: f.get("consent") === "on",
                  },
                );
                setToken(r.development_token || "");
                setEmail(String(f.get("email")));
                setMode("verify");
              }}
            >
              <Field label="Your name">
                <input name="label" required />
              </Field>
              <Field label="Age">
                <input name="age" type="number" min="18" max="120" required />
              </Field>
              <Field label="Email address">
                <input
                  name="email"
                  type="email"
                  autoComplete="username"
                  required
                />
              </Field>
              <Field label="Password (at least 12 characters)">
                <input
                  name="password"
                  type="password"
                  minLength={12}
                  autoComplete="new-password"
                  required
                />
              </Field>
              <label className="check">
                <input type="checkbox" name="consent" required /> I consent to
                processing my demonstration care records. Research consent is
                separate and optional.
              </label>
            </Form>
          ) : mode === "verify" ? (
            <Form
              label={sandbox ? "Verify demo email" : "Verify email"}
              onSave={async (f) => {
                await api("/auth/browser/verify", "POST", {
                  token: f.get("token"),
                });
                setMessage("Email verified. You can now sign in.");
                history.replaceState({}, "", location.pathname);
                setMode("login");
              }}
            >
              <p className="notice">
                {sandbox
                  ? "Local adapter: this token stands in for email delivery. No email was sent."
                  : "Use the verification token from your requested account email. Never share verification or recovery tokens."}
              </p>
              <Field label="Verification token">
                <input
                  name="token"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  required
                />
              </Field>
            </Form>
          ) : mode === "invite" ? (
            <Form
              label="Accept invitation"
              onSave={async (f) => {
                await api("/auth/invitations/accept", "POST", {
                  token: f.get("token"),
                  password: f.get("password"),
                });
                setMessage(
                  "Invitation accepted. Sign in with the invited email.",
                );
                setMode("login");
              }}
            >
              <Field label="Invitation token">
                <input name="token" required />
              </Field>
              <Field label="New password">
                <input
                  name="password"
                  type="password"
                  minLength={12}
                  autoComplete="new-password"
                  required
                />
              </Field>
            </Form>
          ) : (
            <>
              <Form
                label="Request recovery"
                onSave={async (f) => {
                  const r = await api<{ development_token?: string }>(
                    "/auth/browser/recovery",
                    "POST",
                    { email: f.get("email") },
                  );
                  setToken(r.development_token || "");
                  setMessage(
                    "If eligible, recovery instructions are available through the configured service.",
                  );
                }}
              >
                <Field label="Email address">
                  <input name="email" type="email" required />
                </Field>
              </Form>
              {token && (
                <Form
                  label="Reset password"
                  onSave={async (f) => {
                    await api("/auth/browser/reset", "POST", {
                      token,
                      password: f.get("password"),
                    });
                    setToken("");
                    setMode("login");
                    setMessage(
                      "Password reset. Existing sessions were revoked.",
                    );
                  }}
                >
                  <p className="notice">
                    Local recovery adapter · no email sent.
                  </p>
                  <Field label="New password">
                    <input
                      name="password"
                      type="password"
                      minLength={12}
                      autoComplete="new-password"
                      required
                    />
                  </Field>
                </Form>
              )}
            </>
          )}
          {message && (
            <p role="status" className="notice">
              {message}
            </p>
          )}
          {mode !== "login" && (
            <button className="text-button" onClick={() => setMode("login")}>
              Back to sign in
            </button>
          )}
        </section>
      </main>
      <footer>
        Private by design. Clinician-reviewed care.{" "}
        <span>Not continuously monitored.</span>
      </footer>
    </div>
  );
}
