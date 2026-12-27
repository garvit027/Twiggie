import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  Clipboard,
  Minus,
  Plus,
  Trash2,
  UserPlus,
  Users,
} from "lucide-react";
import {
  api,
  ApiError,
  foodLabel,
  money,
  notify,
  post,
  useCatalogue,
} from "./api";
import { useGenie } from "./chat";
import { Diet, FoodImage } from "./Food";
import { Failure, Loading, Modal } from "./ui";
import "./groups.css";

type Group = {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  host: boolean;
  staged: boolean;
  member_count: number;
  total_paise: number;
  lines: {
    owner: string;
    mine: boolean;
    dish_id: string;
    name: string;
    quantity: number;
    price_paise: number;
  }[];
};
type Invite = { token: string; expires_at: string };
type Change =
  | "stage"
  | "release"
  | "leave"
  | "close"
  | { dish_id: string; quantity: number };

function useOpenGroup() {
  const navigate = useNavigate();
  const client = useQueryClient();
  return (group: Group) => {
    client.setQueryData(["groups", group.id], group);
    void client.invalidateQueries({ queryKey: ["groups"], exact: true });
    navigate("/groups/" + group.id, { replace: true });
  };
}

function Join({ token }: { token: string }) {
  const open = useOpenGroup();
  const join = useMutation({
    mutationFn: () => api<Group>("/groups/join", post({ token })),
    gcTime: 0,
    networkMode: "always",
  });
  return (
    <>
      <p className="eyebrow">Group invitation</p>
      <h1>Join a group order?</h1>
      <p className="secondary-text">
        Everyone in the group can see the dishes you add. The host reviews and
        confirms the combined order for delivery to their address.
      </p>
      <div className="group-actions">
        <button
          className="primary"
          onClick={() => join.mutate(undefined, { onSuccess: open })}
          disabled={join.isPending}
        >
          <Users size={18} /> Join group
        </button>
        {!join.isPending && (
          <Link className="text-link" replace to="/groups">
            Decline
          </Link>
        )}
      </div>
      {join.error && (
        <p className="form-error" role="alert">
          {join.error.message}
        </p>
      )}
    </>
  );
}

function GroupList() {
  const catalogue = useCatalogue();
  const groups = useQuery({
    queryKey: ["groups"],
    queryFn: ({ signal }) => api<Group[]>("/groups", { signal }),
    refetchInterval: 4000,
  });
  const [restaurant, setRestaurant] = useState("");
  const open = useOpenGroup();
  const create = useMutation({
    mutationFn: () =>
      api<Group>("/groups", post({ restaurant_id: restaurant })),
    networkMode: "always",
  });
  const shops = catalogue.data?.restaurants.filter(
    (r) =>
      r.is_open &&
      catalogue.data?.items.some((i) => i.restaurant_id === r.restaurant_id),
  );
  return (
    <>
      <h1>Group orders</h1>
      <p className="secondary-text">
        Choose one restaurant, then invite friends in your city. Everyone picks
        their dishes. As host, you review and confirm the combined order.
      </p>
      <section className="receipt-paper">
        <h2>Start a group</h2>
        <p className="secondary-text">
          Your diet, allergies and budget apply to the whole cart. Each guest’s
          profile also applies to their own dishes.
        </p>
        {catalogue.error ? (
          <Failure error={catalogue.error} retry={catalogue.refetch} />
        ) : !shops ? (
          <Loading />
        ) : !shops.length ? (
          <p>No restaurants match your profile right now.</p>
        ) : (
          <form
            className="group-actions"
            onSubmit={(event) => {
              event.preventDefault();
              if (restaurant && !create.isPending)
                create.mutate(undefined, { onSuccess: open });
            }}
          >
            <label>
              Restaurant
              <select
                required
                disabled={create.isPending}
                value={restaurant}
                onChange={(e) => setRestaurant(e.target.value)}
              >
                <option value="">Choose a restaurant</option>
                {shops.map((r) => (
                  <option value={r.restaurant_id} key={r.restaurant_id}>
                    {r.name} · {r.cuisine}
                  </option>
                ))}
              </select>
            </label>
            <button
              className="primary"
              disabled={!restaurant || create.isPending}
            >
              Start group order <ArrowRight size={18} />
            </button>
          </form>
        )}
        {create.error && (
          <p role="alert" className="form-error">
            {create.error.message}
          </p>
        )}
      </section>
      <h2>Active groups</h2>
      {groups.error ? (
        <Failure error={groups.error} retry={groups.refetch} />
      ) : groups.isPending ? (
        <Loading />
      ) : groups.data.length ? (
        groups.data.map((group) => (
          <Link key={group.id} className="order-row" to={"/groups/" + group.id}>
            <Users size={22} />
            <div>
              <b>{group.restaurant_name}</b>
              <p>
                {group.host ? "Hosting" : "Joined"} · {members(group)}
                {group.staged && " · In review"}
              </p>
            </div>
            <strong>{money(group.total_paise)}</strong>
            <ArrowRight size={17} />
          </Link>
        ))
      ) : (
        <p className="secondary-text">
          Start a group above or open an invitation from a friend.
        </p>
      )}
    </>
  );
}

function members(group: Group) {
  return group.member_count === 1
    ? "1 member"
    : group.member_count + " members";
}

function InviteFriend({ id }: { id: string }) {
  // Keep the one-use secret out of query keys, cached mutation data and persistent storage.
  const [invite, setInvite] = useState<Invite | null>(null);
  const issue = useMutation({
    networkMode: "always",
    mutationFn: async () => {
      setInvite(null);
      const result = await api<Invite>("/groups/" + id + "/invite", post());
      setInvite(result);
    },
    gcTime: 0,
  });
  useEffect(() => {
    if (!invite) return;
    const timer = setTimeout(
      () => setInvite(null),
      Math.max(0, Date.parse(invite.expires_at) - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [invite]);
  const link = invite
    ? location.origin + "/groups#join=" + encodeURIComponent(invite.token)
    : "";
  return (
    <section className="group-invite">
      <button
        className="text-link"
        disabled={issue.isPending}
        onClick={() => issue.mutate()}
      >
        <UserPlus size={17} /> {invite ? "Replace invite" : "Create invite"}
      </button>
      {invite ? (
        <>
          <label>
            Invite link
            <input
              value={link}
              readOnly
              onFocus={(event) => event.target.select()}
            />
          </label>
          <button
            className="text-link"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(link);
                notify("Invite link copied");
              } catch {
                notify("Select the invite link and copy it manually.", true);
              }
            }}
          >
            <Clipboard size={16} />
            Copy invite link
          </button>
          <small>
            Share privately. One use before{" "}
            {new Date(invite.expires_at).toLocaleTimeString("en-IN", {
              hour: "numeric",
              minute: "2-digit",
            })}
            .
          </small>
        </>
      ) : (
        <small>
          One guest per link. Creating a link replaces any unused invite. Links
          expire in 15 minutes.
        </small>
      )}
      {issue.error && (
        <p role="alert" className="form-error">
          {issue.error.message}
        </p>
      )}
    </section>
  );
}

type Edit = (change: Change) => void;
function GroupMenu({
  group,
  edit,
  busy,
}: {
  group: Group;
  edit: Edit;
  busy: boolean;
}) {
  const catalogue = useCatalogue();
  if (catalogue.error)
    return <Failure error={catalogue.error} retry={catalogue.refetch} />;
  if (catalogue.isPending) return <Loading />;
  const dishes = catalogue.data.items.filter(
    (d) => d.restaurant_id === group.restaurant_id,
  );
  return (
    <section className="group-menu">
      <h2>Pick your dishes</h2>
      <p className="secondary-text">
        Your profile filters this menu. The host’s limits also apply when you
        add a dish.
      </p>
      {!dishes.length && <p>No dishes here match your current profile.</p>}
      {dishes.map((dish) => {
        const quantity =
          group.lines.find((l) => l.mine && l.dish_id === dish.dish_id)
            ?.quantity ?? 0;
        const set = (quantity: number) =>
          edit({ dish_id: dish.dish_id, quantity });
        return (
          <article key={dish.dish_id}>
            <FoodImage item={dish} />
            <div>
              <h3>{dish.name}</h3>
              <div className="row">
                <b>{money(dish.price_paise)}</b>
                <Diet item={dish} />
              </div>
              <small>
                Allergens ·{" "}
                {dish.allergens.map(foodLabel).join(", ") || "None listed"}
              </small>
            </div>
            {quantity ? (
              <div className="stepper">
                <button
                  disabled={busy}
                  aria-label={"Decrease " + dish.name}
                  onClick={() => set(quantity - 1)}
                >
                  <Minus />
                </button>
                <span>{quantity}</span>
                <button
                  disabled={busy || quantity >= 99}
                  aria-label={"Increase " + dish.name}
                  onClick={() => set(quantity + 1)}
                >
                  <Plus />
                </button>
              </div>
            ) : (
              <button
                className="add"
                aria-label={"Add " + dish.name}
                disabled={busy}
                onClick={() => set(1)}
              >
                <Plus size={16} />
                Add
              </button>
            )}
          </article>
        );
      })}
    </section>
  );
}

function SharedCart({ group }: { group: Group }) {
  const client = useQueryClient();
  const chat = useGenie();
  const navigate = useNavigate();
  const [leaving, setLeaving] = useState(false);
  const key = ["groups", group.id];
  function review() {
    navigate("/");
    void chat.send("Checkout", true);
  }
  const update = useMutation({
    // A disconnected browser must not replay an out-of-date shared edit later.
    networkMode: "always",
    mutationFn: (change: Change) => {
      const base = "/groups/" + group.id + "/";
      return typeof change === "string"
        ? api<Group | undefined>(base + change, post())
        : api<Group>(base + "items", { ...post(change), method: "PUT" });
    },
    onMutate: () => client.cancelQueries({ queryKey: key }),
    onSuccess: async (result, change) => {
      if (result && client.getQueryData(key)) client.setQueryData(key, result);
      void client.invalidateQueries({ queryKey: ["groups"], exact: true });
      if (change === "stage" || change === "release" || change === "close")
        await client.invalidateQueries({ queryKey: ["cart"] });
    },
    onError: () => client.invalidateQueries({ queryKey: key }),
  });
  const edit: Edit = (change) =>
    update.mutate(change, {
      onSuccess: (_, action) => {
        if (action === "leave" || action === "close")
          navigate("/groups", { replace: true });
        if (action === "stage") review();
      },
    });
  const busy = update.isPending;
  const verb = group.host ? "Close group" : "Leave group";
  return (
    <>
      <Link className="text-link" to="/groups">
        <ArrowLeft size={16} /> All groups
      </Link>
      <h1>{group.restaurant_name}</h1>
      <p className="row secondary-text">
        <Users size={18} /> {members(group)} ·{" "}
        {group.host ? "You’re hosting" : "You’re a guest"}
      </p>
      <div className={"group-layout" + (group.staged ? " in-review" : "")}>
        <section className="receipt-paper group-bill">
          <h2>Group cart</h2>
          {!group.lines.length && (
            <p className="secondary-text">
              Your group’s dishes will appear here.
            </p>
          )}
          {group.lines.map((line) => (
            <div className="group-entry" key={line.owner + "-" + line.dish_id}>
              <div>
                <b>
                  {line.quantity} × {line.name}
                </b>
                <small>{line.mine ? "You" : line.owner}</small>
              </div>
              <strong>{money(line.price_paise * line.quantity)}</strong>
              {line.mine && !group.staged && (
                <button
                  className="icon-btn"
                  aria-label={"Remove " + line.name}
                  disabled={busy}
                  onClick={() => edit({ dish_id: line.dish_id, quantity: 0 })}
                >
                  <Trash2 size={16} />
                </button>
              )}
            </div>
          ))}
          <div className="spread bill" aria-live="polite">
            <strong>Group total</strong>
            <b>{money(group.total_paise)}</b>
          </div>
          {group.host && !group.staged && (
            <InviteFriend key={group.member_count} id={group.id} />
          )}
          {group.host ? (
            <>
              <p className="secondary-text">
                {group.staged
                  ? "The group is locked for review. Resume editing to change dishes."
                  : "Review moves the group’s dishes into your empty cart and pauses edits. Confirm separately to place the order."}
              </p>
              <button
                className="primary"
                disabled={
                  !group.lines.length || busy || chat.busy || chat.loading
                }
                onClick={() => (group.staged ? review() : edit("stage"))}
              >
                Review group order <ArrowRight size={17} />
              </button>
              {group.staged && (
                <button
                  className="plain"
                  disabled={busy || chat.busy}
                  onClick={() => edit("release")}
                >
                  Resume editing
                </button>
              )}
            </>
          ) : (
            <p className="secondary-text">
              {group.staged
                ? "Your host is reviewing the order. Changes are paused."
                : "Only the host can review and confirm this order."}
            </p>
          )}
          {!group.staged && (
            <button
              className="plain danger"
              disabled={busy}
              onClick={() => {
                update.reset();
                setLeaving(true);
              }}
            >
              {verb}
            </button>
          )}
        </section>
        {!group.staged && <GroupMenu group={group} edit={edit} busy={busy} />}
      </div>
      {leaving && !group.staged && (
        <Modal label={verb} close={() => setLeaving(false)}>
          <h2>{verb}?</h2>
          <p className="secondary-text">
            {group.host
              ? "This ends the group for everyone. No order will be placed."
              : "Your dishes will be removed from the group cart."}
          </p>
          <button
            className="primary"
            disabled={busy}
            onClick={() => edit(group.host ? "close" : "leave")}
          >
            Yes, {verb.toLowerCase()}
          </button>
          <button
            className="plain"
            disabled={busy}
            onClick={() => setLeaving(false)}
          >
            Go back
          </button>
          {update.error && (
            <p role="alert" className="form-error">
              {update.error.message}
            </p>
          )}
        </Modal>
      )}
      {update.error && !leaving && (
        <p className="group-error form-error" role="alert">
          {update.error.message}
        </p>
      )}
    </>
  );
}

function GroupDetail({ id }: { id: string }) {
  const query = useQuery({
    queryKey: ["groups", id],
    gcTime: 0,
    queryFn: ({ signal }) =>
      api<Group>("/groups/" + encodeURIComponent(id), { signal }),
    refetchInterval: (q) =>
      q.state.error instanceof ApiError && q.state.error.status === 404
        ? false
        : 4000,
  });
  if (query.isPending) return <Loading />;
  if (query.error instanceof ApiError && query.error.status === 404)
    return (
      <>
        <h1>Group unavailable</h1>
        <p className="secondary-text">
          This group may have closed or you may no longer have access.
        </p>
        <div className="group-actions">
          <Link className="text-link" to="/groups">
            All groups
          </Link>
          <Link className="text-link" to="/orders">
            Your orders
          </Link>
        </div>
      </>
    );
  if (query.error) return <Failure error={query.error} retry={query.refetch} />;
  return <SharedCart group={query.data} />;
}

export function Groups() {
  const { id } = useParams<{ id: string }>();
  const { hash } = useLocation();
  const invite = new URLSearchParams(hash.slice(1)).get("join");
  return (
    <div className="page groups">
      {id ? (
        <GroupDetail key={id} id={id} />
      ) : invite ? (
        <Join key={invite} token={invite} />
      ) : (
        <GroupList />
      )}
    </div>
  );
}
