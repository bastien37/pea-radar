import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

interface AccountRow { id: number; email: string; created_at: string; email_verified: boolean; approved: boolean }

export default function Admin() {
  const [users, setUsers] = useState<AccountRow[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api.get<AccountRow[]>("/admin/users").then(setUsers).catch((e) => setError((e as Error).message));
  }, []);
  useEffect(load, [load]);

  const act = async (u: AccountRow, action: "approve" | "reject") => {
    if (action === "reject" && !window.confirm(`Supprimer le compte ${u.email} et toutes ses données ?`)) return;
    setError("");
    try {
      await api.post(`/admin/users/${u.id}/${action}`);
    } catch (e) {
      setError((e as Error).message);
    }
    load();
  };

  return (
    <>
      <h1>Comptes</h1>
      {error && <p className="error">{error}</p>}
      <div className="card scroll">
        {users.length === 0 ? <p className="muted">Aucun compte.</p> : (
          <table>
            <thead><tr><th>E-mail</th><th>Demandé le</th><th>État</th><th /></tr></thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>{u.email}</td>
                  <td>{new Date(u.created_at).toLocaleDateString("fr-FR")}</td>
                  <td>{u.approved ? "validé" : u.email_verified ? <span className="tag">à valider</span> : "e-mail non confirmé"}</td>
                  <td>
                    {!u.approved && u.email_verified && <button onClick={() => act(u, "approve")}>Valider</button>}{" "}
                    <button className="ghost" onClick={() => act(u, "reject")}>{u.approved ? "Supprimer" : "Refuser"}</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
