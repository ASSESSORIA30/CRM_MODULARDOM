"use client";
import { useActionState } from "react";
import { requestRecovery, type RecoveryState } from "./actions";
export default function RecoveryForm({ es }: { es: boolean }) {
  const [state, action, pending] = useActionState<RecoveryState, FormData>(requestRecovery, undefined);
  return <form action={action} className="space-y-5">
    <label className="block"><span className="text-sm font-medium text-navy">{es ? "Correo electrónico" : "Correu electrònic"}</span>
    <input name="email" type="email" autoComplete="email" required maxLength={254} className="mt-1 block w-full rounded-md border border-navy/20 px-3 py-2.5 focus:border-gold" /></label>
    {state && <p role="status" className={state.status === "sent" ? "rounded-md bg-green-50 p-3 text-sm text-green-800" : "rounded-md bg-red-50 p-3 text-sm text-red-700"}>
      {state.status === "sent" ? (es ? "Si existe una cuenta, recibirás un correo. Revisa también el correo no deseado." : "Si existeix un compte, rebràs un correu. Revisa també el correu brossa.") : state.status === "invalid" ? (es ? "Introduce un correo válido." : "Introdueix un correu vàlid.") : (es ? "No se ha podido tramitar la solicitud. Inténtalo más tarde." : "No s’ha pogut tramitar la sol·licitud. Torna-ho a provar més tard.")}
    </p>}
    <button disabled={pending} className="w-full rounded-md bg-navy px-4 py-2.5 font-semibold text-white disabled:opacity-60">{pending ? "…" : es ? "Enviar enlace" : "Enviar enllaç"}</button>
  </form>;
}
