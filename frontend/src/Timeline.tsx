import { useEffect, useState } from "react";
import { api, date, number } from "./api";
import { Empty, Panel, Tag } from "./components";
import type { Row } from "./types";
export default function Timeline({ pid }: { pid: string }) {
  const [kind, setKind] = useState("all"),
    [rows, setRows] = useState<{ at: string; type: string; record: Row }[]>([]),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    setLoading(true);
    api<{ items: typeof rows }>(
      `/product/patients/${pid}/timeline?kind=${kind}`,
    )
      .then((r) => {
        if (active) setRows(r.items);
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
  }, [pid, kind]);
  return (
    <Panel
      title="Longitudinal record"
      aside={
        <label className="patient-select">
          Filter
          <select
            value={kind}
            aria-label="Timeline filter"
            onChange={(e) => setKind(e.target.value)}
          >
            {[
              "all",
              "meal",
              "medication",
              "glucose",
              "biomarkers",
              "sleep",
              "activity",
              "psychometrics",
              "assessment",
              "treatment",
              "plan",
              "diary",
              "appointment",
              "pilot",
            ].map((k) => (
              <option key={k} value={k}>
                {k}
              </option>
            ))}
          </select>
        </label>
      }
    >
      <p className="fine">
        Latest 100 matching records. Units, source and timestamps are retained;
        timing does not establish causation.
      </p>
      {loading && <p role="status">Loading timeline…</p>}
      {error && <p role="alert">{error}</p>}
      {!loading && !rows.length && <Empty>No records match this filter.</Empty>}
      <div className="timeline">
        {rows.map((r) => (
          <div className="timeline-row" key={r.record.id}>
            <time>{date(r.at)}</time>
            <Tag>{r.type}</Tag>
            <div>
              {String(
                r.record.code ||
                  r.record.name ||
                  r.record.kind ||
                  r.record.instrument ||
                  r.type,
              )}
              <small>
                {String(r.record.source || "Documented clinical record")}
              </small>
            </div>
            {r.record.value !== undefined && (
              <strong>
                {number(r.record.value)} {String(r.record.unit)}
              </strong>
            )}
          </div>
        ))}
      </div>
    </Panel>
  );
}
