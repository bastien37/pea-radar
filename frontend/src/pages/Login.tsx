import { type FormEvent, useState } from "react";
import { api, type User } from "../api";

type Mode = "login" | "register" | "forgot" | "reset";

const TITLES: Record<Mode, [string, string]> = {
  login: ["Connexion", "Se connecter"],
  register: ["Demande de compte", "Demander un compte"],
  forgot: ["Mot de passe oublié", "Recevoir un lien"],
  reset: ["Nouveau mot de passe", "Enregistrer"],
};

export default function Login({ onAuth }: { onAuth: (u: User) => void }) {
  const params = new URLSearchParams(window.location.search);
  const resetToken = params.get("reset");
  const verified = params.get("verified");
  const [mode, setMode] = useState<Mode>(resetToken ? "reset" : "login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState(
    verified === "1" ? "Adresse confirmée. Vous pourrez vous connecter dès que l'administrateur aura validé votre compte."
      : verified === "0" ? "Lien de confirmation invalide ou expiré : connectez-vous pour en recevoir un nouveau." : "");
  const [busy, setBusy] = useState(false);

  const go = (m: Mode) => { setMode(m); setError(""); setInfo(""); };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setInfo("");
    try {
      if (mode === "login") onAuth(await api.post<User>("/auth/login", { email, password }));
      else if (mode === "register") {
        setInfo((await api.post<{ detail: string }>("/auth/register", { email, password })).detail);
        setPassword("");
      } else if (mode === "forgot") {
        await api.post("/auth/forgot", { email });
        setInfo("Si un compte existe pour cette adresse, un lien vient de lui être envoyé.");
      } else {
        await api.post("/auth/reset", { token: resetToken, password });
        window.history.replaceState(null, "", "/");
        setMode("login");
        setPassword("");
        setInfo("Mot de passe modifié : connectez-vous.");
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const newPassword = mode === "register" || mode === "reset";
  return (
    <form className="card login" onSubmit={submit}>
      <h1>PEA Radar</h1>
      <p className="muted">{TITLES[mode][0]}</p>
      {mode !== "reset" && (
        <label>E-mail
          <input type="email" autoComplete="username" required value={email}
                 onChange={(e) => setEmail(e.target.value)} />
        </label>
      )}
      {mode !== "forgot" && (
        <label>Mot de passe {newPassword && <span className="muted">(12 caractères min.)</span>}
          <input type="password" required minLength={newPassword ? 12 : 1} maxLength={128}
                 autoComplete={newPassword ? "new-password" : "current-password"}
                 value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
      )}
      {error && <p className="error">{error}</p>}
      {info && <p className="card ok">{info}</p>}
      <button disabled={busy}>{TITLES[mode][1]}</button>
      {mode === "login" ? (
        <>
          <button type="button" className="ghost" onClick={() => go("register")}>Demander un compte</button>
          <button type="button" className="ghost" onClick={() => go("forgot")}>Mot de passe oublié</button>
        </>
      ) : (
        <button type="button" className="ghost" onClick={() => go("login")}>Retour à la connexion</button>
      )}
    </form>
  );
}
