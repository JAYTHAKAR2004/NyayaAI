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
import { ShieldCheck } from "lucide-react";
import { AuthUser } from "@/types";
import { authService } from "@/services/authService";
import { onUnauthorized } from "@/services/api";

interface AuthContextValue {
  user: AuthUser | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  sessionMessage: string | null;
  refreshSession: () => Promise<AuthUser | null>;
  login: (email: string, password: string) => Promise<{ ok: boolean; error?: string }>;
  register: (
    fullName: string,
    email: string,
    password: string
  ) => Promise<{ ok: boolean; error?: string }>;
  logout: () => Promise<void>;
  setUser: (user: AuthUser | null) => void;
  clearSessionMessage: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [sessionMessage, setSessionMessage] = useState<string | null>(null);

  const refreshSession = useCallback(async (): Promise<AuthUser | null> => {
    setIsLoading(true);
    const res = await authService.getSession();
    if (res.ok && res.data) {
      setUser(res.data);
      setIsLoading(false);
      return res.data;
    }
    setUser(null);
    setIsLoading(false);
    return null;
  }, []);

  useEffect(() => {
    let active = true;
    const loadInitial = async () => {
      const res = await authService.getSession();
      if (!active) return;
      if (res.ok && res.data) {
        setUser(res.data);
      } else {
        setUser(null);
      }
      setIsLoading(false);
    };
    void loadInitial();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const unsubscribe = onUnauthorized((reason) => {
      setUser(null);
      setSessionMessage(reason);
    });
    return unsubscribe;
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await authService.login({ email, password });
    if (res.ok && res.data) {
      setUser(res.data);
      setSessionMessage(null);
      return { ok: true };
    }
    return {
      ok: false,
      error: res.error?.message ?? "Unable to sign in. Please check your credentials.",
    };
  }, []);

  const register = useCallback(
    async (fullName: string, email: string, password: string) => {
      const res = await authService.register({ fullName, email, password });
      if (res.ok && res.data) {
        setUser(res.data);
        setSessionMessage(null);
        return { ok: true };
      }
      return {
        ok: false,
        error: res.error?.message ?? "Unable to create account.",
      };
    },
    []
  );

  const logout = useCallback(async () => {
    await authService.logout();
    setUser(null);
    setSessionMessage(null);
  }, []);

  const clearSessionMessage = useCallback(() => {
    setSessionMessage(null);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isLoading,
      isAuthenticated: Boolean(user),
      sessionMessage,
      refreshSession,
      login,
      register,
      logout,
      setUser,
      clearSessionMessage,
    }),
    [
      user,
      isLoading,
      sessionMessage,
      refreshSession,
      login,
      register,
      logout,
      clearSessionMessage,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}

export function getUserInitials(user: AuthUser | null): string {
  if (!user?.fullName) return "NY";
  const parts = user.fullName
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return "NY";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function AuthGuard({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading, sessionMessage } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!isLoading && !isAuthenticated) {
      const params = new URLSearchParams();
      if (pathname && pathname !== "/login") {
        params.set("next", pathname);
      }
      if (sessionMessage) {
        params.set("reason", "expired");
      }
      const query = params.toString();
      router.replace(query ? `/login?${query}` : "/login");
    }
  }, [isLoading, isAuthenticated, pathname, router, sessionMessage]);

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F7F9FC] p-6">
        <div className="flex items-center gap-3 rounded-2xl border border-[#E2E8F0] bg-white px-5 py-4 shadow-2xs">
          <ShieldCheck className="h-5 w-5 animate-pulse text-[#142B42]" />
          <div className="text-xs">
            <p className="font-semibold text-[#142B42]">Verifying NyayaAI Session</p>
            <p className="text-[#64748B]">Checking HttpOnly authentication cookie...</p>
          </div>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F7F9FC] p-6">
        <div className="rounded-2xl border border-[#E2E8F0] bg-white px-5 py-4 text-xs text-[#64748B]">
          Redirecting to sign in...
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
