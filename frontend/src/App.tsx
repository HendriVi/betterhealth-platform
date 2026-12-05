import { useCallback, useEffect, useState } from "react";
import Auth from "./Auth";
import InstallApp, { NetworkStatus } from "./InstallApp";
import Client from "./Client";
import Clinical from "./Clinical";
import Care, { AccountSecurity } from "./Care";
import { api, init } from "./api";
import { Brand, NavIcon, Button, Empty, Form, Panel, Tag } from "./components";
import {
  DiaryEditor,
  IntakeEditor,
  MealEditor,
  MedicationEditor,
} from "./Editors";
import type {
  Access,
  Data,
  Diary,
  Episode,
  Meal,
  MealProfile,
  Observation,
  Order,
  Row,
  Session,
  Workspace,
} from "./types";
const clientNav = ["today", "meals", "health", "plan", "progress"];
const clinicalNav = [
  "patients",
  "overview",
  "timeline",
  "nutrition",
  "records",
  "hypotheses",
  "plan",
  "treatments",
  "care",
];
const en: Record<string, string> = {
  today: "Today",
  meals: "Meals",
  health: "Health",
  plan: "Plan",
  progress: "Progress",
  settings: "Settings",
  patients: "Patients",
  overview: "Overview",
  timeline: "Timeline",
  nutrition: "Nutrition & CGM",
  records: "Clinical records",
  hypotheses: "Hypotheses",
  treatments: "Treatments",
  care: "Care operations",
};
const de: Record<string, string> = {
  today: "Heute",
  meals: "Mahlzeiten",
  health: "Gesundheit",
  plan: "Plan",
  progress: "Verlauf",
  settings: "Einstellungen",
  patients: "Patienten",
  overview: "Übersicht",
  timeline: "Zeitachse",
  nutrition: "Ernährung & CGM",
  records: "Befunde",
  hypotheses: "Hypothesen",
  treatments: "Behandlungen",
  care: "Betreuung",
};
function route() {
  return location.pathname.split("/")[2] || "";
}
async function load(pid: string): Promise<Data> {
  const params = "?patient_id=" + pid;
  const [episodes, diary, consents, access, orders] = await Promise.all([
    api<{ items: Episode[] }>(`/product/patients/${pid}/episodes`),
    api<{ items: Diary[] }>(`/product/patients/${pid}/diary`),
    api<{ items: Row[] }>("/consents" + params),
    api<Access>(`/commerce/patients/${pid}/entitlements`),
    api<{ items: Order[] }>(`/commerce/patients/${pid}/orders`),
  ]);
  const active = consents.items
    .filter((r) => r.kind === "data_processing")
    .at(-1)?.granted;
  const base = {
    episodes: episodes.items,
    diary: diary.items,
    consents: consents.items,
    access,
    orders: orders.items,
  };
  if (!active)
    return {
      ...base,
      workspace: null,
      meals: { items: [], groups: {} },
      labs: [],
      medications: [],
      assessments: [],
      progress: {},
    };
  const [workspace, meals, labs, medications, assessments, progress] =
    await Promise.all([
      api<Workspace>(`/frontend/patients/${pid}/workspace`),
      api<MealProfile>(`/product/patients/${pid}/meal-profile`),
      api<{ items: Observation[] }>("/biomarkers" + params),
      api<{ items: Row[] }>("/medications" + params),
      api<{ items: Row[] }>("/assessments" + params),
      api<{ series: Record<string, Observation[]> }>(
        `/product/patients/${pid}/progress`,
      ),
    ]);
  return {
    ...base,
    workspace,
    meals,
    labs: labs.items,
    medications: medications.items,
    assessments: assessments.items,
    progress: progress.series,
  };
}
export default function App() {
  const [session, setSession] = useState<Session | null>(null),
    [sandbox, setSandbox] = useState(false),
    [initializing, setInitializing] = useState(true),
    [pid, setPid] = useState(""),
    [page, setPage] = useState(route()),
    [data, setData] = useState<Data | null>(null),
    [loading, setLoading] = useState(false),
    [error, setError] = useState(""),
    [revision, setRevision] = useState(0),
    [editor, setEditor] = useState(""),
    [meal, setMeal] = useState<Meal | undefined>(),
    [locale, setLocale] = useState(localStorage.getItem("bh_locale") || "en");
  const clinical =
    session?.user.role === "clinician" || session?.user.role === "dietitian";
  const nav = clinical ? clinicalNav : clientNav;
  const labels = locale === "de" ? de : en;
  const changeLocale = () => {
    const next = locale === "en" ? "de" : "en";
    setLocale(next);
    localStorage.setItem("bh_locale", next);
  };
  const patient = session?.patients.find((p) => p.id === pid);
  const bootstrap = useCallback(async () => {
    setInitializing(true);
    setError("");
    try {
      const config = await init();
      setSandbox(config.sandbox);
      const result = await api<Session>("/product/session");
      setSession(result);
      setPid((previous) =>
        result.patients.some((p) => p.id === previous)
          ? previous
          : result.patients[0]?.id || "",
      );
      setPage(
        (p) => p || (result.user.role === "patient" ? "today" : "patients"),
      );
    } catch (e) {
      setSession(null);
      if (
        !(e as Error).message.includes("Sign in") &&
        !(e as Error).message.includes("session")
      )
        setError((e as Error).message);
    } finally {
      setInitializing(false);
    }
  }, []);
  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);
  useEffect(() => {
    const back = () => setPage(route());
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [page, pid]);
  useEffect(() => {
    let active = true;
    if (!pid) return;
    setLoading(true);
    setError("");
    load(pid)
      .then((d) => {
        if (active) setData(d);
      })
      .catch((e) => {
        if (active) setError(e.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [pid, revision]);
  const navigate = (p: string) => {
    setPage(p);
    history.pushState({}, "", `/${clinical ? "clinician" : "client"}/${p}`);
    setEditor("");
  };
  const saved = () => {
    setEditor("");
    setRevision((v) => v + 1);
  };
  const open = (kind: string, m?: Meal) => {
    setMeal(m);
    setEditor(kind);
  };
  if (initializing)
    return (
      <div className="initializing">
        <Brand />
        <p role="status">Opening your workspace…</p>
      </div>
    );
  if (!session)
    return (
      <>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <NetworkStatus locale={locale} />
        <Auth
          sandbox={sandbox}
          onLogin={() => void bootstrap()}
          locale={locale}
          changeLocale={changeLocale}
        />
      </>
    );
  return (
    <div className={"app-shell " + (clinical ? "clinical-shell" : "")}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className="sidebar">
        <Brand />
        <div className="workspace-label">
          {clinical ? "CLINICAL WORKSPACE" : "YOUR CARE WORKSPACE"}
        </div>
        <nav
          aria-label={clinical ? "Clinical navigation" : "Client navigation"}
        >
          {nav.map((n, i) => (
            <button
              key={n}
              className={page === n ? "active" : ""}
              aria-current={page === n ? "page" : undefined}
              onClick={() => navigate(n)}
            >
              <span className="nav-icon" aria-hidden="true">
                <NavIcon index={i} />
              </span>
              {labels[n]}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <button
            className={page === "settings" ? "active" : ""}
            onClick={() => navigate("settings")}
          >
            {labels.settings}
          </button>
          <span className="care-contact">
            Your clinical team
            <br />
            <small>Aarau · Switzerland</small>
          </span>
          <p className="fine">Not continuously monitored</p>
        </div>
      </aside>
      <div className="app-body">
        <NetworkStatus locale={locale} />
        <header className="topbar">
          <div className="mobile-brand">
            <Brand />
          </div>
          <span className="context-label">
            {clinical
              ? "Clinical care · authorized records"
              : "Your care, connected"}
          </span>
          <div className="topbar-tools">
            <InstallApp locale={locale} />
            <Tag>
              {patient?.synthetic
                ? "Synthetic demo"
                : "Release review required"}
            </Tag>
            <button
              className="text-button"
              onClick={() => navigate("settings")}
            >
              Settings
            </button>
            <button
              className="text-button"
              aria-label="Change interface language"
              onClick={changeLocale}
            >
              {locale === "en" ? "EN / DE" : "DE / EN"}
            </button>
            <button
              className="text-button"
              onClick={async () => {
                try {
                  await api("/auth/browser/logout", "POST");
                } finally {
                  setSession(null);
                  setData(null);
                  history.replaceState({}, "", "/login");
                  setPage("");
                }
              }}
            >
              Sign out
            </button>
          </div>
        </header>
        <main id="main" tabIndex={-1}>
          <div className="page-heading">
            <div>
              <p className="eyebrow">
                {new Date()
                  .toLocaleDateString("en-CH", {
                    weekday: "long",
                    day: "numeric",
                    month: "long",
                  })
                  .toUpperCase()}
              </p>
              <h1>
                {
                  labels[
                    nav.includes(page) || page === "settings" ? page : nav[0]
                  ]
                }
              </h1>
            </div>
            {clinical && session.patients.length > 0 && (
              <label className="patient-select">
                Patient
                <select
                  aria-label="Selected patient"
                  value={pid}
                  onChange={(e) => {
                    setData(null);
                    setPid(e.target.value);
                    setEditor("");
                  }}
                >
                  {session.patients.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.label}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          {error && (
            <div className="error" role="alert">
              <p>{error}</p>
              <Button secondary onClick={() => setRevision((v) => v + 1)}>
                Retry
              </Button>
            </div>
          )}
          {loading && (
            <p role="status" className="loading">
              Updating records…
            </p>
          )}
          {!patient ? (
            <Empty>
              No patient account is linked. Contact your clinical service.
            </Empty>
          ) : !data ? (
            <div className="loading-panel" aria-label="Loading patient records">
              <span />
              <span />
              <span />
            </div>
          ) : (
            <>
              {data.workspace?.safety_review_required && (
                <p className="notice" role="status">
                  A questionnaire response needs clinical follow-up. Please
                  contact your clinical service through your agreed care
                  channel. This app is not continuously monitored; for immediate
                  danger, contact local emergency services.
                </p>
              )}
              {!data.workspace && page !== "settings" ? (
                <Panel title="Your consent, your choice">
                  <p>
                    Care data processing consent is needed before we can display
                    your assessment workspace. Research consent is optional and
                    separate.
                  </p>
                  <Form
                    label="Save data-processing consent"
                    onSave={async (f) => {
                      await api("/consents?patient_id=" + pid, "POST", {
                        kind: "data_processing",
                        granted: f.get("consent") === "on",
                        version: "phase4-v1",
                      });
                      saved();
                    }}
                  >
                    <label className="check">
                      <input type="checkbox" name="consent" required /> I
                      consent to processing my demonstration care data.
                    </label>
                  </Form>
                  <button
                    className="text-button"
                    onClick={() => navigate("settings")}
                  >
                    My records and consent settings
                  </button>
                </Panel>
              ) : clinical && page === "care" ? (
                <Care pid={pid} clinical saved={saved} />
              ) : clinical && page !== "settings" ? (
                <Clinical
                  page={clinicalNav.includes(page) ? page : "patients"}
                  data={data}
                  patient={patient}
                  patients={session.patients}
                  select={(id) => {
                    setData(null);
                    setPid(id);
                    setRevision((v) => v + 1);
                    navigate("overview");
                  }}
                  saved={saved}
                  open={open}
                />
              ) : (
                <Client
                  page={
                    clientNav.includes(page) || page === "settings"
                      ? page
                      : "today"
                  }
                  data={data}
                  patient={patient}
                  navigate={navigate}
                  open={open}
                  saved={saved}
                />
              )}
              {!clinical && ["plan", "progress", "settings"].includes(page) && (
                <Care pid={pid} pilotOnly={page === "progress"} />
              )}
              {page === "settings" && <AccountSecurity />}
            </>
          )}
        </main>
        <footer className="app-footer">
          <span>BetterHealth · Precision brain health</span>
          <span>
            Descriptive care workspace · no autonomous treatment selection
          </span>
        </footer>
      </div>
      <nav className="mobile-nav" aria-label="Mobile navigation">
        {nav.map((n) => (
          <button
            key={n}
            onClick={() => navigate(n)}
            aria-current={page === n ? "page" : undefined}
          >
            {labels[n]}
          </button>
        ))}
      </nav>
      {patient &&
        editor &&
        (editor === "meal" ? (
          <MealEditor
            pid={pid}
            initial={meal}
            close={() => setEditor("")}
            saved={saved}
          />
        ) : editor === "intake" ? (
          <IntakeEditor pid={pid} close={() => setEditor("")} saved={saved} />
        ) : editor === "medication" ? (
          <MedicationEditor
            pid={pid}
            close={() => setEditor("")}
            saved={saved}
          />
        ) : (
          <DiaryEditor
            kind={editor}
            pid={pid}
            close={() => setEditor("")}
            saved={saved}
          />
        ))}
    </div>
  );
}
