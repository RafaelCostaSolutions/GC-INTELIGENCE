import { useState, type FormEvent } from "react";
import { HeartPulse, LockKeyhole } from "lucide-react";
import { login, type AuthSession } from "../services/api";

export function LoginScreen({ onAuthenticated }: { onAuthenticated: (session: AuthSession) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const session = await login(email.trim(), password);
      onAuthenticated(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Não foi possível entrar.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-[var(--bg)] px-4 py-10 text-[var(--ink)]">
      <section className="card w-full max-w-md p-7 shadow-[var(--shadow)]">
        <div className="mb-7 flex items-center gap-3">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-[var(--primary)] text-white"><HeartPulse size={25} /></span>
          <div><h1 className="text-2xl font-extrabold">GottCured</h1><p className="text-sm text-[var(--muted)]">GC Intelligence · Acesso institucional</p></div>
        </div>
        <h2 className="text-xl font-bold">Entrar na plataforma</h2>
        <p className="mt-1 text-sm leading-6 text-[var(--muted)]">Use as credenciais fornecidas pelo administrador da sua instituição.</p>
        <form onSubmit={submit} className="mt-6 space-y-4">
          <label className="block text-sm font-bold">E-mail
            <input type="email" required autoComplete="username" value={email} onChange={e => setEmail(e.target.value)} className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-3 text-sm outline-none focus:border-[var(--primary)]" placeholder="voce@instituicao.com.br" />
          </label>
          <label className="block text-sm font-bold">Senha
            <input type="password" required autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} className="mt-1 w-full rounded-xl border border-[var(--line)] bg-[var(--surface)] px-3 py-3 text-sm outline-none focus:border-[var(--primary)]" placeholder="Sua senha" />
          </label>
          {error && <p role="alert" className="rounded-xl bg-[#F8DEDC] px-3 py-2 text-sm font-semibold text-[#8B2626]">{error}</p>}
          <button disabled={busy} className="flex w-full items-center justify-center gap-2 rounded-xl bg-[var(--primary)] px-4 py-3 font-bold text-white disabled:opacity-60">
            <LockKeyhole size={17} /> {busy ? "Autenticando…" : "Entrar"}
          </button>
        </form>
        <p className="mt-5 text-xs leading-5 text-[var(--muted)]">O acesso é autenticado pelo servidor. O cadastro de usuários é realizado pelo processo administrativo da instituição.</p>
      </section>
    </main>
  );
}
