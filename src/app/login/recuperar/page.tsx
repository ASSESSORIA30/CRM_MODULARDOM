import { Brand } from "@/components/brand";
import Link from "next/link";
import RecoveryForm from "./recovery-form";
export default async function RecoveryPage({ searchParams }: { searchParams: Promise<{lang?: string}> }) {
  const es = (await searchParams).lang === "es";
  return <main className="flex min-h-screen flex-1 items-center justify-center bg-navy px-4"><div className="w-full max-w-sm">
    <div className="mb-8 flex justify-center"><Brand light /></div>
    <div className="rounded-xl border-t-4 border-gold bg-white p-8 shadow-xl">
      <h1 className="mb-4 text-xl font-semibold text-navy">{es ? "Recuperar contraseña" : "Recuperar contrasenya"}</h1>
      <p className="mb-5 text-sm text-navy">{es ? "Te enviaremos un enlace seguro para establecer una nueva contraseña." : "T’enviarem un enllaç segur per establir una nova contrasenya."}</p>
      <RecoveryForm es={es} />
      <Link href={es ? "/login?lang=es" : "/login"} className="mt-5 block text-center text-sm text-navy underline">{es ? "Volver al inicio de sesión" : "Tornar a iniciar sessió"}</Link>
    </div></div></main>;
}
