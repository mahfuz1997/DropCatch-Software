import { keepPreviousData, QueryClient, useQuery } from "@tanstack/react-query";
import { useSession } from "./store";

export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 5_000, refetchOnWindowFocus: "always", placeholderData: keepPreviousData } },
});

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, {
      method: opts.method || "GET",
      headers: { "Content-Type": "application/json", "X-Requested-With": "dropcatch" },
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
    });
  } catch {
    throw new Error("DropCatch isn't answering. Check that it is still running.");
  }
  if (r.status === 401 && !path.startsWith("/api/auth")) {
    useSession.getState().setUser(null);
    throw new Error("Please sign in again");
  }
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
  if (!r.ok) {
    const d = data?.detail ?? data;
    throw new Error(typeof d === "string" && d ? d : r.statusText);
  }
  return data;
}

/** Live data. Polling goes on while the window is hidden or in the tray: that is on purpose. */
export function useData<T = any>(path: string | null, every?: number | ((data: T | undefined) => number | false)) {
  return useQuery<T, Error, T>({
    queryKey: [path],
    queryFn: () => api<T>(path!),
    enabled: path !== null,
    refetchInterval: typeof every === "function" ? (q) => every(q.state.data as T | undefined) : (every ?? false),
    refetchIntervalInBackground: true,
  });
}
export const refresh = (...paths: string[]) => Promise.all(paths.map((p) => queryClient.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith(p) })));
export const setData = (path: string, fn: (old: any) => any) => queryClient.setQueryData([path], fn);
