import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, setUnauthorizedHandler, TOKEN_KEY } from "../services/api";
import type { TokenResponse, User } from "../types";

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, fullName: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (u: User) => void;
}
const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(() => !!localStorage.getItem(TOKEN_KEY));

  const clear = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY);
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(clear);
    return () => setUnauthorizedHandler(null);
  }, [clear]);

  useEffect(() => {
    if (!localStorage.getItem(TOKEN_KEY)) return;
    let alive = true;
    api.me().then((u) => alive && setUser(u)).catch(() => alive && clear()).finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [clear]);

  const accept = (res: TokenResponse) => {
    localStorage.setItem(TOKEN_KEY, res.access_token);
    setUser(res.user);
  };

  const value = useMemo<AuthState>(() => ({
    user, loading, setUser,
    login: async (email, password) => accept(await api.login({ email, password })),
    register: async (email, full_name, password) => accept(await api.register({ email, full_name, password })),
    logout: async () => {
      try { await api.logout(); } catch { /* token may already be invalid */ }
      clear();
    },
  }), [user, loading, clear]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
