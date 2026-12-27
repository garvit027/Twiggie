import { useQuery } from "@tanstack/react-query";
import { Bike, ChevronRight, History } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { api, money, useOrders } from "./api";
import { useGenie } from "./chat";

type Memory = {
  delivered_orders: number;
  favourite_dishes: string[];
  preferred_cuisines: string[];
  frequent_restaurants: string[];
  typical_total_paise: number | null;
  orders_last_30_days: number;
  usual_hours_ist: number[];
};

export function PreferencesSummary() {
  const { data, error, refetch } = useQuery({
    queryKey: ["preferences"],
    queryFn: ({ signal }) => api<Memory>("/me/preferences", { signal }),
  });
  const chat = useGenie();
  const navigate = useNavigate();
  if (error)
    return (
      <button className="text-link" onClick={() => refetch()}>
        Retry order insights
      </button>
    );
  if (!data?.delivered_orders) return null;
  const facts = [
    ["Favourite dishes", data.favourite_dishes.join(", ")],
    ["Cuisines", data.preferred_cuisines.join(", ")],
    ["Restaurants", data.frequent_restaurants.join(", ")],
    ["Typical total", money(data.typical_total_paise!)],
    [
      "Last 30 days",
      String(data.orders_last_30_days) +
        (data.orders_last_30_days === 1 ? " order" : " orders"),
    ],
    [
      "Usual hours (IST)",
      data.usual_hours_ist
        .map((h) => (h % 12 || 12) + (h < 12 ? " am" : " pm"))
        .join(", "),
    ],
  ];
  return (
    <details className="my-meals">
      <summary>
        <History size={18} />
        <strong>
          From your {data.delivered_orders}{" "}
          {data.delivered_orders === 1 ? "delivery" : "deliveries"}
        </strong>
        <ChevronRight size={18} />
      </summary>
      <dl>
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        {[
          { label: "Review my usual", text: "Order my usual." },
          {
            label: "Similar to my last order",
            text: "Find something similar to my last order.",
          },
          {
            label: "Try something new",
            text: "Recommend something I haven’t tried.",
          },
        ].map(({ label, text }) => (
          <button
            key={label}
            className="text-link"
            disabled={chat.busy || chat.loading}
            onClick={() => {
              navigate("/");
              void chat.send(text);
            }}
          >
            {label}
          </button>
        ))}
      </div>
    </details>
  );
}

export function LiveOrders() {
  const { data } = useOrders();
  const { tracked } = useGenie();
  const relevant = data?.filter(
    (order) =>
      order.order_id === tracked ||
      !["cancelled", "delivered"].includes(order.status),
  );
  if (!relevant?.length) return null;
  return (
    <section
      className="live-orders"
      aria-label="Order updates"
      aria-live="polite"
    >
      {relevant.map((o) => (
        <Link key={o.order_id} to={"/orders/" + o.order_id}>
          <Bike size={19} />
          <span>
            {o.restaurant_name} · #{o.order_id.slice(0, 8)}
          </span>
          <b>{o.status.replaceAll("_", " ")}</b>
          <ChevronRight size={16} />
        </Link>
      ))}
    </section>
  );
}
