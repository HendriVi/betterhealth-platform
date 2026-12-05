import {
  useEffect,
  useRef,
  useState,
  useId,
  cloneElement,
  isValidElement,
  type ReactElement,
  type ReactNode,
  type FormEvent,
} from "react";
import { date, number } from "./api";
export function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark" aria-hidden="true">
        b.
      </span>
      <span>
        BetterHealth<small>PRECISION BRAIN HEALTH</small>
      </span>
    </div>
  );
}
export function Button({
  children,
  onClick,
  secondary = false,
  type = "button",
  disabled = false,
}: {
  children: ReactNode;
  onClick?: () => void;
  secondary?: boolean;
  type?: "button" | "submit";
  disabled?: boolean;
}) {
  return (
    <button
      type={type}
      className={secondary ? "button secondary" : "button"}
      onClick={onClick}
      disabled={disabled}
    >
      {children}
    </button>
  );
}
export function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: ReactNode;
  hint?: string;
}) {
  const id = useId();
  const control = isValidElement(children)
    ? cloneElement(
        children as ReactElement<{ id: string; "aria-describedby"?: string }>,
        { id, "aria-describedby": hint ? id + "-hint" : undefined },
      )
    : children;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {control}
      {hint && <small id={id + "-hint"}>{hint}</small>}
    </div>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}
export function Tag({ children }: { children: ReactNode }) {
  return <span className="tag">{children}</span>;
}
export function Panel({
  title,
  children,
  aside,
}: {
  title: string;
  children: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <section className="panel">
      <div className="section-heading">
        <h2>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}
export function Dialog({
  title,
  children,
  close,
  language,
  closeLabel = "Close dialog",
}: {
  title: string;
  children: ReactNode;
  close: () => void;
  language?: string;
  closeLabel?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    d?.showModal();
    return () => d?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      lang={language}
      aria-labelledby="dialog-title"
      onCancel={close}
    >
      <header>
        <h2 id="dialog-title">{title}</h2>
        <button className="icon-button" onClick={close} aria-label={closeLabel}>
          ×
        </button>
      </header>
      {children}
    </dialog>
  );
}
export function Form({
  children,
  onSave,
  label = "Save record",
}: {
  children: ReactNode;
  onSave: (form: FormData) => Promise<void>;
  label?: string;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <form
      onSubmit={async (e: FormEvent<HTMLFormElement>) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        setBusy(true);
        setError("");
        try {
          await onSave(form);
        } catch (err) {
          setError((err as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      {children}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="form-actions">
        <Button type="submit" disabled={busy}>
          {busy ? "Saving…" : label}
        </Button>
      </div>
    </form>
  );
}
export function SignalChart({
  points,
  label,
  unit = "mmol/L",
}: {
  points: [string, number][];
  label: string;
  unit?: string;
}) {
  const valid = points.filter((p) => Number.isFinite(p[1]));
  const [table, setTable] = useState(false);
  if (valid.length < 2)
    return (
      <Empty>
        Not enough measurements for a trend. Missing values remain missing.
      </Empty>
    );
  const sorted = [...valid].sort((a, b) => a[0].localeCompare(b[0]));
  const lo = Math.min(...sorted.map((p) => p[1])),
    hi = Math.max(...sorted.map((p) => p[1]));
  const start = Date.parse(sorted[0][0]),
    end = Date.parse(sorted.at(-1)![0]);
  const range = Math.max(hi - lo, 0.1);
  const segments: string[][] = [[]];
  sorted.forEach((p, i) => {
    if (
      i &&
      Date.parse(p[0]) - Date.parse(sorted[i - 1][0]) >
        (unit === "mmol/L" ? 15 * 60000 : 36 * 3600000)
    )
      segments.push([]);
    segments
      .at(-1)!
      .push(
        `${24 + ((Date.parse(p[0]) - start) / Math.max(end - start, 1)) * 552},${142 - ((p[1] - lo) / range) * 116}`,
      );
  });
  return (
    <div className="chart">
      <svg
        viewBox="0 0 600 180"
        role="img"
        aria-label={`${label}. ${sorted.length} observations in ${unit}. Range ${number(lo)} to ${number(hi)}. Data table available below.`}
      >
        <line x1="24" y1="142" x2="576" y2="142" className="chart-grid" />
        <line x1="24" y1="26" x2="576" y2="26" className="chart-grid" />
        {segments.map((s, i) => (
          <polyline key={i} points={s.join(" ")} className="chart-line" />
        ))}
        <text x="24" y="170">
          {date(sorted[0][0])}
        </text>
        <text x="576" y="170" textAnchor="end">
          {date(sorted.at(-1)![0])}
        </text>
      </svg>
      <div className="chart-caption">
        <span>
          {number(lo)}–{number(hi)} {unit} · measured
        </span>
        <button
          className="text-button"
          onClick={() => setTable(!table)}
          aria-expanded={table}
        >
          {" "}
          {table ? "Hide" : "Show"} data table
        </button>
      </div>
      {table && (
        <div
          className="table-scroll"
          tabIndex={0}
          role="region"
          aria-label="Chart data scroll area"
        >
          <table>
            <caption className="sr-only">{label}</caption>
            <thead>
              <tr>
                <th>Date and time</th>
                <th>{unit}</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((p, i) => (
                <tr key={i}>
                  <td>{new Date(p[0]).toLocaleString("en-CH")}</td>
                  <td>{number(p[1], 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function NavIcon({ index }: { index: number }) {
  const paths = [
    "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 7v5l3 2",
    "M5 3v7M8 3v7M5 7h3M6.5 10v11M17 3c-3 5-3 8 0 8V3M17 11v10",
    "M9 3h6v6h6v6h-6v6H9v-6H3V9h6V3",
    "M8 4H5v17h14V4h-3M8 3h8v4H8V3M8 12h8M8 16h6",
    "M4 20V4M4 20h17M7 16l5-6 4 2 4-7",
  ];
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[index % paths.length]} />
    </svg>
  );
}
export function ArrowIcon() {
  return (
    <svg
      width="15"
      height="15"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      aria-hidden="true"
    >
      <path d="M5 19 19 5M5 5h14v14" />
    </svg>
  );
}
