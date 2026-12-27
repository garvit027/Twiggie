import {
  ArrowLeft,
  ArrowRight,
  ChefHat,
  ChevronDown,
  Clock3,
  MapPin,
  Plus,
  Search,
  Bike,
  SlidersHorizontal,
  Star,
  Store,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import {
  allergens,
  money,
  foodLabel,
  useCatalogue,
  useMe,
  type Item,
  type Shop,
} from "./api";
import { FoodCard, FoodImage } from "./Food";
import { Failure, Loading } from "./ui";
import "./browse.css";

const PAGE_SIZE = 12;
const diets = [
  ["veg", "Vegetarian"],
  ["jain", "Jain-friendly"],
  ["egg", "Egg dishes"],
  ["nonveg", "Non-vegetarian"],
] as const;

// Browse controls can only narrow the menu already authorised by the server.
function inGroup(item: Item, group: string) {
  if (group === "jain") return item.jain_friendly;
  if (group === "mild") return item.spice_level === 1 || item.spice_level === 2;
  if (group === "spicy") return item.spice_level >= 4;
  return !group || item.veg_type === group;
}

function useBrowseParams() {
  const [initial, setURL] = useSearchParams();
  // Router transitions can lag a keystroke. Keep controlled fields synchronous,
  // and replace the current history entry so a refresh restores the same view.
  const [params, setParams] = useState(initial);
  function update(next: URLSearchParams) {
    setParams(next);
    setURL(next, { replace: true, preventScrollReset: true });
  }
  function change(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (key !== "page") next.delete("page");
    if (value) next.set(key, value);
    else next.delete(key);
    update(next);
  }
  return {
    get: (key: string) => params.get(key) ?? "",
    change,
    clear: () => {
      const next = new URLSearchParams();
      if (params.get("view") === "restaurants") next.set("view", "restaurants");
      update(next);
    },
  };
}

type Options = ReturnType<typeof useBrowseParams>;

function SearchBox({ options, menu }: { options: Options; menu?: boolean }) {
  const label = menu ? "Search this menu" : "Search dishes or restaurants";
  return (
    <label className="browse-search">
      <Search size={20} aria-hidden />
      <input
        type="search"
        aria-label={label}
        placeholder={label}
        maxLength={120}
        value={options.get("q")}
        onChange={(e) => options.change("q", e.target.value)}
      />
    </label>
  );
}

function Filters({
  options,
  exclude,
  saved,
}: {
  options: Options;
  exclude: string[];
  saved: string[];
}) {
  const { get, change } = options;
  return (
    <div className="browse-filters" id="catalogue-filters">
      <div className="browse-fields">
        <label>
          Diet
          <select
            aria-label="Diet"
            value={get("diet")}
            onChange={(e) => change("diet", e.target.value)}
          >
            <option value="">All eligible dishes</option>
            {diets.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Minimum rating
          <select
            value={get("rating")}
            onChange={(e) => change("rating", e.target.value)}
          >
            <option value="">Any rating</option>
            {[3.5, 4, 4.5].map((value) => (
              <option key={value} value={value}>
                {value.toFixed(1)} or higher
              </option>
            ))}
          </select>
        </label>
        <label>
          Delivery time
          <select
            value={get("eta")}
            onChange={(e) => change("eta", e.target.value)}
          >
            <option value="">Any time</option>
            {[25, 30, 35, 40].map((value) => (
              <option key={value} value={value}>
                Within {value} min
              </option>
            ))}
          </select>
        </label>
        {["min", "max"].map((key) => (
          <label key={key}>
            {key === "min" ? "Min price" : "Max price"} (₹)
            <input
              type="number"
              min="0"
              step="0.01"
              inputMode="decimal"
              placeholder={key === "min" ? "0" : "Any"}
              value={get(key)}
              onChange={(e) => change(key, e.target.value)}
            />
          </label>
        ))}
      </div>
      <fieldset>
        <legend>Exclude dishes listing these allergens</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          {allergens.map((name) => (
            <label key={name}>
              <input
                type="checkbox"
                disabled={saved.includes(name)}
                checked={saved.includes(name) || exclude.includes(name)}
                onChange={(e) =>
                  change(
                    "exclude",
                    (e.target.checked
                      ? [...exclude, name]
                      : exclude.filter((a) => a !== name)
                    ).join(","),
                  )
                }
              />
              {foodLabel(name)}
            </label>
          ))}
        </div>
        {saved.length > 0 && (
          <p>
            Saved allergy exclusions stay on. Change them in{" "}
            <Link to="/profile">Profile</Link>.
          </p>
        )}
      </fieldset>
    </div>
  );
}

function Rating({ value }: { value: number }) {
  return (
    <span className="browse-rating">
      <Star fill="currentColor" size={15} aria-hidden />
      <span>
        <span className="sr-only">Rated </span>
        {value.toFixed(1)}
        <span className="sr-only"> out of 5</span>
      </span>
    </span>
  );
}

function Availability({ shop }: { shop: Shop }) {
  return (
    <span className={shop.is_open ? "browse-open" : "browse-closed"}>
      {shop.is_open ? "Open" : "Closed"}
    </span>
  );
}

function Empty({
  title,
  hint,
  reset,
}: {
  title: string;
  hint: string;
  reset?: () => void;
}) {
  return (
    <div className="browse-empty">
      <ChefHat size={36} aria-hidden />
      <h2>{title}</h2>
      <p>{hint}</p>
      {reset && (
        <button className="browse-pill" type="button" onClick={reset}>
          Clear filters
        </button>
      )}
    </div>
  );
}

function dishName(item: Item) {
  return item.name.split(" (")[0] ?? item.name;
}

// The catalogue contains multiple portions and restaurants for the same dish.
// Put the highest-rated listing of each dish first without hiding any variants.
function diversePicks(items: Item[]) {
  const seen = new Set<string>();
  const first: Item[] = [];
  const variants: Item[] = [];
  for (const item of items) {
    const base = dishName(item);
    (seen.has(base) ? variants : first).push(item);
    seen.add(base);
  }
  return first.concat(variants);
}

function StoreCard({ shop, menu }: { shop: Shop; menu: Item[] }) {
  const [first] = menu;
  const second =
    first && menu.find((item) => dishName(item) !== dishName(first));
  return (
    <Link to={`/restaurant/${shop.restaurant_id}`} className="browse-shop">
      <div className="browse-photos" aria-hidden>
        {first ? <FoodImage item={first} /> : <Store size={42} />}
        {second && <FoodImage item={second} />}
      </div>
      <div className="browse-shop-body">
        <div className="flex items-center justify-between gap-3">
          <h3>{shop.name}</h3>
          <ArrowRight size={18} aria-hidden className="shrink-0" />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Rating value={shop.rating} />
          {shop.cuisine}
          <Availability shop={shop} />
        </div>
      </div>
    </Link>
  );
}

function MatchGrid({
  options,
  items,
  shops,
}: {
  options: Options;
  items: Item[];
  shops?: Shop[];
}) {
  const grid = useRef<HTMLDivElement>(null);
  const rows = shops ?? items;
  const page = Math.max(1, Math.floor(Number(options.get("page"))) || 1);
  const visible = page * PAGE_SIZE;
  if (!rows.length) {
    return (
      <Empty
        title={shops ? "No restaurants found" : "No dishes found"}
        hint="Try a different search or clear your filters. Your saved preferences still apply."
        reset={options.clear}
      />
    );
  }
  return (
    <>
      <div ref={grid} className="browse-grid">
        {shops
          ? shops
              .slice(0, visible)
              .map((shop) => (
                <StoreCard
                  key={shop.restaurant_id}
                  shop={shop}
                  menu={items.filter(
                    (item) => item.restaurant_id === shop.restaurant_id,
                  )}
                />
              ))
          : items
              .slice(0, visible)
              .map((item) => <FoodCard key={item.dish_id} item={item} />)}
      </div>
      <p className="photo-note">
        Illustrative images · Allergen information comes from the catalogue.
      </p>
      {rows.length > visible && (
        <button
          className="browse-more browse-pill"
          type="button"
          onClick={(e) => {
            options.change("page", String(page + 1));
            // Keep keyboard users at the start of the newly revealed results.
            if (!e.detail)
              requestAnimationFrame(() => {
                const next = grid.current?.children[visible];
                (next instanceof HTMLAnchorElement
                  ? next
                  : next?.querySelector("a")
                )?.focus();
              });
          }}
        >
          <Plus size={17} aria-hidden />
          Show more
        </button>
      )}
    </>
  );
}

export function Explore() {
  const catalogue = useCatalogue();
  const profile = useMe().data?.profile;
  const options = useBrowseParams();
  if (catalogue.error)
    return (
      <Failure error={catalogue.error} retry={() => catalogue.refetch()} />
    );
  if (!catalogue.data) return <Loading />;

  const { get, change } = options;
  const { items, restaurants } = catalogue.data;
  const city = profile?.city ?? restaurants[0]?.city;
  const cuisine = get("cuisine");
  const cuisines = [...new Set(restaurants.map((r) => r.cuisine))].sort();
  const q = get("q").trim().toLowerCase();
  const showShops = get("view") === "restaurants";
  const exclude = get("exclude").split(",").filter(Boolean);
  const itemFilters =
    ["diet", "eta", "min", "max"].filter((key) => get(key)).length +
    exclude.length;
  const count = itemFilters + Number(Boolean(get("rating")));
  const minPrice = Math.round(Number(get("min")) * 100);
  const maxPrice = get("max") ? Math.round(Number(get("max")) * 100) : Infinity;
  const invalid = !(minPrice >= 0 && minPrice <= maxPrice);
  const rating = Number(get("rating"));
  const matches = items.filter(
    (item) =>
      (!cuisine || item.cuisine === cuisine) &&
      `${item.name} ${item.restaurant_name} ${item.cuisine}`
        .toLowerCase()
        .includes(q) &&
      inGroup(item, get("diet")) &&
      !item.allergens.some((a) => exclude.includes(a)) &&
      item.price_paise >= minPrice &&
      item.price_paise <= maxPrice &&
      (!get("eta") || item.eta_minutes <= Number(get("eta"))),
  );
  let dishes = matches.filter((d) => d.rating >= rating);
  if (get("sort") === "eta")
    dishes.sort((a, b) => a.eta_minutes - b.eta_minutes);
  else if (get("sort") === "price")
    dishes.sort((a, b) => a.price_paise - b.price_paise);
  else {
    dishes.sort((a, b) => b.rating - a.rating);
    if (!get("sort")) dishes = diversePicks(dishes);
  }

  // Keep closed venues discoverable by name. Item-specific filters require
  // an actual eligible menu match from that restaurant.
  const ids = new Set(matches.map((d) => d.restaurant_id));
  const shops = restaurants
    .filter(
      (shop) =>
        shop.rating >= rating &&
        (ids.has(shop.restaurant_id) ||
          (!itemFilters &&
            (!cuisine || shop.cuisine === cuisine) &&
            `${shop.name} ${shop.cuisine}`.toLowerCase().includes(q))),
    )
    .sort(
      (a, b) => Number(b.is_open) - Number(a.is_open) || b.rating - a.rating,
    );
  const expanded = Boolean(get("filters"));

  return (
    <div className="browse">
      <div className="browse-heading">
        <div>
          <h1>
            Explore <span>{city}</span>
          </h1>
          {profile && (
            <p>
              Filtered by your preferences and {money(profile.budget * 100)}{" "}
              budget.
            </p>
          )}
        </div>
        <SearchBox options={options} />
      </div>
      <div className="browse-cuisines" role="group" aria-label="Cuisine">
        {["", ...cuisines].map((name) => {
          const photo = name && items.find((d) => d.cuisine === name);
          return (
            <button
              key={name}
              type="button"
              aria-pressed={name === cuisine}
              onClick={() => change("cuisine", name === cuisine ? "" : name)}
            >
              <span aria-hidden>
                {photo ? (
                  <FoodImage item={photo} />
                ) : name ? (
                  <ChefHat size={24} />
                ) : (
                  <UtensilsCrossed size={24} />
                )}
              </span>
              {name || "All cuisines"}
            </button>
          );
        })}
      </div>
      <div className="browse-toolbar">
        <div role="group" aria-label="Result type" className="browse-views">
          <button
            type="button"
            aria-pressed={!showShops}
            onClick={() => change("view", "")}
          >
            Dishes <small>{dishes.length}</small>
          </button>
          <button
            type="button"
            aria-pressed={showShops}
            onClick={() => change("view", "restaurants")}
          >
            Restaurants <small>{shops.length}</small>
          </button>
        </div>
        <div className="browse-actions">
          {!showShops && (
            <label className="browse-sort">
              <select
                aria-label="Sort by"
                value={get("sort")}
                onChange={(e) => change("sort", e.target.value)}
              >
                <option value="">Top picks</option>
                <option value="rating">Top rated</option>
                <option value="price">Lowest price</option>
                <option value="eta">Fastest delivery</option>
              </select>
              <ChevronDown size={15} aria-hidden />
            </label>
          )}
          <button
            className="browse-pill"
            type="button"
            aria-expanded={expanded}
            aria-controls={expanded ? "catalogue-filters" : undefined}
            onClick={() => change("filters", expanded ? "" : "1")}
          >
            <SlidersHorizontal size={15} aria-hidden /> Filters {count || ""}
          </button>
          {(count > 0 || q || cuisine) && (
            <button
              type="button"
              className="browse-clear"
              onClick={options.clear}
            >
              <X size={14} aria-hidden />
              Reset
            </button>
          )}
        </div>
      </div>
      {expanded && (
        <Filters
          options={options}
          exclude={exclude}
          saved={profile?.allergens ?? []}
        />
      )}
      <span className="sr-only" role="status">
        {showShops ? `${shops.length} restaurants` : `${dishes.length} dishes`}
      </span>
      {invalid ? (
        <p className="browse-error" role="alert">
          Use positive prices or zero. The maximum must be at least the minimum.
        </p>
      ) : !restaurants.length ? (
        <Empty
          title="No restaurants here yet"
          hint="Check your delivery city in your profile."
        />
      ) : !items.length && !showShops ? (
        <Empty
          title="No eligible dishes right now"
          hint="No open restaurant has a dish within your saved preferences and budget. Check back later or review your profile."
        />
      ) : (
        <MatchGrid
          options={options}
          items={showShops ? matches : dishes}
          shops={showShops ? shops : undefined}
        />
      )}
    </div>
  );
}

export function Restaurant() {
  const { id } = useParams();
  const catalogue = useCatalogue();
  const options = useBrowseParams();
  if (catalogue.error)
    return (
      <Failure error={catalogue.error} retry={() => catalogue.refetch()} />
    );
  if (!catalogue.data) return <Loading />;
  const shop = catalogue.data.restaurants.find((s) => s.restaurant_id === id);
  const back = (
    <Link className="browse-back" to="/explore">
      <ArrowLeft size={17} aria-hidden />
      Explore
    </Link>
  );
  if (!shop)
    return (
      <div className="browse">
        {back}
        <Empty
          title="Restaurant unavailable"
          hint="This restaurant isn’t listed for your delivery city."
        />
      </div>
    );
  const menu = catalogue.data.items.filter((d) => d.restaurant_id === id);
  const times = menu.map((item) => item.eta_minutes);
  const min = Math.min(...times);
  const max = Math.max(...times);
  const categories = [
    ["", "Full menu"],
    ...diets,
    ["mild", "Mild"],
    ["spicy", "Spicy"],
  ] as const;
  const q = options.get("q").trim().toLowerCase();
  const matches = menu.filter(
    (d) => d.name.toLowerCase().includes(q) && inGroup(d, options.get("group")),
  );
  return (
    <div className="browse">
      {back}
      <div className="browse-venue">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <Availability shop={shop} />
            <Rating value={shop.rating} />
          </div>
          <h1>{shop.name}</h1>
          <div className="browse-facts">
            {shop.cuisine}
            <span aria-label={`Price band ${shop.price_band}`}>
              {"₹".repeat(shop.price_band)}
            </span>
            <span>
              <MapPin size={16} aria-hidden />
              {shop.city}
            </span>
            {shop.opens_at && shop.closes_at && (
              <span>
                <Clock3 size={16} aria-hidden />
                {shop.opens_at.slice(0, 5)}–{shop.closes_at.slice(0, 5)}
                {shop.closes_at < shop.opens_at && " next day"}
              </span>
            )}
            {menu.length > 0 && (
              <span>
                <Bike size={16} aria-hidden />
                {min === max ? min : `${min}–${max}`} min
              </span>
            )}
          </div>
        </div>
        {menu[3] && (
          <div className="browse-hero" aria-hidden>
            <FoodImage item={menu[3]} />
          </div>
        )}
      </div>
      {!shop.is_open ? (
        <Empty
          title="This kitchen is closed"
          hint="Explore other restaurants open in your city."
        />
      ) : !menu.length ? (
        <Empty
          title="No matching menu items"
          hint="This kitchen has no available dishes that fit your saved preferences and budget."
        />
      ) : (
        <>
          <div className="browse-heading">
            <h2>
              Menu{" "}
              <small role="status">
                {matches.length} {matches.length === 1 ? "dish" : "dishes"}
              </small>
            </h2>
            <SearchBox options={options} menu />
          </div>
          <div
            className="browse-groups"
            role="group"
            aria-label="Menu categories"
          >
            {categories
              .filter(([key]) => menu.some((item) => inGroup(item, key)))
              .map(([key, label]) => (
                <button
                  type="button"
                  key={key}
                  className="browse-pill"
                  aria-pressed={key === options.get("group")}
                  onClick={() => options.change("group", key)}
                >
                  {label}
                </button>
              ))}
          </div>
          <MatchGrid options={options} items={matches} />
        </>
      )}
    </div>
  );
}
