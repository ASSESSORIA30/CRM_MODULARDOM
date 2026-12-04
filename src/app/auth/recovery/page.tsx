import type { Metadata } from "next";
import Link from "next/link";
import { Brand } from "@/components/brand";
import { confirmRecovery } from "./actions";

export const metadata: Metadata = { title: "Recuperar contrasenya | ModularDom", referrer: "no-referrer", robots: { index: false, follow: false } };
export const dynamic = "force-dynamic";

export default async function RecoveryConfirmation({ searchParams }: { searchParams: Promise<{ token_hash?: string; error?: string; lang?: string }> }) {
  const { token_hash: tokenHash, error, lang } = await searchParams;
  const es = lang === "es";
  const valid = typeof tokenHash === "string" && tokenHash.length > 0 && tokenHash.length <= 512 && !error;
  return <main className="flex min-h-screen flex-1 items-center justify-center bg-navy px-4">
    <div className="w-full max-w-sm rounded-xl border-t-4 border-gold bg-white p-8 shadow-xl">
      <Brand />
      <h1 className="mt-6 mb-4 text-xl font-semibold text-navy">{es ? "Restablecer contraseña" : "Restablir contrasenya"}</h1>
      {valid ? <form action={confirmRecovery} className="space-y-5">
        <p className="text-sm text-navy">{es ? "Confirma que quieres establecer una nueva contraseña." : "Confirma que vols establir una nova contrasenya."}</p>
        <input type="hidden" name="token_hash" value={tokenHash} />
        <button type="submit" className="w-full rounded-md bg-navy px-4 py-2.5 font-semibold text-white">{es ? "Continuar" : "Continuar"}</button>
      </form> : <div className="space-y-4">
        <p role="alert" className="text-sm text-red-700">{es ? "El enlace no es válido, ha caducado o ya se ha utilizado." : "L’enllaç no és vàlid, ha caducat o ja s’ha utilitzat."}</p>
        <Link href={es ? "/login/recuperar?lang=es" : "/login/recuperar?lang=ca"} className="block rounded-md bg-navy px-4 py-2.5 text-center font-semibold text-white">{es ? "Solicitar otro enlace" : "Sol·licitar un altre enllaç"}</Link>
      </div>}
    </div>
  </main>;
}
