// Avancement approximatif d'un scan, déduit de l'étape annoncée par le serveur
// (voir backend/app/services/scanner.py) : les actualités, une par titre, prennent la moitié du temps.
const STAGES: [string, number][] = [
  ["Chargement des cours", 5],
  ["Calcul des indicateurs", 25],
  ["Calibration des probabilités", 38],
  ["Données fondamentales", 45],
];

export function scanPercent(progress: string | undefined): number {
  if (!progress) return 0;
  const news = progress.match(/actualités \((\d+)\/(\d+)\)/);
  if (news) return Math.round(50 + (50 * (Number(news[1]) - 1)) / Math.max(Number(news[2]), 1));
  const stage = STAGES.find(([label]) => progress.startsWith(label));
  return stage ? stage[1] : 0;
}
