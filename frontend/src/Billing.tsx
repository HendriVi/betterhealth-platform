import { useEffect, useState } from "react";
import { api, date, number } from "./api";
import { Button, Dialog, Empty, Field, Form, Panel, Tag } from "./components";
import type { Data, Offer, Order } from "./types";
export default function Billing({
  pid,
  data,
  saved,
}: {
  pid: string;
  data: Data;
  saved: () => void;
}) {
  const [weekly, setWeekly] = useState<Record<
    string,
    Record<string, number | null>
  > | null>(null);
  const [offers, setOffers] = useState<Offer[]>([]),
    [provider, setProvider] = useState("local_sandbox"),
    [offer, setOffer] = useState<Offer | null>(null),
    [checkout, setCheckout] = useState(""),
    [order, setOrder] = useState<Order | null>(null),
    [message, setMessage] = useState("");
  useEffect(() => {
    api<{ items: Offer[]; provider?: string }>("/commerce/catalog")
      .then((r) => {
        setOffers(r.items);
        setProvider(r.provider || "local_sandbox");
      })
      .catch((e) => setMessage(e.message));
  }, []);
  return (
    <>
      <Panel
        title="Membership and optional services"
        aside={<Tag>Payment sandbox</Tag>}
      >
        <div className="record-row">
          <div>
            <h3>
              {data.access.premium
                ? "Premium included / active"
                : "Basic access"}
            </h3>
            <p>
              Food, lifestyle and medication diaries, your records and safety
              information remain available.
            </p>
          </div>
          <Tag>{data.access.premium ? "Premium" : "Basic"}</Tag>
        </div>
        {data.access.items.map((e) => (
          <div className="record-row" key={e.id}>
            <span>
              {e.source.replaceAll("_", " ")} · until {date(e.ends_at)} ·{" "}
              {e.status}
            </span>
            {e.source === "subscription" && e.status === "active" && (
              <button
                className="text-button"
                onClick={async () => {
                  await api(
                    "/commerce/entitlements/" + e.id + "/cancel",
                    "POST",
                  );
                  saved();
                }}
              >
                Cancel renewal
              </button>
            )}
            {e.checkout_id && e.status !== "refunded" && (
              <button
                className="text-button"
                onClick={async () => {
                  await api(
                    "/commerce/checkouts/" + e.checkout_id + "/refund",
                    "POST",
                    { reference: "User requested local sandbox refund" },
                  );
                  saved();
                }}
              >
                Sandbox refund
              </button>
            )}
          </div>
        ))}
        <div className="offer-list">
          {offers
            .filter((o) => o.kind !== "subscription" || !data.access.premium)
            .map((o) => (
              <div className="record-row" key={o.id}>
                <div>
                  <h3>{o.name}</h3>
                  <p>
                    {o.kind === "subscription"
                      ? "Optional non-diagnostic nutrition summaries"
                      : "Demonstration request; suitability review and partner contract required"}
                  </p>
                </div>
                <span>
                  CHF {(o.price_centimes / 100).toFixed(2)}
                  {o.kind === "subscription" ? "/month" : ""}
                </span>
                <Button
                  secondary
                  onClick={() => {
                    setOffer(o);
                    setCheckout("");
                    setOrder(null);
                  }}
                >
                  {o.kind === "subscription"
                    ? "Explore Premium"
                    : "Request review"}
                </Button>
              </div>
            ))}
        </div>
        <p className="fine">
          Illustrative business assumptions, not confirmed service prices. No
          real payment, diagnostic order or partner transmission occurs.
        </p>
        {message && <p role="status">{message}</p>}
      </Panel>
      {data.access.premium && (
        <Panel title="Premium nutrition summaries">
          <p>
            Daily totals from your logged meals only. No unlogged intake or
            missing nutrients are inferred.
          </p>
          <Button
            secondary
            onClick={async () => {
              try {
                const result = await api<{
                  days: Record<string, Record<string, number | null>>;
                }>(`/product/patients/${pid}/weekly-nutrition`);
                setWeekly(result.days);
              } catch (e) {
                setMessage((e as Error).message);
              }
            }}
          >
            Load logged nutrient totals
          </Button>
          {weekly && (
            <div
              className="table-scroll"
              tabIndex={0}
              role="region"
              aria-label="Nutrition totals scroll area"
            >
              <table>
                <caption className="sr-only">Logged nutrition totals</caption>
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Energy (kcal)</th>
                    <th>Protein (g)</th>
                    <th>Carbohydrate (g)</th>
                    <th>Fiber (g)</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(weekly).map(([day, values]) => (
                    <tr key={day}>
                      <th scope="row">{day}</th>
                      {["energy", "protein", "carbohydrate", "fiber"].map(
                        (code) => (
                          <td key={code}>{number(values[code])}</td>
                        ),
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      )}
      <Panel title="Diagnostic requests">
        {data.orders.length ? (
          data.orders.map((o) => (
            <div className="record-row" key={o.id}>
              <span>
                {offers.find((f) => f.id === o.offer_id)?.name ||
                  "Diagnostic request"}
              </span>
              <Tag>{o.state}</Tag>
              {o.state === "authorized" && (
                <Button
                  secondary
                  onClick={() => {
                    setOrder(o);
                    setOffer(offers.find((f) => f.id === o.offer_id) || null);
                    setCheckout("");
                  }}
                >
                  Review price / coverage
                </Button>
              )}
            </div>
          ))
        ) : (
          <Empty>
            No diagnostic requests. You can import outside results through your
            clinician without purchasing a test.
          </Empty>
        )}
      </Panel>
      {offer && (
        <Dialog title={offer.name} close={() => setOffer(null)}>
          <p className="notice">
            Sandbox only. No charge or real medical order occurs.
          </p>
          {offer.kind !== "subscription" && !order ? (
            <Form
              label="Request clinician suitability review"
              onSave={async (f) => {
                await api("/commerce/patients/" + pid + "/orders", "POST", {
                  offer_id: offer.id,
                  question: f.get("question"),
                });
                setOffer(null);
                saved();
              }}
            >
              <Field label="What question should this assessment address?">
                <textarea name="question" minLength={10} required />
              </Field>
            </Form>
          ) : checkout ? (
            <>
              <p>
                Pending checkout · CHF {(offer.price_centimes / 100).toFixed(2)}
                . Contains an opaque transaction ID only.
              </p>
              <Button
                onClick={async () => {
                  if (provider === "stripe_test") {
                    try {
                      const r = await api<{ url: string }>(
                        "/payments/checkouts/" + checkout + "/session",
                        "POST",
                      );
                      location.assign(r.url);
                    } catch (e) {
                      setMessage((e as Error).message);
                    }
                    return;
                  }
                  await api(
                    "/commerce/checkouts/" + checkout + "/sandbox-confirm",
                    "POST",
                  );
                  setOffer(null);
                  saved();
                }}
              >
                {provider === "stripe_test"
                  ? "Continue to Stripe test checkout"
                  : "Confirm sandbox payment"}
              </Button>
            </>
          ) : (
            <Form
              label="Continue in sandbox"
              onSave={async () => {
                const r = await api<{ id?: string; covered?: boolean }>(
                  "/commerce/patients/" + pid + "/checkouts",
                  "POST",
                  {
                    offer_id: offer.id,
                    price_confirmed: true,
                    idempotency_key: crypto.randomUUID(),
                    ...(order ? { order_id: order.id } : {}),
                  },
                );
                if (r.covered) {
                  setMessage(
                    "Covered by your clinical package. No subscription or duplicate payment was created.",
                  );
                  setOffer(null);
                  saved();
                } else setCheckout(r.id || "");
              }}
            >
              <p>
                CHF {(offer.price_centimes / 100).toFixed(2)}{" "}
                {offer.kind === "subscription"
                  ? "per 30-day sandbox period. Cancellation keeps access until the end of that period."
                  : "for this illustrative service. Actual collection and laboratory arrangements are not connected."}
              </p>
              <label className="check">
                <input type="checkbox" required /> I confirm the displayed
                illustrative price and sandbox conditions.
              </label>
            </Form>
          )}
        </Dialog>
      )}
    </>
  );
}
