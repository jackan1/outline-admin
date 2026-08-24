import { api } from "./client";

export const authApi = {
  login: (password: string) =>
    api.post<{ access_token: string }>("/auth/login", { password }).then((r) => r.data),
};
