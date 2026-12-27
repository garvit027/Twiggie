import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { motion } from "framer-motion";
import {
  Check,
  ChevronDown,
  Clock3,
  Leaf,
  Mic,
  RefreshCw,
  Send,
  ShoppingBag,
  Sparkles,
  Square,
  Star,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { LiveOrders } from "./Personal";
import { useQuery } from "@tanstack/react-query";
import { notify, commerce, useMe, type Item } from "./api";
import { useGenie, type Message, type Trace } from "./chat";
import { FoodCard } from "./Food";
import { Failure, Loading, RequestTimer } from "./ui";
import { useVoice } from "./voice";

function Activity({ traces, tokens }: { traces: Trace[]; tokens?: number }) {
  return (
    <details className="activity" open>
      <summary>
        <strong>Genie Agent</strong> · Execution trace <ChevronDown size={16} />
      </summary>
      {traces.map((t) => (
        <details key={t.call} className="operation">
          <summary>
            <span className={t.state}>
              {t.state === "complete" ? (
                <Check />
              ) : t.state === "failed" ? (
                <X />
              ) : (
                <Clock3 />
              )}
            </span>
            <b>{t.tool}</b>
            <em>
              {t.state === "running"
                ? "Status unknown"
                : t.output?.status === "additional_approval_required"
                  ? "Approval required"
                  : t.state === "failed"
                    ? "Declined"
                    : typeof t.output?.items_count === "number"
                      ? t.output.items_count + " dishes"
                      : typeof t.output?.restaurants_count === "number"
                        ? t.output.restaurants_count + " restaurants"
                        : "Complete"}
            </em>
            <small>{t.elapsed_ms != null && t.elapsed_ms + " ms"}</small>
          </summary>
          <pre>
            {JSON.stringify({ inputs: t.inputs, output: t.output }, null, 2)}
          </pre>
        </details>
      ))}
      {tokens != null && <small>{tokens} model tokens</small>}
    </details>
  );
}

function Deck({ items }: { items: Item[] }) {
  const [expanded, show] = useState(false);
  return (
    <>
      <div className="deck">
        {items.slice(0, expanded ? items.length : 3).map((item) => (
          <FoodCard key={item.dish_id} item={item} />
        ))}
      </div>
      {items.length > 3 && !expanded && (
        <button className="text-link more" onClick={() => show(true)}>
          Show {items.length - 3} more dishes <ChevronDown size={15} />
        </button>
      )}
    </>
  );
}
function Bubble({
  message: m,
  initial,
}: {
  message: Message;
  initial: string;
}) {
  if (m.role === "user")
    return (
      <div className="bubble user">
        <span className="avatar">{initial}</span>
        <p>{m.content}</p>
      </div>
    );
  if (m.pending?.review) return null; // The checkout dialog owns this timer.
  const count = m.items?.length;
  return (
    <div className="answer">
      <div className="bubble bot">
        <span className="spark">
          <Sparkles />
        </span>
        {m.pending ? (
          <RequestTimer startedAt={m.pending.startedAt} />
        ) : m.error ? (
          <p className="chat-error" role="alert">
            {m.error}{" "}
            {!m.traces?.length && m.suggestMenus && (
              <>
                Try “Show dishes” or{" "}
                <Link className="underline" to="/explore">
                  explore menus
                </Link>
                .
              </>
            )}
          </p>
        ) : count ? (
          <p>
            Here {count === 1 ? "is a dish" : "are " + count + " dishes"} that
            match{count === 1 ? "es" : ""} your preferences.
          </p>
        ) : (
          <p>{m.content}</p>
        )}
      </div>
      {!!m.traces?.length && <Activity traces={m.traces} tokens={m.tokens} />}
      {!!count && <Deck items={m.items!} />}
      {m.restaurants?.map((s) => (
        <Link
          key={s.restaurant_id}
          className="restaurant-row"
          to={"/restaurant/" + s.restaurant_id}
        >
          <ShoppingBag />
          {s.name} · {s.cuisine} <Star size={15} />
          {s.rating}
        </Link>
      ))}
      {m.orderId && (
        <Link className="text-link" to={"/orders/" + m.orderId}>
          View order
        </Link>
      )}
    </div>
  );
}
function Suggestions() {
  const { data, error, refetch } = useQuery({
    queryKey: ["picks"],
    queryFn: ({ signal }) =>
      commerce<{ items: Item[]; meal_period: string }>(
        "recommend_dishes",
        { mode: "now" },
        signal,
      ),
    refetchInterval: 60000,
  });
  const [page, setPage] = useState(0);
  if (error) return <Failure error={error} retry={refetch} />;
  if (!data) return <Loading />;
  const names = new Set<string>();
  const unique = data.items.filter((d) => {
    const name = d.name.split(" (")[0]!;
    if (names.has(name)) return false;
    names.add(name);
    return true;
  });
  const items = unique.length >= 3 ? unique : data.items;
  const start = (page * 3) % Math.max(items.length, 1);
  if (!items.length)
    return (
      <div className="intro suggestions">
        <h2>No matches during current kitchen hours</h2>
        <Link to="/explore" className="text-link">
          Browse the full catalogue
        </Link>
      </div>
    );
  return (
    <section className="suggestions">
      <div className="spread">
        <h2>For {data.meal_period} today</h2>
        {items.length > 3 && (
          <button className="text-link" onClick={() => setPage((n) => n + 1)}>
            <RefreshCw size={15} />
            Other picks
          </button>
        )}
      </div>
      <Deck
        items={[...items.slice(start), ...items.slice(0, start)].slice(0, 3)}
      />
      <p className="photo-note">
        Illustrative images · Allergen information comes from the catalogue.
      </p>
    </section>
  );
}

function Composer() {
  const chat = useGenie();
  const [draft, setDraft] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const voice = useVoice(draft, (text) => {
    setDraft(text);
    input.current?.focus();
    notify("Review your transcript before sending.");
  });
  const listening = !!voice.status;
  function submit() {
    if (!draft.trim() || chat.busy || chat.loading || listening) return;
    void chat.send(draft.trim());
    setDraft("");
  }
  return (
    <div className="composer-area">
      {listening ? (
        <div
          className="quick text-[var(--orange)] text-sm font-semibold min-h-10"
          role="status"
        >
          <Mic size={16} />
          {voice.status}
        </div>
      ) : (
        <div className="quick">
          {[
            { Icon: Sparkles, label: "Show dishes", message: "Show dishes" },
            {
              Icon: Leaf,
              label: "Milder options",
              message: "Show mild dishes",
            },
            {
              Icon: Clock3,
              label: "Within 30 min",
              message: "Show dishes within 30 minutes",
            },
            {
              Icon: ShoppingBag,
              label: "Under ₹300",
              message: "Show dishes under ₹300",
            },
          ].map(({ Icon, label, message }) => (
            <button
              key={label}
              disabled={chat.busy || chat.loading}
              onClick={() => chat.send(message)}
            >
              <Icon size={16} />
              {label}
            </button>
          ))}
        </div>
      )}
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <textarea
          ref={input}
          aria-label="Message Genie"
          rows={1}
          placeholder={listening ? "Listening…" : "Ask Genie…"}
          readOnly={listening}
          maxLength={2000}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              submit();
            }
          }}
        />
        <button
          type="button"
          aria-label="Read Genie replies aloud"
          title={voice.readAloud ? "Mute replies" : "Read new replies aloud"}
          className="mic"
          aria-pressed={voice.readAloud}
          disabled={listening}
          onClick={voice.toggleOutput}
        >
          {voice.readAloud ? <Volume2 /> : <VolumeX />}
        </button>
        <button
          type="button"
          aria-label={listening ? "Stop listening" : "Voice input"}
          title={
            listening
              ? "Stop and review"
              : "Dictate with your browser. Audio may be processed remotely."
          }
          className="mic"
          aria-pressed={listening}
          disabled={!listening && (chat.busy || chat.loading)}
          onClick={voice.toggleInput}
        >
          {listening ? <Square /> : <Mic />}
        </button>
        <motion.button
          whileTap={{ scale: 0.92 }}
          className="send"
          aria-label="Send"
          disabled={!draft.trim() || chat.busy || chat.loading || listening}
        >
          <Send />
        </motion.button>
      </form>
    </div>
  );
}
export function Workspace() {
  const chat = useGenie();
  const user = useMe().data!;
  const log = useRef<HTMLDivElement>(null);
  const sticky = useRef(true);
  const previousLength = useRef(0);
  const last = chat.messages.at(-1);
  useEffect(() => {
    const el = log.current;
    if (!el) return;
    const newTurn = previousLength.current !== chat.messages.length;
    previousLength.current = chat.messages.length;
    if (!newTurn && !sticky.current) return;
    // A long recommendation should start at the user's question, not the final card.
    const lastUser = el
      .querySelectorAll(".bubble.user")
      .item(Math.floor(chat.messages.length / 2) - 1);
    const offset = lastUser
      ? lastUser.getBoundingClientRect().top -
        el.getBoundingClientRect().top +
        el.scrollTop
      : 0;
    el.scrollTop =
      chat.messages.length <= 2 && el.scrollHeight - el.clientHeight < 100
        ? 0
        : Math.max(0, offset - 12);
  }, [
    chat.messages.length,
    last?.content,
    last?.items?.length,
    last?.traces?.length,
    chat.id,
  ]);
  return (
    <section className="workspace">
      <div
        className="flow"
        ref={log}
        onScroll={(e) => {
          const el = e.currentTarget;
          sticky.current =
            el.scrollHeight - el.clientHeight - el.scrollTop < 100;
        }}
      >
        <header className="welcome">
          <h1>
            What are you <span>craving?</span>
          </h1>
          <p>
            Tell me what you’re in the mood for — I’ll find the best food for
            you.
          </p>
        </header>
        {chat.loading ? (
          <Loading />
        ) : chat.error ? (
          <Failure error={chat.error} retry={() => chat.select(null)} />
        ) : chat.messages.length ? (
          <div role="log" aria-label="Conversation" className="messages">
            {chat.messages.map((m, i) => (
              <Bubble
                key={i}
                message={m}
                initial={user.email[0]!.toUpperCase()}
              />
            ))}
          </div>
        ) : (
          <Suggestions />
        )}
      </div>
      <LiveOrders />
      <Composer />
    </section>
  );
}
