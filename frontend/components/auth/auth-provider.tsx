"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import { getCurrentUser, loginRequest, registerRequest } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/client";
import {
  clearAccessToken,
  getAccessToken,
  saveAccessToken,
} from "@/lib/auth/token-storage";
import type { AuthenticatedUser } from "@/types/domain";

interface AuthContextValue {
  user: AuthenticatedUser | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (input: { fullName: string; email: string; password: string }) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
  canCreateProject: boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthenticatedUser | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();
  const pathname = usePathname();

  const loadUser = useCallback(async () => {
    const token = getAccessToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const response = await getCurrentUser();
      setUser(response.data);
    } catch (error) {
      clearAccessToken();
      setUser(null);
      if (!(error instanceof ApiError && error.status === 401)) {
        // The route stays usable and surfaces backend connectivity elsewhere.
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadUser();
  }, [loadUser]);

  useEffect(() => {
    const onUnauthorized = () => {
      setUser(null);
      if (!pathname.startsWith("/login") && !pathname.startsWith("/register")) {
        router.replace(`/login?next=${encodeURIComponent(pathname)}`);
      }
    };
    window.addEventListener("aqc:unauthorized", onUnauthorized);
    return () => window.removeEventListener("aqc:unauthorized", onUnauthorized);
  }, [pathname, router]);

  const login = useCallback(async (email: string, password: string) => {
    const response = await loginRequest(email, password);
    saveAccessToken(response.data.access_token, response.data.expires_in);
    setUser(response.data.user);
  }, []);

  const register = useCallback(async (input: { fullName: string; email: string; password: string }) => {
    await registerRequest({
      full_name: input.fullName,
      email: input.email,
      password: input.password,
    });
  }, []);

  const logout = useCallback(() => {
    clearAccessToken();
    setUser(null);
    router.replace("/login");
  }, [router]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      loading,
      login,
      register,
      logout,
      refreshUser: loadUser,
      canCreateProject:
        user?.role === "administrator" || user?.role === "project_manager",
    }),
    [loadUser, loading, login, logout, register, user],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
