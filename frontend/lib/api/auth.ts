import { apiRequest, type ResponseEnvelope } from "@/lib/api/client";
import type { AuthenticatedUser, LoginData, UserPublic } from "@/types/domain";

export function loginRequest(email: string, password: string): Promise<ResponseEnvelope<LoginData>> {
  return apiRequest<LoginData>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function registerRequest(input: {
  full_name: string;
  email: string;
  password: string;
}): Promise<ResponseEnvelope<UserPublic>> {
  return apiRequest<UserPublic>("/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getCurrentUser(): Promise<ResponseEnvelope<AuthenticatedUser>> {
  return apiRequest<AuthenticatedUser>("/auth/me");
}
