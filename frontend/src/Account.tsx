import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Check,
  ChevronDown,
  Eye,
  EyeOff,
  Leaf,
  LogOut,
  MapPin,
  ShieldCheck,
  Drumstick,
  Egg,
  Sprout,
} from "lucide-react";
import {
  api,
  post,
  allergens,
  diets,
  foodLabel,
  notify,
  type User,
} from "./api";
import { Logo } from "./ui";

function Password() {
  const [shown, toggle] = useState(false);
  return (
    <div className="password-field">
      <label htmlFor="password">Password</label>
      <span className="password">
        <input
          id="password"
          name="password"
          minLength={8}
          maxLength={128}
          autoComplete={
            location.pathname === "/signup"
              ? "new-password"
              : "current-password"
          }
          type={shown ? "text" : "password"}
          required
          placeholder="At least 8 characters"
        />
        <button
          type="button"
          aria-label={shown ? "Hide password" : "Show password"}
          className="icon-btn"
          onClick={() => toggle(!shown)}
        >
          {shown ? <EyeOff /> : <Eye />}
        </button>
      </span>
    </div>
  );
}
export function Access({ signup = false }: { signup?: boolean }) {
  const { hash } = useLocation();
  const client = useQueryClient();
  const mutation = useMutation({
    gcTime: 0,
    mutationFn: (form: FormData) =>
      api<User>(
        signup ? "/auth/signup" : "/auth/login",
        post(Object.fromEntries(form)),
      ),
    onSuccess: (user) => {
      sessionStorage.removeItem("twiggy.thread");
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      client.setQueryData(["me"], user);
      window.dispatchEvent(new Event("session-changed"));
    },
  });
  return (
    <main className="access">
      <section>
        <Logo />
        <form
          className="form access-form"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate(new FormData(e.currentTarget));
          }}
        >
          <div>
            <h1>{signup ? "Create account" : "Welcome back"}</h1>
            <p>
              {signup
                ? "Tell Genie what you love. Find your next meal."
                : "Sign in to pick up where you left off."}
            </p>
          </div>
          <label>
            Email
            <input
              name="email"
              autoComplete="email"
              required
              type="email"
              placeholder="you@example.com"
            />
          </label>
          <Password />
          {mutation.error && (
            <p className="form-error" role="alert">
              {mutation.error.message}
            </p>
          )}
          <button className="primary" disabled={mutation.isPending}>
            {mutation.isPending
              ? "One moment…"
              : signup
                ? "Create account"
                : "Sign in"}{" "}
            <ArrowRight />
          </button>
          <div className="flip">
            {signup ? "Already have an account?" : "New to Twiggy Genie?"}{" "}
            <Link replace to={(signup ? "/login" : "/signup") + hash}>
              {signup ? "Sign in" : "Create account"}
            </Link>
          </div>
        </form>
        <p className="simulation">
          <ShieldCheck size={16} /> Simulated ordering · No real payments or
          deliveries
        </p>
      </section>
      <aside aria-label="Illustrative Indian meal">
        <div>
          <h2>
            Good food.
            <br />
            <em>Just ask Genie.</em>
          </h2>
          <p>Discover dishes that fit your tastes, diet and budget.</p>
        </div>
      </aside>
    </main>
  );
}
const dietIcons = [Leaf, Sprout, Egg, Drumstick];
export function Preferences({
  user,
  onboard = false,
}: {
  user: User;
  onboard?: boolean;
}) {
  const { hash } = useLocation();
  const profile = user.profile;
  const client = useQueryClient(),
    navigate = useNavigate();
  const [diet, setDiet] = useState(profile?.diet ?? "");
  const [labels, setLabels] = useState(profile?.allergens ?? []);
  const save = useMutation({
    mutationFn: (values: FormData) =>
      api<User>("/me", {
        ...post({
          email: values.get("email") || user.email,
          city: values.get("city"),
          address: values.get("address"),
          budget: Number(values.get("budget")),
          diet,
          allergens: labels,
        }),
        method: "PUT",
      }),
    onSuccess: async (data) => {
      sessionStorage.removeItem("twiggy.thread");
      client.setQueryData(["me"], data);
      window.dispatchEvent(new Event("session-changed"));
      await client.invalidateQueries({
        predicate: (q) =>
          ["catalogue", "cart", "picks"].includes(String(q.queryKey[0])),
      });
      if (onboard && hash !== "#/judges" && hash !== "#/judges/evaluation")
        navigate(hash.startsWith("#join=") ? "/groups" + hash : "/", {
          replace: true,
        });
      else if (!onboard) {
        window.dispatchEvent(new Event("profile-saved"));
        notify("Preferences saved");
      }
    },
  });
  const logout = useMutation({
    mutationFn: () => api("/auth/logout", post()),
    onSuccess: () => {
      window.dispatchEvent(new Event("session-changed"));
      window.dispatchEvent(new Event("session-ended"));
    },
    onError: (e) => {
      if (!onboard) notify(e.message, true);
    },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    save.mutate(new FormData(e.currentTarget));
  }
  return (
    <div className={onboard ? "setup" : "settings"}>
      {onboard && <Logo />}
      <form className="form preferences" onSubmit={submit}>
        <header>
          <h1>{onboard ? "Let’s make it yours" : "Your preferences"}</h1>
          <p>
            {onboard
              ? "Set your food preferences before your first chat."
              : "Changes apply to your next chat and invalidate open previews."}
          </p>
        </header>
        {!onboard && (
          <label>
            Email
            <input
              autoComplete="email"
              name="email"
              type="email"
              required
              defaultValue={user.email}
            />
          </label>
        )}
        <fieldset>
          <legend>Dietary preference</legend>
          <div className="diet-options">
            {Object.entries(diets).map(([key, label], i) => {
              const Icon = dietIcons[i]!;
              return (
                <label key={key}>
                  <input
                    className="sr-only"
                    type="radio"
                    value={key}
                    name="diet"
                    checked={diet === key}
                    required
                    onChange={() => setDiet(key)}
                  />
                  <Icon />
                  {label}
                </label>
              );
            })}
          </div>
        </fieldset>
        <fieldset>
          <legend>Food allergies</legend>
          <p>
            Select everything to exclude. Only listed allergens can be checked.
          </p>
          <div className="choices">
            {allergens.map((label) => (
              <button
                type="button"
                key={label}
                aria-pressed={labels.includes(label)}
                onClick={() =>
                  setLabels(
                    labels.includes(label)
                      ? labels.filter((x) => x !== label)
                      : [...labels, label],
                  )
                }
              >
                {labels.includes(label) && <Check size={14} />}
                {foodLabel(label)}
              </button>
            ))}
          </div>
        </fieldset>
        <div className="fields">
          <label>
            City
            <span className="city-field">
              <MapPin size={16} />
              <select required name="city" defaultValue={profile?.city || ""}>
                <option value="" disabled>
                  Choose a city
                </option>
                {[
                  "Bengaluru",
                  "Chennai",
                  "Delhi",
                  "Hyderabad",
                  "Mumbai",
                  "Pune",
                ].map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
              <ChevronDown size={16} />
            </span>
          </label>
          <label>
            Budget (₹)
            <input
              type="number"
              required
              min="1"
              max="1000000000"
              name="budget"
              defaultValue={profile?.budget}
              placeholder="Per order"
            />
          </label>
        </div>
        <label>
          Delivery address
          <input
            autoComplete="street-address"
            name="address"
            required
            maxLength={500}
            defaultValue={profile?.address}
            placeholder="Building, street and neighbourhood"
          />
        </label>
        {onboard && logout.error && (
          <div role="alert" className="form-error">
            {logout.error.message}
          </div>
        )}
        {save.error && (
          <div role="alert" className="form-error">
            {save.error.message}
          </div>
        )}
        <div className="spread">
          <button
            type="button"
            className="danger row"
            disabled={logout.isPending || save.isPending}
            onClick={() => logout.mutate()}
          >
            <LogOut size={18} />
            Log out
          </button>
          <button className="primary" disabled={save.isPending}>
            {save.isPending
              ? "Saving…"
              : onboard
                ? "Start exploring"
                : "Save changes"}{" "}
            <ArrowRight size={18} />
          </button>
        </div>
      </form>
    </div>
  );
}
