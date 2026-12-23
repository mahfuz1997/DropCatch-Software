import { useData } from "@/lib/api";
import { usd } from "@/lib/util";

/** Before a purchase: what it costs now and every year after, and nearly the same names you already have. */
export function Quote({ domain, registrar }: { domain: string; registrar: string }) {
  const { data: q, isFetching } = useData(`/api/quote/${domain}?registrar=${encodeURIComponent(registrar)}`), m = (v?: number | null) => (v == null ? "–" : q.currency && q.currency !== "USD" ? `${v} ${q.currency}` : `$${v.toFixed(2)}`);
  if (!q) return <span className="mt-4 block min-h-19 rounded-2xl border border-line px-4 py-3 text-ink-3">Reading the price…</span>;
  return (
    <span className="mt-4 block min-h-19 space-y-1.5 rounded-2xl border border-line px-4 py-3" aria-busy={isFetching}>
      <span className="flex justify-between gap-4"><span>First year</span><b className="num font-semibold text-ink">{q.price == null ? "Not told" : `${q.price_guess ? "about " : ""}${m(q.price)}`}</b></span>
      <span className="flex justify-between gap-4"><span>Every year after</span><b className="num font-semibold text-ink">{q.renewal == null ? "Not told" : q.renewal_usual ? `usually ${usd(q.renewal)}` : m(q.renewal)}</b></span>
      {q.available === false && <span className="block text-warn">{q.label} says it isn't available now.</span>}
      {q.message && q.price == null && <span className="block text-ink-3">{q.message}</span>}
      {q.warning && <span className="block text-warn">{q.warning}.</span>}
      {q.twins.map((t: any) => <span key={t.domain} className="block text-warn">Nearly the same as {t.domain}: {t.how}, {t.state}.</span>)}
    </span>);
}
