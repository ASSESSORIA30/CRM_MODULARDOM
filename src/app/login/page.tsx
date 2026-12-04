import Link from "next/link";
import { Brand } from "@/components/brand";
import { t } from "@/lib/i18n";
import { LoginForm } from "./login-form";

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string; lang?: string; error?: string }>;
}) {
  const { next, lang, error } = await searchParams;
  const locale = lang === "es" ? "es" : "ca";
  const d = t(locale);

  return (
    <main className="flex min-h-screen flex-1 items-center justify-center bg-navy px-4">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex justify-center"><Brand light /></div>
        <div className="rounded-xl border-t-4 border-gold bg-white p-8 shadow-xl">
          <h1 className="mb-6 text-xl font-semibold text-navy">{d.login}</h1>
          {error === "enllac" && <p role="alert" className="mb-4 text-sm text-red-700">{locale === "es" ? "Enlace no válido o caducado. Solicita uno nuevo." : "Enllaç no vàlid o caducat. Sol·licita’n un de nou."}</p>}
          <LoginForm
            next={next}
            d={{ email: d.email, password: d.password, signIn: d.signIn, invalidCredentials: d.invalidCredentials, genericError: d.genericError }}
          />
          <Link href={`/login/recuperar?lang=${locale}`} className="mt-4 block text-center text-sm text-navy underline">{locale === "es" ? "¿Has olvidado la contraseña?" : "Has oblidat la contrasenya?"}</Link>
        </div>
        <p className="mt-6 text-center text-sm text-white/70">
          <a href="?lang=ca" className={locale === "ca" ? "text-gold" : "hover:text-white"}>Català</a>
          <span className="mx-2">·</span>
          <a href="?lang=es" className={locale === "es" ? "text-gold" : "hover:text-white"}>Castellano</a>
        </p>
      </div>
    </main>
  );
}
