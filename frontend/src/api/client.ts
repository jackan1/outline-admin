import axios from "axios";
import { useAuth } from "@/store/auth";

export const api = axios.create({ baseURL: "/api/v1", timeout: 25000 });

api.interceptors.request.use((config) => {
  const token = useAuth.getState().token;
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err.response?.status === 401) {
      useAuth.getState().setToken(null);
      if (location.pathname !== "/login") location.href = "/login";
    }
    return Promise.reject(err);
  },
);
