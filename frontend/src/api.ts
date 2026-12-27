import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { create } from "zustand";

export const diets: Record<string, string> = {
  veg: "Vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
  nonveg: "Non-vegetarian",
};
export const allergens = [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "tree_nut",
  "shellfish",
  "soy",
];
export const foodLabel = (s: string) =>
  s.replace("_", " ").replace(/^./, (c) => c.toUpperCase());
export const money = (n: number) =>
  "₹" +
  (n / 100).toLocaleString("en-IN", {
    minimumFractionDigits: n % 100 ? 2 : 0,
    maximumFractionDigits: 2,
  });
export type Profile = {
  city: string;
  address: string;
  diet: string;
  allergens: string[];
  budget: number;
};
export type User = { email: string; profile: Profile | null };
export type Shop = {
  restaurant_id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  is_open: boolean;
  price_band: number;
  opens_at: string | null;
  closes_at: string | null;
};
export type Item = {
  dish_id: string;
  name: string;
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string;
  price_paise: number;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  prep_minutes: number;
  spice_level: number;
  rating: number;
  eta_minutes: number;
};
export type Line = Item & { quantity: number };
export type Cart = {
  group_id?: string;
  items: Line[];
  total_paise: number;
  budget_paise?: number;
  delivery_paise?: number;
  eta_minutes?: number;
  cart_id?: string;
  cart_version?: number;
};
export type Order = {
  order_id: string;
  restaurant_name: string;
  status: string;
  address: string | null;
  city: string;
  created_at: string;
  eta_minutes: number;
  total_paise: number;
  items: Pick<Line, "dish_id" | "quantity" | "name" | "price_paise">[];
  events: { status: string; created_at: string }[];
};
export type Thread = { id: string; title: string };
type UI = {
  panel: "cart" | "nav" | null;
  notice: { text: string; error: boolean } | null;
};
export const useUI = create<UI>(() => ({ panel: null, notice: null }));
export function panel(panel: UI["panel"]) {
  useUI.setState((state) => ({
    panel,
    notice: panel && !state.notice?.error ? null : state.notice,
  }));
}
export function notify(text: string, error = false) {
  useUI.setState({ notice: { text, error } });
}
export class ApiError extends Error {
  status: number;
  constructor(status: number, reason: string) {
    super(reason);
    this.status = status;
  }
}

export async function request(path: string, options: RequestInit = {}) {
  const response = await fetch("/api" + path, {
    ...options,
    cache: "no-store",
    credentials: "same-origin",
    headers: {
      "X-Twiggy": "web",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (response.status === 401 && !path.startsWith("/auth/") && path !== "/me")
      window.dispatchEvent(new Event("session-ended"));
    throw new ApiError(
      response.status,
      typeof body?.detail === "string"
        ? body.detail
        : "We couldn’t complete this request. Try again.",
    );
  }
  return response;
}
export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await request(path, options);
  return response.status === 204 ? (undefined as T) : await response.json();
}
export function post(body: unknown = {}) {
  return { method: "POST", body: JSON.stringify(body) };
}
export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async ({ signal }) => {
      try {
        return await api<User>("/me", { signal });
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: 60000,
  });
}
export function useCatalogue() {
  return useQuery({
    queryKey: ["catalogue"],
    queryFn: ({ signal }) =>
      api<{ items: Item[]; restaurants: Shop[] }>("/catalogue", { signal }),
    staleTime: 60000,
  });
}
export function useOrders() {
  return useQuery({
    queryKey: ["orders"],
    queryFn: ({ signal }) => api<Order[]>("/orders", { signal }),
    refetchInterval: 30000,
  });
}
export function useHistory() {
  return useQuery({
    queryKey: ["history"],
    queryFn: ({ signal }) => api<Thread[]>("/conversations", { signal }),
  });
}
export async function commerce<T>(
  name: string,
  body: unknown = {},
  signal?: AbortSignal,
) {
  const result = await api<
    T & { ok: boolean; error?: { reason: string; action: string } }
  >(`/commerce/${name}`, { ...post(body), signal });
  if (!result.ok)
    throw new Error(
      result.error
        ? [result.error.reason, result.error.action].join(" ")
        : "The change was declined.",
    );
  return result;
}
export function useCart() {
  return useQuery({
    queryKey: ["cart"],
    queryFn: ({ signal }) => commerce<Cart>("view_cart", {}, signal),
    refetchInterval: 30000,
  });
}
export function useEdit() {
  const client = useQueryClient();
  return useMutation({
    mutationKey: ["edit"],
    scope: { id: "cart" },
    mutationFn: ({
      op,
      id,
      quantity,
    }: {
      op: "add_to_cart" | "update_cart_item" | "remove_cart_item";
      id: string;
      quantity?: number;
    }) => {
      const thread = sessionStorage.getItem("twiggy.thread");
      const suffix =
        thread && op !== "remove_cart_item"
          ? "?conversation_id=" + encodeURIComponent(thread)
          : "";
      return commerce<Cart>(op + suffix, { dish_id: id, quantity });
    },
    onMutate: () => client.cancelQueries({ queryKey: ["cart"] }),
    onSuccess: (cart, { op }) => {
      client.setQueryData(["cart"], cart);
      if (op === "add_to_cart") notify("Added to your cart");
      if (op === "remove_cart_item") notify("Removed from your cart");
    },
    onError: (err) => notify(err.message, true),
    onSettled: async () => {
      await client.invalidateQueries({ queryKey: ["cart"] });
      if (sessionStorage.getItem("twiggy.thread")) {
        void client.invalidateQueries({ queryKey: ["me"] });
        void client.invalidateQueries({ queryKey: ["catalogue"] });
        void client.invalidateQueries({ queryKey: ["picks"] });
      }
    },
  });
}
