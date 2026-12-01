import { useState } from "react";
import { api } from "./api";
import { Button, Dialog, Tag } from "./components";
interface Source {
  source_id: string;
  supplied_record: string;
  access_status: string;
  doi: string | null;
  url: string | null;
  limitations: string;
  reading_coverage: string[];
  study_cohort_id: string;
  effect: unknown;
  contradictory_findings: string | null;
}
export default function Evidence() {
  const [rows, setRows] = useState<Source[] | null>(null),
    [error, setError] = useState("");
  return (
    <>
      <Button
        secondary
        onClick={async () => {
          try {
            const r = await api<{ items: Source[] }>("/product/evidence");
            setRows(r.items);
          } catch (e) {
            setError((e as Error).message);
          }
        }}
      >
        Evidence inventory
      </Button>
      {error && <p role="alert">{error}</p>}
      {rows && (
        <Dialog title="Evidence and its limits" close={() => setRows(null)}>
          <p className="notice">
            67 screened records are an inventory, not 67 fully reviewed papers.
            Published findings do not establish an effect in this patient. No
            clinical rule is automatically activated.
          </p>
          {rows.map((r) => (
            <details key={r.source_id}>
              <summary>
                {r.source_id} ·{" "}
                {r.supplied_record.split(". ").slice(0, 2).join(". ")}
              </summary>
              <p>{r.supplied_record}</p>
              <Tag>{r.access_status.replaceAll("_", " ")}</Tag>
              <p>Study dependency cluster: {r.study_cohort_id}</p>
              <p>{r.limitations}</p>
              {r.contradictory_findings && (
                <p>
                  Counterevidence / qualifications: {r.contradictory_findings}
                </p>
              )}
              {r.reading_coverage.length > 0 && (
                <p>Reading coverage: {r.reading_coverage.join("; ")}</p>
              )}
              {r.effect !== null && (
                <p>
                  Published study estimates, not BetterHealth performance:{" "}
                  {JSON.stringify(r.effect)}
                </p>
              )}
              {r.url && (
                <a href={r.url} target="_blank" rel="noopener noreferrer">
                  Open primary source {r.doi || r.source_id}
                </a>
              )}
            </details>
          ))}
        </Dialog>
      )}
    </>
  );
}
