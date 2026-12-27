import { useQuery } from "@tanstack/react-query";
import { create } from "zustand";

export const usePreferences = create<{
  autoRefresh: boolean;
  toggle: () => void;
}>((set) => ({
  autoRefresh: true,
  toggle: () => set((state) => ({ autoRefresh: !state.autoRefresh })),
}));

export const endpoints = {
  api: { path: "/health", expected: "ok" },
  database: { path: "/health/ready", expected: "ready" },
} as const;

export type Probe = {
  status: "healthy" | "unavailable" | "unknown";
  latency?: number;
};

async function check(
  service: keyof typeof endpoints,
  signal: AbortSignal,
): Promise<Probe> {
  const { path, expected } = endpoints[service];
  const start = performance.now();
  try {
    const response = await fetch(path, {
      cache: "no-store",
      signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    });
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "status" in body) {
      const latency = Math.round(performance.now() - start);
      if (response.status === 200 && body.status === expected) {
        return { status: "healthy", latency };
      }
      if (
        service === "database" &&
        response.status === 503 &&
        body.status === "unavailable"
      ) {
        return { status: "unavailable", latency };
      }
    }
  } catch {
    // A network or decoding failure cannot establish PostgreSQL's state.
  }
  return { status: "unknown" };
}

export function useHealth() {
  const autoRefresh = usePreferences((state) => state.autoRefresh);
  return useQuery({
    queryKey: ["health"],
    queryFn: async ({ signal }) => {
      const [api, database] = await Promise.all([
        check("api", signal),
        check("database", signal),
      ]);
      return { api, database };
    },
    refetchInterval: autoRefresh ? 30_000 : false,
    refetchOnWindowFocus: autoRefresh,
    refetchOnReconnect: autoRefresh,
    retry: false,
  });
}
