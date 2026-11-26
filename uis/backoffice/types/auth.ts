/** Capability axis — what the person may do. */
export type UserRole = "employee" | "supervisor" | "admin";

/** Data-scope axis — which information concerns the person. */
export type Department =
  | "clinical_operations"
  | "patient_access"
  | "revenue_finance"
  | "compliance"
  | "people"
  | "technology"
  | "executive";

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface LoginCredentials {
  email: string;
  password: string;
}

export interface RegisterInput {
  email: string;
  password: string;
  name?: string;
  phone?: string;
  address?: string;
}

export interface UserPublic {
  id: number;
  email: string;
  is_active: boolean;
  role: UserRole | string;
  department?: Department | string | null;
  created_at: string;
}

/** POST /users — no email or credentials in the body. */
export interface RegisterResponse {
  id: number;
  is_active: boolean;
  role: UserRole | string;
  department?: Department | string | null;
  created_at: string;
}

export interface ProfilePublic {
  id: number;
  user_id: number;
  name: string | null;
  phone: string | null;
  address: string | null;
}

export interface AuthMeResponse {
  email: string;
  role: UserRole | string;
  department?: Department | string | null;
  profile: ProfilePublic | null;
}

export interface ForgotPasswordResponse {
  message: string;
}

export interface ResetPasswordResponse {
  message: string;
}

export interface ChangePasswordResponse {
  message: string;
}
