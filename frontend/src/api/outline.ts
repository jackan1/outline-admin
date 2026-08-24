import { api } from "./client";

export interface OutlineKeyItem {
  id: string;
  outline_key_id: string;
  name: string;
  port: number;
  method: string;
  access_url: string;
  created_at: string;
  updated_at: string;
}

export interface OutlineStatus {
  configured: boolean;
  ok: boolean;
  message: string;
  api_url_host?: string | null;
  remote_key_count?: number | null;
}

export interface CreateOutlineKeyBody {
  name?: string;
  port?: number | null;
}

export interface OutlineHostUpdateResult {
  old_host: string;
  new_host: string;
  keys_updated: number;
  remote_hostname_ok: boolean;
  remote_hostname_message: string;
  ping_ok: boolean;
  ping_message: string;
  keys: OutlineKeyItem[];
}

export const outlineApi = {
  status: () => api.get<OutlineStatus>("/outline/status").then((r) => r.data),
  list: () => api.get<OutlineKeyItem[]>("/outline/keys").then((r) => r.data),
  create: (body: CreateOutlineKeyBody) =>
    api.post<OutlineKeyItem>("/outline/keys", body).then((r) => r.data),
  remove: (id: string) => api.delete(`/outline/keys/${id}`),
  sync: () => api.post<OutlineKeyItem[]>("/outline/sync").then((r) => r.data),
  updateHost: (host: string) =>
    api.put<OutlineHostUpdateResult>("/outline/host", { host }).then((r) => r.data),
};
