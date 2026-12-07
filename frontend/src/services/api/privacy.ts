import type { PrivacyCategory, PrivacyScanResponse } from "../../types/privacy";
import { apiDownload, apiUpload } from "./client";

export function scanPrivacyFile(file: File): Promise<PrivacyScanResponse> {
  return apiUpload<PrivacyScanResponse>("/api/v1/privacy/scan", file);
}

export async function downloadRedactedFile(
  file: File,
  categories: PrivacyCategory[],
): Promise<{ blob: Blob; filename: string | null }> {
  const query = new URLSearchParams({
    categories: categories.join(","),
  });
  return apiDownload(`/api/v1/privacy/redact?${query}`, file);
}
