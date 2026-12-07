export const privacyCategories = [
  { id: "email", label: "Emails" },
  { id: "ipv4", label: "IP addresses" },
  { id: "secret", label: "Secrets / API keys" },
  { id: "password", label: "Passwords" },
  { id: "authorization", label: "Authorization tokens" },
] as const;

export type PrivacyCategory = (typeof privacyCategories)[number]["id"];

export interface PrivacyCategoryCount {
  category: PrivacyCategory;
  label: string;
  count: number;
}

export interface PrivacyFinding {
  category: PrivacyCategory;
  line_number: number;
  start_column: number;
  end_column: number;
  confidence: "high" | "medium";
  detection_type: string;
  redacted_preview: string;
}

export interface PrivacyScanResponse {
  filename: string;
  size_bytes: number;
  scan_status: "completed";
  match_count: number;
  affected_line_count: number;
  category_counts: PrivacyCategoryCount[];
  findings: PrivacyFinding[];
}
