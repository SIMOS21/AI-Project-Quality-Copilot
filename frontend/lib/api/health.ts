import { apiRequest, type ResponseEnvelope } from "@/lib/api/client";
import type { HealthData } from "@/types/domain";

export function getHealth(): Promise<ResponseEnvelope<HealthData>> {
  return apiRequest<HealthData>("/health");
}
