// Enllaços dels correus d'Auth (invitació, recuperació de contrasenya, confirmació).
// Plantilles d'email de Supabase:
//   {{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=invite
// Recovery template: https://crm.modulardom.com/auth/recovery?token_hash={{ .TokenHash }}
import { type NextRequest, NextResponse } from "next/server";
import type { EmailOtpType } from "@supabase/supabase-js";
import { createClient } from "@/lib/supabase/server";

const ALLOWED: EmailOtpType[] = ["invite", "recovery", "signup", "email", "email_change"];

export async function GET(request: NextRequest) {
  const { searchParams } = request.nextUrl;
  const code = searchParams.get("code");
  if (code) {
    const supabase = await createClient();
    const flowId = searchParams.get("sb_flow_id");
    const { error } = await supabase.auth.exchangeCodeForSession(code, flowId ? { flowId } : undefined);
    if (!error) return NextResponse.redirect(new URL("/compte/contrasenya", request.url));
    return NextResponse.redirect(new URL("/login?error=enllac", request.url));
  }
  const tokenHash = searchParams.get("token_hash");
  const type = searchParams.get("type") as EmailOtpType | null;

  if (tokenHash && type === "recovery") {
    const dest = new URL("/auth/recovery", request.url);
    dest.searchParams.set("token_hash", tokenHash);
    const response = NextResponse.redirect(dest);
    response.headers.set("Referrer-Policy", "no-referrer");
    response.headers.set("Cache-Control", "no-store");
    return response;
  }

  if (tokenHash && type && ALLOWED.includes(type)) {
    const supabase = await createClient();
    const { error } = await supabase.auth.verifyOtp({ type, token_hash: tokenHash });
    if (!error) {
      const dest = type === "invite" ? "/compte/contrasenya" : "/inici";
      return NextResponse.redirect(new URL(dest, request.url));
    }
  }
  return NextResponse.redirect(new URL("/login?error=enllac", request.url));
}
