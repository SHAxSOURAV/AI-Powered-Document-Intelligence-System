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
import { AuthApiError, type AuthUser, type LoginPayload, type RegisterPayload } from "./types";

interface AuthContextValue {
  user: AuthUser | null;
  accessToken: string | null;
  isLoading: boolean;
  login: (payload: LoginPayload) => Promise<AuthUser>;
  register: (payload: RegisterPayload) => Promise<AuthUser>;
  logout: () => Promise<void>;
  deleteAccount: (password: string) => Promise<void>;
  refreshSession: () => Promise<string | null>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

// Single-flight promise prevents concurrent /refresh calls (e.g. React StrictMode
// double-mount or parallel 401 responses) from triggering refresh-token JTI replay errors.
let refreshInFlight: Promise<{ accessToken: string; user: AuthUser } | null> | null = null;

async function runSingleFlightRefresh(): Promise<{ accessToken: string; user: AuthUser } | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const tokenRes = await refreshRequest();
        const me = await fetchMeRequest(tokenRes.access_token);
        return { accessToken: tokenRes.access_token, user: me };
      } catch {
        return null;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const clearSession = useCallback(() => {
    setUser(null);
    setAccessToken(null);
  }, []);

  const refreshSession = useCallback(async (): Promise<string | null> => {
    const result = await runSingleFlightRefresh();
    if (!result) {
      clearSession();
      return null;
    }
    setAccessToken(result.accessToken);
    setUser(result.user);
    return result.accessToken;
  }, [clearSession]);

  useEffect(() => {
    let ignore = false;
    const bootstrap = async () => {
      const result = await runSingleFlightRefresh();
      if (!ignore) {
        if (result) {
          setAccessToken(result.accessToken);
          setUser(result.user);
        } else {
          clearSession();
        }
        setIsLoading(false);
      }
    };
    void bootstrap();
    return () => {
      ignore = true;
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
      await logoutRequest(accessToken);
    } finally {
      clearSession();
    }
  }, [accessToken, clearSession]);

  const deleteAccount = useCallback(
    async (password: string): Promise<void> => {
      let token = accessToken ?? (await refreshSession());
      if (!token) {
        throw new Error("Session expired. Sign in again to delete your account.");
      }
      try {
        await deleteAccountRequest(token, password);
      } catch (err) {
        if (
          err instanceof AuthApiError &&
          err.status === 401 &&
          err.errorCode !== "INVALID_PASSWORD"
        ) {
          token = await refreshSession();
          if (!token) {
            throw new Error("Session expired. Sign in again to delete your account.");
          }
          await deleteAccountRequest(token, password);
        } else {
          throw err;
        }
      }
      clearSession();
    },
    [accessToken, clearSession, refreshSession],
  );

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
