import type { Flow, FlowStage, RecipeKey, RecipeMode } from "../api";

/** The review watcher has its own switch in the repo settings; here it is shown like a recipe. */
export type SwitchKey = RecipeKey | "auto_review";

export interface RecipeInfo {
  key: SwitchKey;
  stage: FlowStage;
  title: string;
  /** What it does, and where it stops. */
  what: string;
  /** What switching it on really changes. */
  on: string;
  modes: RecipeMode[];
}

export const MODE_LABEL: Record<RecipeMode, string> = { off: "Kapalı", dry: "Deneme", on: "Açık" };

export const RECIPES: RecipeInfo[] = [
  {
    key: "ci_retry", stage: "ci", title: "Kırık CI'ı yeniden dene", modes: ["off", "dry", "on"],
    what: "Başarısız işleri her commit için bir kez yeniden başlatır. Derleme hatası gibi sonucu değişmeyecek hatalara dokunmaz.",
    on: "Yeniden deneme GitHub Actions dakikası harcar.",
  },
  {
    key: "auto_review", stage: "review", title: "Otomatik incele", modes: ["off", "on"],
    what: "Yeni PR'ları ve yeni commit'leri kendiliğinden inceler. Sen onaylamadan GitHub'a bir şey göndermez.",
    on: "İnceleme, tanımlıysa yapay zekâ kotanı kullanır.",
  },
  {
    key: "dependency_merge", stage: "approve", title: "Bağımlılıkları birleştir", modes: ["off", "dry", "on"],
    what: "Dependabot ve Renovate'in küçük güncellemelerini, CI yeşil ve GitShield taraması temizse birleştirir. Büyük sürüm atlamalarını sana bırakır.",
    on: "Repo birleştirme sonrası kendiliğinden yayınlanıyorsa canlı sürüm de güncellenir.",
  },
  {
    key: "local_update", stage: "merged", title: "Yerel klasörü güncelle", modes: ["off", "dry", "on"],
    what: "Bilgisayarındaki kopyayı GitHub'daki son hâline getirir. Commit edilmemiş ya da gönderilmemiş işin varsa dokunmaz.",
    on: "Deneme modu yalnızca git fetch çalıştırır, dosyalarını değiştirmez.",
  },
];

export function modeOf(flow: Flow, key: SwitchKey, repo: string): RecipeMode {
  if (key === "auto_review") return flow.auto_review.includes(repo) ? "on" : "off";
  return flow.recipes[key]?.[repo] ?? "off";
}

/** "2 açık, 1 deneme" or "Kapalı". */
export function recipeSummary(flow: Flow, key: SwitchKey): string {
  const modes = key === "auto_review" ? flow.auto_review.map(() => "on") : Object.values(flow.recipes[key] ?? {});
  const on = modes.filter((m) => m === "on").length;
  const parts = [on && `${on} repoda açık`, modes.length - on && (on ? `${modes.length - on} deneme` : `${modes.length} repoda deneme`)].filter(Boolean);
  return parts.length ? parts.join(", ") : "Kapalı";
}
