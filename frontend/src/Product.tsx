import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  Link,
  NavLink,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router";
import {
  ChartNoAxesCombined,
  ChevronDown,
  ChevronRight,
  Compass,
  Leaf,
  MapPin,
  Menu,
  MessageSquare,
  Plus,
  Share2,
  ShoppingBag,
  ShoppingCart,
  Sparkles,
  Users,
  UserRound,
  WheatOff,
} from "lucide-react";
import {
  diets,
  foodLabel,
  panel,
  useCart,
  useHistory,
  useMe,
  useUI,
  type User,
} from "./api";
import { Genie, useConversation, useGenie } from "./chat";
import { Access, Preferences } from "./Account";
import { Cart, Checkout } from "./Cart";
import { ChatProvider } from "./ChatProvider";
import { useOrderStream } from "./tracking";
const Workspace = lazy(() =>
  import("./Workspace").then((m) => ({ default: m.Workspace })),
);
const Groups = lazy(() =>
  import("./Groups").then((m) => ({ default: m.Groups })),
);
const Connect = lazy(() =>
  import("./Connect").then((m) => ({ default: m.Connect })),
);
const Evaluation = lazy(() =>
  import("./Evaluation").then((m) => ({ default: m.Evaluation })),
);

import { Failure, Loading, Logo, Modal, Notice } from "./ui";

const Explore = lazy(() =>
  import("./Browse").then((m) => ({ default: m.Explore })),
);
const Restaurant = lazy(() =>
  import("./Browse").then((m) => ({ default: m.Restaurant })),
);
const Orders = lazy(() =>
  import("./Orders").then((m) => ({ default: m.Orders })),
);

const routes = [
  ["/", "Genie", Sparkles],
  ["/explore", "Explore", Compass],
  ["/orders", "Orders", ShoppingBag],
  ["/groups", "Group orders", Users],
] as const;
function Navigation({ user }: { user: User }) {
  const chat = useGenie(),
    history = useHistory(),
    navigate = useNavigate();
  const profile = user.profile!;
  function select(id: string | null) {
    chat.select(id);
    navigate("/");
    requestAnimationFrame(() =>
      document
        .querySelector<HTMLTextAreaElement>(".composer textarea")
        ?.focus(),
    );
  }
  return (
    <nav className="rail" aria-label="Main">
      <Link to="/" onClick={() => panel(null)}>
        <Logo />
      </Link>
      <button className="primary new" onClick={() => select(null)}>
        <Plus /> New chat
      </button>
      <div className="links">
        {routes.map(([to, name, Icon]) => (
          <NavLink key={to} to={to} onClick={() => panel(null)}>
            <Icon />
            {name}
          </NavLink>
        ))}
      </div>
      <section className="history">
        <h3>Recent chats</h3>
        {history.error ? (
          <button onClick={() => history.refetch()}>Retry history</button>
        ) : history.isPending ? (
          <Loading />
        ) : !history.data.length ? (
          <p>Start a chat to save it here.</p>
        ) : (
          history.data.map((t) => (
            <button
              key={t.id}
              aria-current={chat.id === t.id}
              onClick={() => select(t.id)}
              title={t.title}
            >
              <MessageSquare />
              <span>{t.title}</span>
            </button>
          ))
        )}
      </section>
      <div className="rail-bottom">
        <NavLink
          aria-label="Profile"
          to="/profile"
          onClick={() => panel(null)}
          className="profile-link"
        >
          <span className="avatar">{user.email[0]!.toUpperCase()}</span>
          <b>{user.email.split("@")[0]}</b>
          <ChevronRight />
        </NavLink>
        <small>Dietary preferences</small>
        <Link
          to="/profile"
          className="profile-pref"
          onClick={() => panel(null)}
        >
          <div>
            <p>
              <Leaf />
              {diets[profile.diet]}
            </p>
            {!!profile.allergens.length && (
              <p>
                <WheatOff />
                No{" "}
                {profile.allergens
                  .map(
                    (label) =>
                      ({
                        peanut: "peanuts",
                        tree_nut: "tree nuts",
                        egg: "eggs",
                      })[label] ?? foodLabel(label).toLowerCase(),
                  )
                  .join(", ")}
              </p>
            )}
          </div>
          <ChevronRight />
        </Link>
      </div>
    </nav>
  );
}
function Shell({ user }: { user: User }) {
  useOrderStream();
  const chat = useConversation(),
    drawer = useUI((s) => s.panel);
  const { pathname } = useLocation();
  const main = useRef<HTMLElement>(null);
  const { data } = useCart();
  const count = data?.items.reduce((a, i) => a + i.quantity, 0) ?? 0;
  const home = pathname === "/";
  const [, title, Icon] =
    routes.find(([to]) => pathname === to || pathname.startsWith(to + "/")) ??
    (pathname.startsWith("/restaurant/")
      ? routes[1]
      : (["", "Profile", UserRound] as const));
  const [collapsed, set] = useState(false);
  useEffect(() => {
    document.title = title + " · Twiggy Genie";
    panel(null);
    main.current?.focus();
    main.current?.scrollTo(0, 0);
  }, [pathname, title]);
  function openCart() {
    if (home && window.matchMedia("(min-width: 1021px)").matches)
      set(!collapsed);
    else panel("cart");
  }
  return (
    <Genie.Provider value={chat}>
      <div className={"shell " + (home && !collapsed ? "docked" : "")}>
        <div className="desktop-nav">
          <Navigation user={user} />
        </div>
        <header className="top">
          <button
            aria-label="Open navigation"
            className="icon-btn hamburger"
            onClick={() => panel("nav")}
          >
            <Menu />
          </button>
          <div className="title">
            <Icon />
            <div className="title-label">
              {title}
              {home && <ChatProvider />}
            </div>
          </div>
          <button
            className="cart-switch"
            aria-label={home && !collapsed ? "Toggle live cart" : "Open cart"}
            onClick={openCart}
          >
            <ShoppingCart />
            <span>
              Live cart · {count} {count === 1 ? "item" : "items"}
            </span>
          </button>
          <Link to="/profile" className="address">
            <MapPin />
            <span>Deliver to </span>
            <b>{user.profile!.city}</b>
            <ChevronDown />
          </Link>
        </header>
        <main
          tabIndex={-1}
          ref={main}
          className={"main " + (home ? "home" : "")}
        >
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route path="/" element={<Workspace />} />
              <Route path="/explore" element={<Explore />} />
              <Route path="/restaurant/:id" element={<Restaurant />} />
              <Route path="/orders/:id?" element={<Orders />} />
              <Route path="/groups/:id?" element={<Groups />} />
              <Route path="/profile" element={<Preferences user={user} />} />
              <Route path="*" element={<Navigate replace to="/" />} />
            </Routes>
          </Suspense>
        </main>
        {home && !collapsed && (
          <aside className="right">
            <Cart />
          </aside>
        )}
        <nav className="bottom" aria-label="Mobile">
          {routes.slice(0, 3).map(([to, label, Symbol]) => (
            <NavLink to={to} key={to}>
              <Symbol />
              {label}
            </NavLink>
          ))}
          <button onClick={() => panel("cart")} aria-label="Open cart">
            <ShoppingCart />
            Cart{count > 0 && <span>{count}</span>}
          </button>
          <NavLink to="/profile">
            <UserRound />
            Profile
          </NavLink>
        </nav>
      </div>
      {drawer && (
        <Modal
          kind={drawer + "-drawer"}
          label={drawer === "cart" ? "Live cart" : "Navigation"}
          close={() => panel(null)}
        >
          {drawer === "cart" ? <Cart /> : <Navigation user={user} />}
          <Notice />
        </Modal>
      )}
      <Checkout />
      {!drawer && <Notice />}
    </Genie.Provider>
  );
}
function Judges({ report }: { report: boolean }) {
  useEffect(() => {
    document.title =
      (report ? "Evaluation" : "MCP Connect") + " · Twiggy Genie";
    window.scrollTo(0, 0);
  }, [report]);
  return (
    <div className="judges">
      <header className="judge-header">
        <div className="judge-bar">
          <Link to="/" aria-label="Back to Twiggy Genie">
            <Logo />
          </Link>
          <span className="judge-label">Judge workspace</span>
          <nav aria-label="Judge tools">
            <NavLink to="/judges" end>
              <Share2 size={17} />
              MCP Connect
            </NavLink>
            <NavLink to="/judges/evaluation">
              <ChartNoAxesCombined size={17} />
              Evaluation
            </NavLink>
          </nav>
        </div>
      </header>
      <main>
        <Suspense fallback={<Loading />}>
          {report ? <Evaluation /> : <Connect />}
        </Suspense>
      </main>
      <Notice />
    </div>
  );
}

export function Product() {
  const { pathname, hash } = useLocation();
  // Preserve the one-use fragment through sign-in without sending it to the web server.
  const invitation = /^#join=[A-Za-z0-9_-]{43}$/.test(hash) ? hash : "";
  const client = useQueryClient(),
    me = useMe();
  useEffect(() => {
    function reset() {
      sessionStorage.removeItem("twiggy.thread");
      useUI.setState({ panel: null, notice: null });
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      client.setQueryData(["me"], null);
    }
    // A cookie identity change in a sibling tab must discard this tab's cached data.
    const channel =
      typeof BroadcastChannel !== "undefined"
        ? new BroadcastChannel("twiggy.session")
        : null;
    if (channel)
      channel.onmessage = () => {
        sessionStorage.removeItem("twiggy.thread");
        location.reload();
      };
    const inform = () => channel?.postMessage("changed");
    window.addEventListener("session-ended", reset);
    window.addEventListener("session-changed", inform);
    return () => {
      window.removeEventListener("session-ended", reset);
      window.removeEventListener("session-changed", inform);
      channel?.close();
    };
  }, [client]);
  if (me.isPending) return <Loading />;
  if (me.error) return <Failure error={me.error} retry={me.refetch} />;
  const path = pathname.replace(/\/+$/, "");
  if (path === "/connect") return <Navigate replace to="/judges" />;
  if (path === "/evaluation")
    return <Navigate replace to="/judges/evaluation" />;
  const judging = path === "/judges" || path === "/judges/evaluation";
  const judgeReturn =
    hash === "#/judges" || hash === "#/judges/evaluation" ? hash : "";
  const destination = invitation || (judging ? "#" + path : judgeReturn);
  if (!me.data)
    return (
      <Routes>
        <Route path="/login" element={<Access key="login" />} />
        <Route path="/signup" element={<Access key="signup" signup />} />
        <Route
          path="*"
          element={<Navigate replace to={"/login" + destination} />}
        />
      </Routes>
    );
  if (!me.data.profile)
    return (
      <Routes>
        <Route
          path="/onboarding"
          element={<Preferences user={me.data} onboard />}
        />
        <Route
          path="*"
          element={<Navigate replace to={"/onboarding" + destination} />}
        />
      </Routes>
    );
  if (invitation && pathname !== "/groups")
    return <Navigate replace to={"/groups" + invitation} />;
  if (judging) return <Judges report={path === "/judges/evaluation"} />;
  if (judgeReturn && ["/login", "/signup", "/onboarding"].includes(path))
    return <Navigate replace to={judgeReturn.slice(1)} />;
  return <Shell user={me.data} />;
}
export const Health = lazy(() =>
  import("./App").then((m) => ({ default: m.App })),
);
