"use server";

import { headers } from "next/headers";
import { createClient } from "@/lib/supabase/server";

export type RecoveryState = { status: "sent" | "invalid" | "unavailable" } | undefined;

export async function requestRecovery(_prev: RecoveryState, formData: FormData): Promise<RecoveryState> {
  const email = String(formData.get("email") ?? "").trim().toLowerCase();
  if (email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return { status: "invalid" };
  const host = (await headers()).get("host")?.toLowerCase();
  // Exact allowed hosts only; never trust an arbitrary Host/Origin for an auth redirect.
  const origin = host === "crm.modulardom.com"
    ? "https://crm.modulardom.com"
    : "https://crmmodulardom.vercel.app";
  try {
    const supabase = await createClient();
    const { error } = await supabase.auth.resetPasswordForEmail(email, {
      redirectTo: origin + "/auth/confirm",
    });
    if (error) {
      // Avoid disclosing whether a specific account exists. Log only the error code.
      console.warn("Password recovery request:", error.code ?? "auth_error");
      if (error.status && error.status >= 500) return { status: "unavailable" };
    }
    return { status: "sent" };
  } catch {
    return { status: "unavailable" };
  }
}
