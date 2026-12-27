export interface UserProfileData {
  diet: string;
  allergens: string[];
  city: string;
  address_line: string | null;
  default_budget_paise: number | null;
  profile_version: number;
  email?: string | null;
  csrf_token?: string | null;
}

export interface CartLineData {
  dish_id: string;
  name: string;
  restaurant_id: string;
  unit_price_paise: number;
  quantity: number;
  line_total_paise: number;
  prep_minutes: number;
}

export interface CartData {
  cart_id: string | null;
  restaurant_id: string | null;
  items: CartLineData[];
  subtotal_paise: number;
  fee_paise: number;
  tax_paise: number;
  total_paise: number;
  cart_version: number;
  eta_minutes: number | null;
  travel_unavailable: boolean;
  eta_basis: string;
}

export interface OrderSummaryData {
  id: string;
  status: string;
  restaurant_id: string;
  total_paise: number;
  fee_paise: number;
  tax_paise: number;
  created_at: string;
}

export interface OrderDetailData {
  order: OrderSummaryData;
  items: {
    dish_id: string;
    name: string;
    unit_price_paise: number;
    quantity: number;
    line_total_paise: number;
  }[];
  history: {
    from_status: string | null;
    to_status: string;
    reason: string | null;
    created_at: string;
  }[];
}

export interface CheckoutPreviewData {
  confirmation_id: string;
  expires_at: string;
  restaurant_id: string;
  items: CartLineData[];
  subtotal_paise: number;
  fee_paise: number;
  tax_paise: number;
  total_paise: number;
  high_value: boolean;
  cart_version: number;
  profile_version: number;
  eta_minutes: number;
  travel_unavailable: boolean;
  eta_basis?: string;
}

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

function readCsrfCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|;\s*)twiggy_csrf=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : null;
}

let csrfToken: string | null = readCsrfCookie();

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

/** Current CSRF token (memory, falling back to the readable cookie). */
export function getCsrfToken(): string | null {
  if (!csrfToken) csrfToken = readCsrfCookie();
  return csrfToken;
}

function errorDetail(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (d && typeof d === "object" && "msg" in d ? String(d.msg) : "invalid input"))
        .join("; ");
    }
  }
  return `Request failed (${status})`;
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = {
    ...(init.headers as Record<string, string> | undefined),
  };
  if (init.body) headers["Content-Type"] = "application/json";
  if (csrfToken && method !== "GET") headers["X-CSRF-Token"] = csrfToken;
  const response = await fetch(path, { ...init, method, credentials: "include", headers });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      detail = errorDetail(await response.json(), response.status);
    } catch {
      // Non-JSON error body: keep the status-based default detail.
    }
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

function rememberCsrf(profile: UserProfileData): UserProfileData {
  if (profile.csrf_token) csrfToken = profile.csrf_token;
  return profile;
}

export interface SignupInput {
  email: string;
  password: string;
  diet: string;
  allergens: string[];
  city: string;
  address_line?: string | null;
  budget?: number | null;
}

export async function signup(input: SignupInput): Promise<UserProfileData> {
  const profile = await apiRequest<UserProfileData>("/api/auth/signup", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return rememberCsrf(profile);
}

export async function login(email: string, password: string): Promise<UserProfileData> {
  const profile = await apiRequest<UserProfileData>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  return rememberCsrf(profile);
}

export async function logout(): Promise<void> {
  await apiRequest("/api/auth/logout", { method: "POST" });
  csrfToken = null;
}

export function me(): Promise<UserProfileData> {
  return apiRequest<UserProfileData>("/api/auth/me");
}

export interface ProfileUpdateInput {
  diet?: string;
  allergens?: string[];
  city?: string;
  address_line?: string | null;
  default_budget_rupees?: number | null;
}

export function updateProfile(input: ProfileUpdateInput): Promise<UserProfileData> {
  return apiRequest<UserProfileData>("/api/profile", {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export function getCart(): Promise<CartData> {
  return apiRequest<CartData>("/api/cart");
}

export function setCartQuantity(dishId: string, quantity: number): Promise<CartData> {
  return apiRequest<CartData>("/api/cart/items", {
    method: "PATCH",
    body: JSON.stringify({ dish_id: dishId, quantity }),
  });
}

export function removeCartItem(dishId: string): Promise<CartData> {
  return apiRequest<CartData>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: "DELETE",
  });
}

export function clearCart(): Promise<CartData> {
  return apiRequest<CartData>("/api/cart/items", { method: "DELETE" });
}

export function listOrders(): Promise<OrderSummaryData[]> {
  return apiRequest<OrderSummaryData[]>("/api/orders");
}

export function getOrder(orderId: string): Promise<OrderDetailData> {
  return apiRequest<OrderDetailData>(`/api/orders/${encodeURIComponent(orderId)}`);
}

export function cancelOrder(orderId: string): Promise<OrderSummaryData> {
  return apiRequest<OrderSummaryData>(
    `/api/orders/${encodeURIComponent(orderId)}/cancel`,
    { method: "POST" },
  );
}

export function approveCheckout(
  confirmationId: string,
  highValueAck: boolean,
): Promise<unknown> {
  return apiRequest("/api/checkout/approve", {
    method: "POST",
    body: JSON.stringify({ confirmation_id: confirmationId, high_value_ack: highValueAck }),
  });
}

export function placeCheckout(
  confirmationId: string,
  highValueAck: boolean,
): Promise<OrderSummaryData> {
  return apiRequest<OrderSummaryData>("/api/checkout/place", {
    method: "POST",
    body: JSON.stringify({ confirmation_id: confirmationId, high_value_ack: highValueAck }),
  });
}

/** Display-only formatting of backend paise amounts (never computed totals). */
export function formatRupees(paise: number): string {
  return `\u20B9${(paise / 100).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}
