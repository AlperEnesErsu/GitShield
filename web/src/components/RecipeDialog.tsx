import { useState } from "react";
import { api, Flow, RecipeMode } from "../api";
import { useAsync } from "../hooks";
import { Modal } from "./Modal";
import { MODE_LABEL, modeOf, RecipeInfo } from "./recipes";
import { ErrorBox, Loading } from "./ui";

const FILTER_FROM = 10;

/** Switches one recipe per repository. */
export function RecipeDialog({ recipe, flow, onClose, onChanged }: {
  recipe: RecipeInfo;
  flow: Flow;
  onClose: () => void;
  onChanged: () => void;
}) {
  const isLocal = recipe.key === "local_update";
  const local = useAsync(() => (isLocal ? api.local() : Promise.resolve(null)), [isLocal], isLocal ? "local" : undefined);
  const [modes, setModes] = useState(() => new Map(flow.repos.map((r) => [r, modeOf(flow, recipe.key, r)])));
  // Those in use first; fixed while the dialog is open, so rows do not jump under the pointer.
  const [order] = useState(() => [...flow.repos].sort((a, b) =>
    Number(modes.get(a) === "off") - Number(modes.get(b) === "off")));
  const [filter, setFilter] = useState("");
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const cloned = new Set((local.data?.clones ?? []).map((c) => c.repo?.toLowerCase()));
  const available = isLocal ? order.filter((r) => cloned.has(r.toLowerCase()) || modes.get(r) !== "off") : order;
  const shown = available.filter((r) => r.toLowerCase().includes(filter.trim().toLowerCase()));

  const change = async (repo: string, mode: RecipeMode) => {
    setSaving(repo);
    setError(null);
    try {
      if (recipe.key === "auto_review") await api.setRepoSettings(repo, { auto_review: mode === "on" });
      else await api.setRecipe(repo, recipe.key, mode);
      setModes((prev) => new Map(prev).set(repo, mode));
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(null);
    }
  };

  return (
    <Modal eyebrow="Otomasyon" title={recipe.title} narrow onClose={onClose}>
      <p>{recipe.what}</p>
      <p className="muted small">
        {recipe.on}
        {recipe.modes.includes("dry") && " Önce deneme modunu seç: ne yapacağını yalnızca geçmişe yazar. Sonra açabilirsin."}
      </p>
      {error && <ErrorBox error={error} />}
      {available.length > FILTER_FROM && (
        <input className="input" type="search" value={filter} placeholder="Repo ara" aria-label="Repo ara"
               onChange={(e) => setFilter(e.target.value)} />
      )}
      {isLocal && !local.data && !local.error ? <Loading label="Klasörler okunuyor" rows={3} /> : (
        <ul className="recipe-repos">
          {shown.map((repo) => {
            const mode = modes.get(repo)!;
            return (
              <li key={repo}>
                <span className="recipe-repo">{repo}</span>
                <div className="view-toggle" role="radiogroup" aria-label={`${repo}: ${recipe.title}`}>
                  {recipe.modes.map((m) => (
                    <button key={m} role="radio" aria-checked={mode === m} className={mode === m ? "on" : ""}
                            disabled={saving === repo || (m === "on" && mode === "off" && recipe.modes.includes("dry"))}
                            title={m === "on" && mode === "off" && recipe.modes.includes("dry") ? "Önce deneme modu" : undefined}
                            onClick={() => mode !== m && change(repo, m)}>
                      {MODE_LABEL[m]}
                    </button>
                  ))}
                </div>
              </li>
            );
          })}
          {shown.length === 0 && (
            <li className="muted small">{isLocal ? "Proje klasöründe bu repolardan birinin kopyası yok." : "Eşleşen repo yok."}</li>
          )}
        </ul>
      )}
    </Modal>
  );
}
