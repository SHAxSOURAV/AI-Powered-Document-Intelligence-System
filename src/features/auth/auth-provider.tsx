"use client";

import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import {
  deleteAccountRequest,
  fetchMeRequest,
  loginRequest,
  logoutRequest,
  refreshRequest,
  registerRequest,
} from "./api";
import type { AuthUser, LoginPayload, RegisterPayload } from "./types";

interface AuthContextValue {
  user: AuthUser | null;
  accessToken: string | null;
  isLoading: boolean;
  login: (payload: LoginPayload) => Promise<AuthUser>;
  register: (payload: RegisterPayload) => Promise<AuthUser>;
  logout: () => Promise<void>;
  deleteAccount: () => Promise<void>;
  refreshSession: () => Promise<string | null>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const clearSession = useCallback(() => {
    setUser(null);
    setAccessToken(null);
  }, []);

  const refreshSession = useCallback(async (): Promise<string | null> => {
    try {
      const tokenRes = await refreshRequest();
      const me = await fetchMeRequest(tokenRes.access_token);
      setAccessToken(tokenRes.access_token);
      setUser(me);
      return tokenRes.access_token;
    } catch {
      clearSession();
      return null;
    }
  }, [clearSession]);

  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      try {
        const tokenRes = await refreshRequest();
        const me = await fetchMeRequest(tokenRes.access_token);
        if (active) {
          setAccessToken(tokenRes.access_token);
          setUser(me);
        }
      } catch {
        if (active) {
          clearSession();
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    };
    void bootstrap();
    return () => {
      active = false;
    };
  }, [clearSession]);

  const login = useCallback(async (payload: LoginPayload): Promise<AuthUser> => {
    const tokenRes = await loginRequest(payload);
    const me = await fetchMeRequest(tokenRes.access_token);
    setAccessToken(tokenRes.access_token);
    setUser(me);
    return me;
  }, []);

  const register = useCallback(
    async (payload: RegisterPayload): Promise<AuthUser> => {
      await registerRequest(payload);
      return login({ email: payload.email, password: payload.password });
    },
    [login],
  );

  const logout = useCallback(async (): Promise<void> => {
    try {
      await logoutRequest();
    } finally {
      clearSession();
    }
  }, [clearSession]);

  const deleteAccount = useCallback(async (): Promise<void> => {
    let token = accessToken;
    if (!token) {
      token = await refreshSession();
    }
    if (!token) {
      throw new Error("Session expired. Sign in again to delete your account.");
    }
    await deleteAccountRequest(token);
    clearSession();
  }, [accessToken, clearSession, refreshSession]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      accessToken,
      isLoading,
      login,
      register,
      logout,
      deleteAccount,
      refreshSession,
    }),
    [user, accessToken, isLoading, login, register, logout, deleteAccount, refreshSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return ctx;
}
