"use client";
import {useQuery} from "@tanstack/react-query";

export type Scalar = string | number | boolean | null | undefined;
export type RecordData = {[key: string]: unknown; id?: string};
export type Row = RecordData & {id: string};
export type SeriesDatum = {name: string; value: number};
export type User = {name: string; email: string; role: "admin" | "analyst" | "viewer"; org: string; user: string; demo_enabled?: boolean; public_demo?: boolean};

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch("/api/v1" + path, {
    ...init,
    headers: {...(init?.body && !(init.body instanceof FormData) ? {"Content-Type": "application/json"} : {}), ...init?.headers},
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("threatlens-expired"));
    const error = await response.json().catch(() => null);
    const detail = error?.detail;
    throw new Error(typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((item) => item.msg).join(". ") : "Service returned " + response.status);
  }
  return (response.status === 204 ? null : await response.json()) as T;
}
export function post<T = Row>(path: string, data?: unknown, method = "POST") {
  return api<T>(path, {method, body: data instanceof FormData ? data : data === undefined ? undefined : JSON.stringify(data)});
}
export function useData<T>(path: string, refresh: number | false = false) {
  return useQuery({queryKey: [path], queryFn: () => api<T>(path), refetchInterval: refresh, retry: false});
}
export function format(value: unknown) {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") return value.toLocaleString(undefined, {maximumFractionDigits: 3});
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value).replaceAll("_", " ");
}
export function date(value: unknown, short = false) {
  if (typeof value !== "string" || !value) return "—";
  const timestamp = new Date(value);
  if (!Number.isFinite(timestamp.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {timeZone: "UTC", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit",
    ...(short ? {} : {second: "2-digit", hour12: false})}).format(timestamp);
}
