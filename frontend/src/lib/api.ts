import { keepPreviousData, QueryClient, replaceEqualDeep, useQuery } from "@tanstack/react-query";
import { useSession } from "./store";

export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 5_000, refetchOnWindowFocus: "always", placeholderData: keepPreviousData } },
});

/** What index.html asked for ahead, while this program was still being read. Each answer is used once, and only at the start. */
const early: Record<string, Promise<any>> = (window as any).early ?? {};
setTimeout(() => Object.keys(early).forEach((p) => delete early[p]), 10_000);
/** Puts those answers in place, so that the first screen comes in one go. A slow one is waited for a moment only: api() hands it over later. */
export const firstData = () => Promise.race([new Promise((done) => setTimeout(done, 80)), Promise.allSettled(Object.entries(early).map(async ([p, answer]) => {
  const got = await answer;
  if (p in early) { delete early[p]; queryClient.setQueryData([p], got); }
}))]);

/** The last answer to each question of useData, and the mark the app gave it. Asked again, the app says in one word that nothing changed:
 *  a long list then needn't be sent, read, compared and drawn again every minute. */
const known = new Map<string, { mark: string; data: any }>();
queryClient.getQueryCache().subscribe((e) => { if (e.type === "removed") known.delete(String(e.query.queryKey[0])); });

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; again?: boolean } = {}): Promise<T> {
  let r: Response;
  if (!opts.method && path in early) {
    const answer = early[path]; delete early[path];
    try { return await answer; } catch { /* asked again below, which says what is wrong */ }
  }
  const last = opts.again ? known.get(path) : undefined;
  try {
    r = await fetch(path, {
      method: opts.method || "GET",
      headers: { "Content-Type": "application/json", "X-Requested-With": "dropcatch", ...(last && { "If-None-Match": last.mark }) },
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
    });
  } catch {
    throw new Error("DropCatch isn't answering. Check that it is still running.");
  }
  if (r.status === 401 && !path.startsWith("/api/auth")) {
    useSession.getState().setUser(null);
    throw new Error("Please sign in again");
  }
  if (last && r.status === 304) return last.data;
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
  if (!r.ok) {
    const d = data?.detail ?? data;
    throw new Error(typeof d === "string" && d ? d : r.statusText);
  }
  if (!opts.again) return data;
  const kept = replaceEqualDeep(queryClient.getQueryData([path]), data) as T, mark = r.headers.get("etag"); // what is the same stays the same object
  if (mark) known.set(path, { mark, data: kept }); else known.delete(path);
  return kept;
}
/** For the store of answers behind useData. */
export const ask = <T,>(path: string) => ({ queryKey: [path], queryFn: () => api<T>(path, { again: true }), structuralSharing: false as const });

/** Live data. Polling goes on while the window is hidden or in the tray: that is on purpose. */
export function useData<T = any>(path: string | null, every?: number | ((data: T | undefined) => number | false)) {
  return useQuery<T, Error, T>({
    ...ask<T>(path!),
    enabled: path !== null,
    refetchInterval: typeof every === "function" ? (q) => every(q.state.data as T | undefined) : (every ?? false),
    refetchIntervalInBackground: true,
  });
}
export const refresh = (...paths: string[]) => Promise.all(paths.map((p) => queryClient.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith(p) })));
export const setData = (path: string, fn: (old: any) => any) => queryClient.setQueryData([path], fn);
