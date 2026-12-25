// Everything the page says to the backend. The types mirror the backend's responses.

export type Diet = "veg" | "jain" | "eggetarian" | "nonveg";

export interface ProfileInput {
  diet: Diet;
  allergens: string[];
  city: string;
  address: string;
  budget: number | null;
}

export interface Profile extends ProfileInput {
  id: number;
  name: string;
  email: string | null;
}

export interface CartLine {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface Cart {
  restaurant_name: string | null;
  items: CartLine[];
  total: number;
  budget: number | null;
  eta_minutes: number | null;
  warnings: string[];
}

export interface Preview {
  cart: Cart;
  delivery_address: string;
  needs_extra_confirmation: string[];
}

export type OrderStatus =
  | "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";

export interface Order {
  order_id: string;
  status: OrderStatus;
  restaurant_name: string;
  items: CartLine[];
  total: number;
  eta_minutes: number;
}

export type GenieEvent =
  | { type: "understood"; understood: string; missing: string[] }
  | { type: "text"; text: string }
  | { type: "tool_call"; name: string; arguments: Record<string, unknown> }
  | { type: "tool_result"; name: string; ok: boolean; summary: string }
  | { type: "cart"; cart: Cart }
  | { type: "preview"; preview: Preview }
  | { type: "needs_confirmation"; reasons: string[] }
  | { type: "order"; order: Order }
  | { type: "error"; message: string }
  | { type: "done" };

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

const TOKEN_KEY = "twiggy-token";
let token = localStorage.getItem(TOKEN_KEY);

export const getToken = () => token;

export function setToken(value: string | null) {
  token = value;
  if (value) localStorage.setItem(TOKEN_KEY, value);
  else localStorage.removeItem(TOKEN_KEY);
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: {
      ...(body !== undefined && { "Content-Type": "application/json" }),
      ...(token && { Authorization: `Bearer ${token}` }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new ApiError("Could not reach Twiggy. Check your connection and try again.", 0);
  });
  if (!response.ok) throw new ApiError(await readError(response), response.status);
  return response;
}

async function readError(response: Response): Promise<string> {
  const body = await response.json().catch(() => null);
  if (body?.error?.message) return body.error.message;
  const problem = body?.detail?.[0]; // a field that failed validation
  if (problem) return `Check the ${problem.loc.at(-1)}: ${problem.msg.toLowerCase()}.`;
  return "Something went wrong. Please try again.";
}

const json = async <T>(method: string, path: string, body?: unknown): Promise<T> =>
  (await send(method, path, body)).json();

export const signUp = (details: ProfileInput & { email: string; password: string; name: string }) =>
  json<{ token: string }>("POST", "/auth/signup", details);
export const logIn = (email: string, password: string) =>
  json<{ token: string }>("POST", "/auth/login", { email, password });
export const startDemo = () =>
  json<{ token: string }>("POST", "/eval/token", {
    diet: "veg", allergens: ["peanut"], city: "Bengaluru", budget: 500,
  });
export const getProfile = () => json<Profile>("GET", "/profile");
export const saveProfile = (profile: ProfileInput) => json<Profile>("PUT", "/profile", profile);
export const getCart = () => json<Cart>("GET", "/cart");
export const setQuantity = (dish_id: string, quantity: number) =>
  json<Cart>("POST", "/cart/items", { dish_id, quantity, mode: "set" });
export const getHistory = () => json<{ role: "user" | "assistant"; text: string }[]>("GET", "/chat");
export const newChat = () => send("DELETE", "/chat");
export const getLatestOrder = () => json<Order | null>("GET", "/orders/latest");

export const talkToGenie = (message: string) => readEvents("POST", "/chat", { message });
export const followOrder = (orderId: string, signal: AbortSignal) =>
  readEvents("GET", `/orders/${orderId}/events`, undefined, signal);

/** Reads a streamed response, giving each event as soon as it arrives. */
async function* readEvents(
  method: string, path: string, body?: unknown, signal?: AbortSignal,
): AsyncGenerator<GenieEvent> {
  const response = await send(method, path, body);
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  signal?.addEventListener("abort", () => void reader.cancel());
  let waiting = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    waiting += value;
    const events = waiting.split("\n\n");
    waiting = events.pop()!; // the last piece may be incomplete
    for (const event of events) yield JSON.parse(event.slice("data: ".length));
  }
}
