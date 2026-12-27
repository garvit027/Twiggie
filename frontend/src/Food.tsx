import { useEffect } from "react";
import {
  Check,
  Clock3,
  Leaf,
  Plus,
  Star,
  Drumstick,
  Egg,
  Utensils,
} from "lucide-react";
import { Link } from "react-router";
import { motion } from "framer-motion";
import { useIsMutating } from "@tanstack/react-query";
import { foodLabel, money, useEdit, type Item } from "./api";

// Each atlas contains four rows of four illustrative food photographs.
const photos = [
  "masala dosa",
  "veg hakka noodles",
  "paneer butter masala",
  "veg dum biryani",
  "chole bhature",
  "chicken kathi roll",
  "dal makhani",
  "paneer tikka salad",
  "gulab jamun",
  "idli sambar",
  "kadai paneer",
  "hyderabadi chicken biryani",
  "pani puri",
  "chilli paneer",
  "quinoa salad",
  "vada pav",
  "butter chicken",
  "egg biryani",
  "fish fry",
  "chocolate brownie",
  "peanut chikki",
  "rasmalai",
  "veg thali",
  "bhel puri",
  "aloo paratha",
  "prawn curry",
  "pav bhaji",
  "crab masala",
  "rogan josh",
  "grilled chicken bowl",
  "rava upma",
  "lemon rice",
  "veg manchurian",
  "chettinad chicken",
  "dabeli",
  "egg fried rice",
  "fruit custard",
  "jeera rice",
  "kung pao chicken",
  "medu vada",
  "millet khichdi",
  "mutton biryani",
  "mysore masala dosa",
  "paneer biryani",
  "schezwan fried rice",
  "sprouts chaat",
];
export function FoodImage({ item }: { item: { name: string } }) {
  const index = photos.indexOf(item.name.toLowerCase().split(" (")[0]!);
  if (index < 0)
    return (
      <div
        className="food-image food-placeholder"
        role="img"
        aria-label={"No photo for " + item.name}
      >
        <Utensils size={22} />
      </div>
    );
  const n = index;
  return (
    <div
      role="img"
      aria-label={"Illustrative image for " + item.name}
      title="Generated illustration · actual dish may differ"
      className="food-image"
    >
      <span
        style={{
          backgroundImage: `url(/food/menu-${Math.floor(n / 16) + 1}.jpg)`,
          backgroundPosition: `${((n % 4) * 100) / 3}% ${((Math.floor(n / 4) % 4) * 100) / 3}%`,
        }}
      />
    </div>
  );
}
export function Diet({ item }: { item: Item }) {
  const [Icon, name] =
    item.veg_type === "veg"
      ? ([Leaf, item.jain_friendly ? "Jain-friendly" : "Vegetarian"] as const)
      : item.veg_type === "egg"
        ? ([Egg, "Egg"] as const)
        : ([Drumstick, "Non-veg"] as const);
  return (
    <span className="tag">
      <Icon size={13} />
      {name}
    </span>
  );
}
function Heat({ level }: { level: number }) {
  const name = level ? "Spice " + level + " of 5" : "Spice unknown";
  return (
    <span className="heat" role="img" aria-label={name} title={name}>
      {[1, 3, 5].map((n) => (
        <svg
          key={n}
          width="13"
          height="18"
          viewBox="0 0 14 18"
          fill={level >= n ? "var(--brand)" : "#e8ded1"}
        >
          <path d="M1 16Q7 13 7 6Q9 3 13 6C13 13 6 17 1 16" />
          <path
            d="M10 5L11 1"
            stroke={level >= n ? "#647b3b" : "#b7b7a9"}
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      ))}
    </span>
  );
}
export function FoodCard({ item }: { item: Item }) {
  const edit = useEdit(),
    working = useIsMutating({ mutationKey: ["edit"] });
  const added = edit.isSuccess;
  const reset = edit.reset;
  useEffect(() => {
    if (!added) return;
    const t = setTimeout(() => reset(), 1600);
    return () => clearTimeout(t);
  }, [added, reset]);
  return (
    <article className="food-card">
      <div className="dish-shot">
        <FoodImage item={item} />
        <span className="rating">
          <Star size={12} fill="currentColor" />
          {item.rating.toFixed(1)}
        </span>
      </div>
      <div className="dish-body">
        <div className="spread start">
          <h3>{item.name}</h3>
          <Heat level={item.spice_level} />
        </div>
        <Link
          className="kitchen"
          to={"/restaurant/" + encodeURIComponent(item.restaurant_id)}
        >
          {item.restaurant_name}
        </Link>
        <div className="row dish-meta">
          <strong>{money(item.price_paise)}</strong>
          <Clock3 size={14} />
          {item.eta_minutes} min
        </div>
        <p className="allergy">
          Allergens ·{" "}
          {item.allergens.map(foodLabel).join(", ") || "None listed"}
        </p>
        <div className="spread dish-foot">
          <Diet item={item} />
          <motion.button
            whileTap={{ scale: 0.95 }}
            className="add"
            type="button"
            disabled={!!working}
            onClick={() => edit.mutate({ op: "add_to_cart", id: item.dish_id })}
          >
            {added ? <Check size={16} /> : <Plus size={16} />}
            {edit.isPending ? "Adding…" : added ? "Added" : "Add"}
          </motion.button>
        </div>
      </div>
    </article>
  );
}
