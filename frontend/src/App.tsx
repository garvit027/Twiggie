import { motion } from "framer-motion";
import {
  Activity,
  ArrowUpRight,
  Check,
  Clock3,
  Database,
  LaptopMinimal,
  LoaderCircle,
  RefreshCw,
  Server,
  TriangleAlert,
} from "lucide-react";
import { endpoints, useHealth, usePreferences, type Probe } from "./health";

const services = {
  api: {
    name: "FastAPI",
    icon: Server,
    color: "bg-[#fff0e7] text-[#d9531e]",
    healthy: "Healthy",
  },
  database: {
    name: "PostgreSQL",
    icon: Database,
    color: "bg-[#eaf1fe] text-[#3964aa]",
    healthy: "Connected",
  },
};

function ServiceRow({
  service,
  probe,
}: {
  service: keyof typeof services;
  probe?: Probe;
}) {
  const { name, icon: Icon, color, healthy } = services[service];
  const { path } = endpoints[service];
  const { status, latency } = probe ?? {};
  const badge = {
    healthy: { label: healthy, color: "text-pine bg-[#e5f6ed]" },
    unavailable: { label: "Unavailable", color: "text-[#973813] bg-orange-50" },
    unknown: { label: "Unverified", color: "text-muted bg-stone-100" },
    pending: { label: "Checking", color: "text-muted bg-stone-100" },
  }[status ?? "pending"];

  return (
    <li className="flex items-center gap-3 px-4 py-5 sm:gap-4 sm:px-7 sm:py-6">
      <span
        className={`grid size-10 shrink-0 max-[370px]:hidden place-items-center rounded-xl sm:size-12 sm:rounded-2xl ${color}`}
      >
        <Icon size={22} strokeWidth={1.9} aria-hidden />
      </span>
      <div className="grow">
        <h3 className="font-bold tracking-tight">{name}</h3>
        <a
          className="font-mono text-xs text-muted hover:underline sm:text-[13px]"
          href={path}
          target="_blank"
          rel="noreferrer"
        >
          GET {path}
        </a>
      </div>
      {latency !== undefined && (
        <span className="hidden items-center gap-2 text-sm font-medium text-muted tabular-nums sm:flex">
          <Activity size={16} aria-hidden /> {latency} ms
        </span>
      )}
      <div className="flex justify-end sm:w-36">
        <span
          className={`inline-flex items-center gap-2 rounded-full px-2.5 py-1.5 text-xs font-bold sm:px-3.5 sm:text-[13px] ${badge.color}`}
        >
          <span className="size-1.5 rounded-full bg-current" />
          {badge.label}
        </span>
      </div>
    </li>
  );
}

function AutoRefresh() {
  const { autoRefresh, toggle } = usePreferences();
  return (
    <button
      type="button"
      role="switch"
      aria-checked={autoRefresh}
      onClick={toggle}
      className="flex items-center gap-2.5 rounded-md py-1 text-xs font-semibold text-muted sm:text-sm"
    >
      Auto-refresh every 30s
      <span
        className={`flex h-5 w-9 items-center rounded-full p-[3px] ${autoRefresh ? "bg-pine" : "bg-stone-400"}`}
      >
        <span
          className={`size-3.5 rounded-full bg-white shadow-sm motion-safe:transition-transform ${autoRefresh ? "translate-x-4" : ""}`}
        />
      </span>
    </button>
  );
}

function statusTitle(api?: Probe, database?: Probe) {
  if (!api || !database) return "Checking services";
  if (api.status !== "healthy") return "API check failed";
  if (database.status === "unavailable") return "Database unavailable";
  if (database.status === "unknown") return "Readiness check failed";
  return "All systems operational";
}

export function App() {
  const { data, isFetching, dataUpdatedAt, refetch } = useHealth();
  const ready =
    data?.api.status === "healthy" && data.database.status === "healthy";
  const title = statusTitle(data?.api, data?.database);
  const StatusIcon = !data ? LoaderCircle : ready ? Check : TriangleAlert;

  return (
    <>
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex h-19 max-w-5xl items-center justify-between px-5 sm:h-21 sm:px-10">
          <div className="flex items-center gap-2.5 text-xl font-extrabold tracking-[-0.045em] sm:text-2xl">
            <img src="/mark.svg" alt="" width="40" height="40" />
            Twiggy Genie
          </div>
          <div className="flex items-center gap-6 text-sm font-semibold">
            <span className="hidden items-center gap-2 border-r border-line pr-6 text-muted sm:flex">
              <LaptopMinimal size={17} aria-hidden /> Local development
            </span>
            <a
              className="flex items-center gap-1 rounded-sm hover:underline"
              href="/docs"
              target="_blank"
              rel="noreferrer"
            >
              API docs <ArrowUpRight size={17} aria-hidden />
            </a>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-5 pt-9 pb-16 sm:px-10 sm:pt-14">
        <div className="mb-6 flex items-center justify-between gap-3">
          <h1 className="text-[clamp(1.45rem,7.15vw,1.75rem)] font-extrabold tracking-[-0.05em] sm:text-[2.5rem]">
            System health
          </h1>
          <button
            type="button"
            onClick={() => void refetch()}
            disabled={isFetching}
            className="flex items-center gap-2 rounded-xl border border-[#deded9] bg-white px-3 py-2.5 text-sm font-bold shadow-xs transition-colors hover:bg-stone-100 disabled:opacity-65 sm:px-4"
          >
            <RefreshCw
              size={16}
              className={isFetching ? "motion-safe:animate-spin" : ""}
              aria-hidden
            />
            Refresh
          </button>
        </div>

        <section
          role="status"
          className={`relative isolate flex min-h-49 flex-col justify-center overflow-hidden rounded-[1.5rem] px-6 pt-6 pb-27 sm:py-7 sm:min-h-57 sm:px-10 ${ready ? "bg-[#def3e7] text-[#134c39]" : "bg-[#ffecd8] text-[#85390c]"}`}
        >
          <motion.div
            key={title}
            initial={{ opacity: 0.5, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2 }}
          >
            <span
              className={`mb-4 grid size-10 place-items-center rounded-full text-white sm:size-11 ${ready ? "bg-[#148255]" : "bg-[#aa4d1b]"}`}
            >
              <StatusIcon
                size={24}
                strokeWidth={ready ? 3 : 2}
                className={!data ? "motion-safe:animate-spin" : ""}
                aria-hidden
              />
            </span>
            <h2 className="text-2xl font-extrabold tracking-[-0.04em] sm:max-w-[56%] sm:text-[1.85rem]">
              {title}
            </h2>
            <p className="mt-2 flex items-center gap-2 text-sm font-medium">
              <Clock3 size={15} aria-hidden />
              {data
                ? `Last checked at ${new Date(dataUpdatedAt).toLocaleTimeString()}`
                : "Waiting for a response"}
            </p>
          </motion.div>
          <img
            src="/delivery.svg"
            alt=""
            className="absolute right-0 bottom-0 -z-10 w-56 sm:w-[45%]"
          />
        </section>

        <div className="mt-8 mb-4 flex items-center justify-between sm:mt-12">
          <h2 className="text-xl font-extrabold tracking-[-0.035em] sm:text-2xl">
            Services
          </h2>
          <AutoRefresh />
        </div>
        <ul className="divide-y divide-line overflow-hidden rounded-[1.25rem] border border-line bg-white shadow-[0_2px_4px_#28271604]">
          <ServiceRow service="api" probe={data?.api} />
          <ServiceRow service="database" probe={data?.database} />
        </ul>
      </main>
    </>
  );
}
