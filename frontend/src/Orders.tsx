import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Clock3,
  MapPin,
  ShoppingBag,
  Sparkles,
} from "lucide-react";
import { useQueryClient, useMutation } from "@tanstack/react-query";
import { useGenie } from "./chat";
import { commerce, money, useOrders, type Order } from "./api";
import { PreferencesSummary } from "./Personal";
import { FoodImage } from "./Food";
import { Loading, Failure, Modal } from "./ui";

const date = (value: string) =>
  new Date(value).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
const readable = (value: string) => value.replaceAll("_", " ");
function OrderDetails({ order }: { order: Order }) {
  const [dialog, set] = useState(false);
  const client = useQueryClient(),
    navigate = useNavigate(),
    chat = useGenie();
  const cancel = useMutation({
    mutationFn: () => commerce("cancel_order", { order_id: order.order_id }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["orders"] });
      set(false);
    },
  });
  return (
    <>
      <Link className="text-link" to="/orders">
        <ArrowLeft size={17} />
        All orders
      </Link>
      <h1 className="order-title">
        {order.items.map((item) => item.name).join(" · ") || "Order details"}
      </h1>
      <p className="order-source">From {order.restaurant_name}</p>
      <p className="secondary-text">
        Order #{order.order_id.slice(0, 8)} · {date(order.created_at)}
      </p>
      <div className="receipt-paper">
        <div className="spread">
          <h2>Delivery status</h2>
          <span className="tag">{readable(order.status)}</span>
        </div>
        <ol className="timeline">
          {order.events.map((e) => (
            <li key={e.created_at}>
              <Check size={18} />
              <b>{readable(e.status)}</b>
              <time>{date(e.created_at)}</time>
            </li>
          ))}
        </ol>
        <div className="delivery">
          <p>
            <MapPin />
            {[order.address, order.city].filter(Boolean).join(", ")}
          </p>
          {!["delivered", "cancelled"].includes(order.status) && (
            <p>
              <Clock3 />
              Estimated delivery · {order.eta_minutes} min from placement
            </p>
          )}
        </div>
        {order.items.map((item) => (
          <div className="review-item" key={item.dish_id}>
            <FoodImage item={item} />
            <span>
              {item.quantity} × {item.name}
            </span>
            <strong>{money(item.quantity * item.price_paise)}</strong>
          </div>
        ))}
        <div className="spread bill">
          <strong>Total</strong>
          <b>{money(order.total_paise)}</b>
        </div>
        <div className="spread">
          <button
            className="text-link"
            disabled={chat.busy || chat.loading}
            onClick={() => {
              navigate("/");
              void chat.send("Track order " + order.order_id);
            }}
          >
            <Sparkles size={18} />
            Ask Genie
          </button>
          {order.status === "placed" && (
            <button className="danger" onClick={() => set(true)}>
              Cancel order
            </button>
          )}
        </div>
      </div>
      {dialog && order.status === "placed" && (
        <Modal label="Cancel order" close={() => set(false)}>
          <h2>Cancel this order?</h2>
          <p className="secondary-text">
            {order.restaurant_name} · {money(order.total_paise)}
          </p>
          {cancel.error && (
            <p role="alert" className="form-error">
              {cancel.error.message}
            </p>
          )}
          <button
            className="primary"
            disabled={cancel.isPending}
            onClick={() => cancel.mutate()}
          >
            Yes, cancel order
          </button>
          <button className="plain" onClick={() => set(false)}>
            Keep order
          </button>
        </Modal>
      )}
    </>
  );
}
export function Orders() {
  const query = useOrders(),
    { id } = useParams();
  if (query.isPending) return <Loading />;
  if (query.error) return <Failure error={query.error} retry={query.refetch} />;
  const order = query.data.find((o) => o.order_id === id);
  return (
    <div className="page orders">
      {id ? (
        order ? (
          <OrderDetails order={order} />
        ) : (
          <>
            <h2>Order unavailable</h2>
            <Link className="text-link" to="/orders">
              Back to orders
            </Link>
          </>
        )
      ) : (
        <>
          <h1>Your orders</h1>
          <PreferencesSummary />
          {!query.data.length ? (
            <div className="empty-cart">
              <div>
                <ShoppingBag />
              </div>
              <h3>No orders yet</h3>
              <p>
                Confirmed orders and their delivery updates will appear here.
              </p>
              <Link to="/explore" className="text-link">
                Explore dishes <ArrowRight />
              </Link>
            </div>
          ) : (
            ["Current orders", "Order history"].map((group, i) => {
              const groupOrders = query.data.filter(
                (o) => ["cancelled", "delivered"].includes(o.status) === !!i,
              );
              return groupOrders.length ? (
                <section key={group}>
                  <h2>{group}</h2>
                  {groupOrders.map((o) => (
                    <Link
                      className="order-row"
                      key={o.order_id}
                      to={"/orders/" + o.order_id}
                    >
                      {o.items[0] && <FoodImage item={o.items[0]} />}
                      <div>
                        <div className="ordered-dishes">
                          {o.items.map((item) => (
                            <div key={item.dish_id}>
                              {item.quantity} × {item.name}
                            </div>
                          ))}
                        </div>
                        <p className="order-source">From {o.restaurant_name}</p>
                        <p>{date(o.created_at)}</p>
                        <span className="tag">{readable(o.status)}</span>
                      </div>
                      <strong>{money(o.total_paise)}</strong>
                      <ArrowRight />
                    </Link>
                  ))}
                </section>
              ) : null;
            })
          )}
        </>
      )}
    </div>
  );
}
