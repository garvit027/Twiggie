import { useState, useEffect } from "react";
import { Link } from "react-router";
import { useIsMutating } from "@tanstack/react-query";
import { motion, AnimatePresence } from "framer-motion";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  Clock3,
  Leaf,
  MapPin,
  Minus,
  Plus,
  ShoppingBasket,
  Trash2,
} from "lucide-react";
import {
  diets,
  foodLabel,
  money,
  panel,
  useCart,
  useEdit,
  useMe,
  type Line,
} from "./api";
import { useGenie, type Preview } from "./chat";
import { Diet, FoodImage } from "./Food";
import { Failure, Loading, Modal, RequestTimer } from "./ui";

function Totals({ total, delivery }: { total: number; delivery: number }) {
  return (
    <dl className="totals">
      <div>
        <dt>Subtotal</dt>
        <dd>{money(total - delivery)}</dd>
      </div>
      <div>
        <dt>Delivery</dt>
        <dd>{money(delivery)}</dd>
      </div>
      <div>
        <dt>Total</dt>
        <dd>{money(total)}</dd>
      </div>
    </dl>
  );
}
function CartLine({ item, locked }: { item: Line; locked: boolean }) {
  const edit = useEdit();
  const disabled = !!useIsMutating({ mutationKey: ["edit"] }) || edit.isPending;
  const update = (delta: number) =>
    edit.mutate({
      op: "update_cart_item",
      id: item.dish_id,
      quantity: item.quantity + delta,
    });
  return (
    <motion.li
      layout
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="cart-line"
    >
      <FoodImage item={item} />
      <div>
        <div className="spread start">
          <strong>{item.name}</strong>
          <b>{money(item.price_paise * item.quantity)}</b>
        </div>
        <Diet item={item} />
        {locked ? (
          <small>
            {item.quantity} × {money(item.price_paise)}
          </small>
        ) : (
          <div className="spread">
            <div className="stepper">
              <button
                aria-label={"Decrease " + item.name}
                disabled={disabled || item.quantity <= 1}
                onClick={() => update(-1)}
              >
                <Minus />
              </button>
              <motion.span
                key={item.quantity}
                initial={{ opacity: 0.35 }}
                animate={{ opacity: 1 }}
              >
                {item.quantity}
              </motion.span>
              <button
                disabled={disabled || item.quantity >= 99}
                aria-label={"Increase " + item.name}
                onClick={() => update(1)}
              >
                <Plus />
              </button>
            </div>
            <button
              aria-label={"Remove " + item.name}
              disabled={disabled}
              className="icon-btn remove"
              onClick={() =>
                edit.mutate({ op: "remove_cart_item", id: item.dish_id })
              }
            >
              <Trash2 size={17} />
            </button>
          </div>
        )}
      </div>
    </motion.li>
  );
}
export function Cart() {
  const { data, refetch, error, isPending } = useCart();
  const profile = useMe().data!.profile!;
  const chat = useGenie();
  const editing = useIsMutating({ mutationKey: ["edit"] });
  if (isPending) return <Loading />;
  if (error || !data) return <Failure error={error} retry={refetch} />;
  const limit = data.budget_paise ?? profile.budget * 100;
  const items = data.items;
  return (
    <section className="cart">
      <h2>
        {data.group_id ? "Group cart" : "Your cart"}{" "}
        <small>{items.reduce((s, i) => s + i.quantity, 0)}</small>
      </h2>
      {!items.length ? (
        <div className="empty-cart">
          <div>
            <ShoppingBasket size={40} strokeWidth={1.35} />
          </div>
          <h3>Nothing in here yet</h3>
          <p>Add a dish from Genie or explore the menus near you.</p>
          <Link to="/explore" onClick={() => panel(null)} className="text-link">
            Explore dishes <ArrowRight size={16} />
          </Link>
        </div>
      ) : (
        <>
          {data.group_id && (
            <Link
              className="text-link"
              to={"/groups/" + data.group_id}
              onClick={() => panel(null)}
            >
              Manage group <ArrowRight size={16} />
            </Link>
          )}
          <ul>
            <AnimatePresence>
              {items.map((item) => (
                <CartLine
                  key={item.dish_id}
                  item={item}
                  locked={!!data.group_id}
                />
              ))}
            </AnimatePresence>
          </ul>
          <Totals
            total={data.total_paise}
            delivery={data.delivery_paise ?? 0}
          />
          {data.total_paise <= limit && (
            <div className="budget">
              <CheckCircle2 /> Within {money(limit)} budget
            </div>
          )}
          <section className="checks">
            <h4>Catalogue checks</h4>
            <p>
              <CheckCircle2 />
              Matches your diet ({diets[profile.diet]})
            </p>
            {profile.allergens.length > 0 && (
              <p>
                <CheckCircle2 />
                Excludes {profile.allergens.map(foodLabel).join(", ")}
              </p>
            )}
          </section>
          <button
            disabled={!!editing || chat.busy || chat.loading}
            className="primary"
            onClick={() => chat.send("Checkout", true)}
          >
            Preview order <ArrowRight size={20} />
          </button>
        </>
      )}
    </section>
  );
}
function Review({ snapshot }: { snapshot: Preview }) {
  const chat = useGenie(),
    profile = useMe().data!.profile!;
  const extra = snapshot.stage === "AWAITING_HIGH_VALUE_CONFIRMATION";
  const terms = snapshot.constraints;
  const [expired, expire] = useState(
    () => Date.parse(snapshot.expires_at) <= Date.now(),
  );
  useEffect(() => {
    const t = setTimeout(
      () => expire(true),
      Math.max(0, Date.parse(snapshot.expires_at) - Date.now()),
    );
    return () => clearTimeout(t);
  }, [snapshot]);
  return (
    <>
      <p className="eyebrow">
        {snapshot.group_id ? "Simulated group checkout" : "Simulated checkout"}
      </p>
      <h2>{extra ? "Confirm high-value order" : "Review your order"}</h2>
      {snapshot.high_value && (
        <p className="warn">
          {extra
            ? "Your order exceeds ₹2,000. Check the amount and confirm a second time to place it."
            : "Orders above ₹2,000 require a second approval."}
        </p>
      )}
      <div className="delivery">
        <p>
          <MapPin />
          {profile.address}, {profile.city}
        </p>
        <p>
          <Clock3 />
          Estimated delivery in{" "}
          {Math.max(...snapshot.items.map((i) => i.eta_minutes))} min
        </p>
      </div>
      <ul>
        {snapshot.items.map((i) => (
          <li key={i.dish_id} className="review-item">
            <FoodImage item={i} />
            <span>
              {i.quantity} × {i.name}
              <small>
                {i.restaurant_name} · {money(i.price_paise)} each
              </small>
            </span>
            <b>{money(i.quantity * i.price_paise)}</b>
          </li>
        ))}
      </ul>
      <Totals total={snapshot.total_paise} delivery={snapshot.delivery_paise} />
      <div className="budget">
        <Leaf />
        {[
          diets[terms.diet],
          terms.allergens.length
            ? "Excludes " + terms.allergens.map(foodLabel).join(", ")
            : "No declared exclusions",
          terms.budget != null ? "Budget " + money(terms.budget * 100) : "",
          terms.minutes ? "Within " + terms.minutes + " min" : "",
          terms.min_spice || terms.max_spice !== 5
            ? "Spice " + terms.min_spice + "–" + terms.max_spice
            : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </div>
      <p className="secondary-text">
        {expired
          ? "This preview expired. Refresh it before confirming."
          : "No payment will be taken. Review valid until " +
            new Date(snapshot.expires_at).toLocaleTimeString() +
            "."}
      </p>
      <button
        className="primary"
        disabled={chat.busy}
        onClick={() =>
          chat.send(
            expired
              ? "Checkout"
              : extra
                ? "Confirm high-value order"
                : "Confirm order",
            true,
          )
        }
      >
        {expired
          ? "Refresh preview"
          : extra
            ? "Confirm high-value order"
            : "Confirm order"}
        <ArrowRight />
      </button>
      <button className="plain" onClick={() => chat.send("No", true)}>
        Cancel checkout
      </button>
    </>
  );
}
export function Checkout() {
  const chat = useGenie();
  if (!chat.reviewing && !chat.preview && !chat.placed) return null;
  return (
    <Modal
      label="Order review"
      close={() => {
        if (chat.preview) void chat.send("No", true);
        else if (!chat.reviewing) chat.close();
      }}
      kind="checkout"
    >
      {chat.reviewing ? (
        <RequestTimer startedAt={chat.reviewing.startedAt} />
      ) : chat.placed ? (
        <div className="receipt">
          <Check />
          <h2>Order placed</h2>
          <p>Your simulated order is confirmed.</p>
          <Link
            to={"/orders/" + chat.placed}
            onClick={chat.close}
            className="primary"
          >
            View order <ArrowRight />
          </Link>
        </div>
      ) : chat.preview ? (
        <Review snapshot={chat.preview} />
      ) : null}
    </Modal>
  );
}
