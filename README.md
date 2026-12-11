# PEA Radar

Application web qui classe les actions de la zone euro éligibles au PEA (indicateurs techniques,
fondamentaux, actualité analysée par un modèle gratuit d'OpenRouter), teste la stratégie sur le
passé et la suit dans un portefeuille fictif.

> Outil d'aide à la décision personnel. Les estimations sont des statistiques sur le passé,
> pas des promesses de gain, et ne constituent pas un conseil en investissement.

## Démarrage

Prérequis : [uv](https://docs.astral.sh/uv/) et Node.js ≥ 20.

```bash
# Back-end (http://localhost:8000, documentation OpenAPI sur /api/docs en dev)
cd backend
cp .env.example .env          # renseigner OPENROUTER_API_KEY (clé gratuite sur openrouter.ai/keys)
uv sync
uv run uvicorn app.main:app --reload

# Front-end (http://localhost:5173, /api relayé vers le back)
cd frontend
npm install
npm run dev
```

Relancer `npm install` après chaque `git pull` qui ajoute une dépendance, sinon le serveur de
développement refuse de démarrer.

Sous Windows PowerShell : une commande par ligne (`&&` n'existe pas en 5.1), `Copy-Item` à la
place de `cp`, et `npm.cmd` si la stratégie d'exécution bloque `npm`.

Comptes : chacun s'inscrit depuis l'écran de connexion, confirme son adresse par e-mail, puis
attend que l'administrateur (`ADMIN_EMAIL`) valide la demande dans l'écran « Comptes ».
`ALLOWED_EMAILS` (liste séparée par des virgules) restreint qui peut faire une demande.
En développement sans SMTP, les liens envoyés par e-mail s'affichent dans les journaux du serveur.
Pour essayer sans réseau : `DATA_PROVIDER=synthetic` (cours fictifs).

Le schéma de la base est créé et mis à jour automatiquement au démarrage (migrations Alembic).
L'analyse (le « scan ») est commune à tous les utilisateurs et n'est plus lancée depuis
l'interface : `cd backend && uv run python -m app.daily_scan`. Le premier scan télécharge 15 ans de
cours et prend quelques minutes ; les suivants relisent la base.

## Appli Windows (lancement en un clic)

Double-cliquer sur `windows\Installer PEA Radar.cmd` (uv et Node.js ≥ 20 requis ; uv est installé
s'il manque). Il installe les dépendances, compile l'interface et crée l'icône **PEA Radar** sur
le Bureau et dans le menu Démarrer. À relancer après chaque `git pull`.

L'icône démarre le serveur (sans console, sur `127.0.0.1:8765` uniquement, `PEA_PORT` pour
changer) et ouvre l'appli dans sa propre fenêtre Edge. **Fermer la fenêtre arrête le serveur** :
rien ne tourne en arrière-plan. Configuration et base : celles du développement
(`backend\.env`, `backend\pea_radar.db`). Journal : `%LOCALAPPDATA%\PEA Radar\serveur.log`.

**Scan automatique** (`AUTO_SCAN=true`, activé par l'appli Windows) : à l'ouverture puis toutes
les 5 minutes, le scan part si c'est un jour de bourse (Euronext Paris : hors week-ends, 1er janvier,
Vendredi saint, lundi de Pâques, 1er mai, 25 et 26 décembre), après 9 h, et qu'aucun scan n'a
réussi depuis l'ouverture : au plus un par jour, un échec est retenté. Fermer l'appli pendant un
scan l'interrompt ; il repart à l'ouverture suivante. Sur un serveur hébergé, garder
`AUTO_SCAN=false` et lancer `python -m app.daily_scan --si-necessaire` par une tâche planifiée.

## Architecture

```
frontend/  React + TypeScript (Vite, Recharts) — ne parle qu'à l'API REST /api
backend/   FastAPI, SQLAlchemy, Alembic, environnement uv
  app/api/        routes REST : auth, scans, stocks, portfolio, backtests, alerts
  app/analysis/   indicators.py, scoring.py (score, risque, estimation), backtest.py
  app/market/     provider.py (sources de cours, repli, stockage), fundamentals.py
  app/news/       flux RSS Google Actualités + analyse OpenRouter
  app/services/   scanner, simulation, alerts (alertes, jamais d'ordre), backtester
  app/data/       sbf120.csv (France) et eurozone.csv (zone euro) : univers, secteurs, pays,
                  éligibilité ; etfs.csv (ETF éligibles)
  migrations/     migrations Alembic
```

| Méthode | Route | Rôle |
|---|---|---|
| POST | `/api/auth/register`, `/login`, `/logout` | session par cookie httpOnly, prolongée à chaque requête |
| GET/POST | `/api/auth/verify`, `/forgot`, `/reset`, `/delete` | confirmation d'adresse, mot de passe oublié, suppression du compte |
| GET/POST | `/api/admin/users`, `/{id}/approve`, `/{id}/reject` | validation des comptes (administrateur) |
| GET | `/api/scans/latest` | progression + dernier résultat (top, classement, marché, ETF) |
| GET | `/api/stocks/{ticker}` | séries cours / indicateurs pour les graphiques |
| GET | `/api/opportunities/track` | pertinence des recommandations passées |
| GET/POST | `/api/portfolio`, `/orders`, `/trades`, `/reset`, `/settings` | simulation |
| POST/GET | `/api/backtests`, `/api/backtests/latest` | backtest |
| POST/GET | `/api/backtests/walkforward`, `/walkforward/latest` | validation walk-forward |
| GET/POST | `/api/etfs`, `/api/etfs/simulate`, `/api/etfs/goal` | ETF et indices, plans, mode objectif |
| POST | `/api/auth/password` | changement de mot de passe (révoque les autres sessions) |
| GET/POST | `/api/alerts/email`, `/api/alerts/email/test` | configuration d'envoi, e-mail de test |
| GET/POST | `/api/alerts`, `/api/alerts/read` | alertes |

## Univers et référence

- **Univers** : par défaut, les 111 valeurs cotées à Paris (`UNIVERSE_PARIS_ONLY=true`), parce que
  les courtiers français imposent un montant minimum par ordre sur les marchés étrangers (1 525 €
  chez certains), ce qui rend ces titres inachetables en petites lignes. À `false`, l'univers
  couvre ~390 titres : SBF 120 (`sbf120.csv`) et, pour le reste de la zone euro (`eurozone.csv`), DAX, MDAX,
  AEX, AMX, BEL 20, FTSE MIB, IBEX 35, PSI, ATX, ISEQ 20 et OMX Helsinki 25, limités aux sociétés
  dont l'ISIN est d'un pays de la zone euro (Shell, Unilever, RELX, HAL… exclues). Les foncières
  exonérées d'impôt sur les sociétés (SIIC, SIR belges, SOCIMI, FBI, REIT irlandaises) sont marquées
  non éligibles. Tous les cours sont en euros. Compositions relevées fin 2026 (bibliothèque
  `pytickersymbols`, Wikipédia, Euronext) : à vérifier auprès de son courtier.
- **Référence** : elle suit l'univers, pour ne pas comparer des actions parisiennes à un indice
  européen. Univers parisien (défaut) → indice CAC 40 (`^FCHI`) et ETF Amundi CAC 40 (`CAC.PA`) ;
  univers zone euro → Euro Stoxx 50 (`^STOXX50E`) et ETF Amundi Euro Stoxx 50 II Acc (`MSE.PA`,
  capitalisant, éligible PEA, depuis
  2001) ; indice `^STOXX50E` avant sa création et pour le filtre de marché. L'ETF CAC 40 reste
  disponible dans l'écran ETF et la simulation.
- **Actualités** : les titres de presse sont cherchés en français ; les sociétés étrangères en ont
  souvent moins, et l'avis de l'IA y est plus souvent « pas d'actualité ».
- Premier scan : ~390 titres sur 15 ans, plusieurs minutes de téléchargement, puis ~1 Go de mémoire
  au plus pendant l'analyse.

**Univers daté (biais du survivant)** (`analysis/pit.py`) : backtest, walk-forward et calibration
ne retiennent, à chaque date passée, que les titres déjà parmi les 200 plus échangés ce jour-là
(capitaux échangés moyens sur 3 mois, connus la veille). Une valeur devenue grande depuis n'est
donc pas « connue d'avance ». Les sociétés disparues (rachetées, en faillite) restent absentes,
faute de cours gratuits : les résultats restent un peu embellis.

## Méthode d'analyse

**Indicateurs** (calculés en pandas) : moyennes mobiles 20/50/200, RSI 14, MACD 12/26/9,
stochastique lent 14/3/3, bandes de Bollinger (%B), ATR 14, ADX 14, performance 3 et 6 mois,
ratio de volumes, volatilité annualisée 60 séances, repli maximal sur un an.

**Score technique 0–100** = tendance 30 % + momentum 25 % + point d'entrée 25 % + volumes 10 % +
stabilité 10 %. Il favorise les titres en tendance haussière pris sur un repli. Pondérations
dans `scoring.py` (`WEIGHTS`).

**Fondamentaux** : pour les 40 meilleurs scores techniques, PER, croissance des bénéfices,
dette / fonds propres et ROE donnent un score fondamental 0–100. Le score global vaut
`technique + 0,2 × (fondamental − 50)`, soit ±10 points ; des données absentes ne changent rien.

**Diversification** : le top 20 (`TOP_N`) est plafonné à 4 titres par secteur (`MAX_PER_SECTOR`).

**Filtre de marché** : quand l'indice de référence est sous sa moyenne 200 séances, un bandeau le signale,
et le risque de chaque titre monte d'un cran.

**Dates de résultats** : une publication dans les 10 jours est signalée sur la carte.

**Évolution passée et horizon observé** (affichés sur les cartes, sans valeur de prévision : voir
le résultat du backtest) : le score est recalculé pour chaque jour de l'historique. On
relève ce que le cours a fait 10, 20, 40, 60 et 90 séances après chaque jour où le score était
comparable (≥ score actuel − 5), sur le titre lui-même s'il y a au moins 30 cas, sinon sur tout
l'univers. Gain affiché = médiane ; fourchette = 1ᵉʳ au 3ᵉ quartile ; horizon retenu = celui qui
maximise médiane / √durée.

**Risque 1–5** : volatilité annualisée (seuils 18 / 25 / 33 / 45 %), +1 si le repli sur un an
dépasse 35 %, ±1 selon l'actualité, +1 en marché défavorable. Stop suggéré : cours − 2 × ATR.

**Actualités** : pour le top, les titres de presse des 21 derniers jours sont envoyés au modèle
`openrouter/free` (`OPENROUTER_MODEL`), qui renvoie sentiment, confiance, synthèse, catalyseurs et
risques. Le score est ajusté de ±10 points au plus.

**Présentation de la société** (fiche d'une action) : description Yahoo en anglais. Le bouton
« Traduire en français » la traduit par MyMemory (gratuit, sans compte ; `TRANSLATOR_EMAIL` fait
passer le quota de 5 000 à 50 000 caractères par jour), avec l'IA en secours. La traduction est
gardée en base et réaffichée ensuite sans nouvel appel.

**Probabilité de faire mieux que l'ETF de référence** (`analysis/calibration.py`) : pour chaque
jour de l'historique de chaque titre, ses facteurs et la réponse à « a-t-il battu l'ETF de référence
(dividendes réinvestis ; l'indice avant la création de l'ETF) sur 10 à 250 séances ? ». Deux modèles
en concurrence par horizon : fréquence par tranche de 10 points de score technique, ou régression
logistique pénalisée sur les rangs du jour de cinq facteurs (score technique, momentum 12 mois hors
dernier mois, volatilité 60 séances, écart à la moyenne 200 séances, repli sur un an) et le secteur.
Fiabilité mesurée hors échantillon sur les 5 dernières années (chaque année prédite avec ce que l'on
savait avant elle) : score de Brier comparé à « toujours le taux moyen » ; le meilleur modèle est
retenu, avec l'effet de chaque facteur et le tableau annoncé / réalisé dans l'écran Simulation.
Fondamentaux et actualité n'y entrent pas (ils ne se rejouent pas sur le passé).

**Bilan en un coup d'œil** : en tête de « Fiabilité des prédictions » (écran Simulation), trois
verdicts résument la probabilité calibrée, l'avis de l'IA et l'écart annoncé / constaté des
recommandations arrivées à terme. Le détail suit dans les cartes.

**Bilan de l'IA des actualités** (`analysis/news_eval.py`, `GET /api/opportunities/news-evaluation`) :
chaque avis enregistré est confronté à l'écart entre le titre et l'ETF de référence sur les 20 séances
suivantes, à raison d'un avis par titre toutes les 4 semaines (fenêtres indépendantes). Verdict
(utile, trompeur, sans effet démontré) par corrélation de rang, à partir de 60 avis dont 15
positifs et 15 négatifs.

**Règles décidées par les mesures** (recalculées à chaque scan, affichées sous le titre de l'écran
Actions) : le bonus d'actualité est coupé si le bilan de l'IA conclut « sans effet démontré » ou
« trompeur » (les avis restent enregistrés pour que le bilan continue) ; si la probabilité de battre
l'ETF est fiable hors échantillon à 40 séances (gain de Brier positif), elle devient le premier
critère de présélection et de classement du top, la note départageant. Sinon, classement par la note.

**ETF** : neuf ETF éligibles PEA (`etfs.csv`) ont leur propre écran, séparé des actions ; ils
ne sont pas notés par le scan (voir « Écran ETF »).

## Écran ETF

- **Tableaux comparatifs** : rendement annualisé sur 1, 3, 5 et 10 ans, volatilité, perte maximale
  et début d'historique de chaque ETF ; et, à part, quatre indices (CAC 40, Euro Stoxx 50,
  S&P 500, Nasdaq-100) dont l'historique complet couvre les crises de 2000 et de 2008. Les
  indices ne sont pas achetables, ignorent les dividendes, et les indices américains sont en dollars.
- **Versements programmés** (`services/etf.py`) : rejoue sur l'historique réel un plan mensuel
  (premier jour de bourse du mois) sur 1 à 30 ans, avec versement initial facultatif.
  Résultat : total versé, valeur finale, rendement annuel pondéré par les dates de versement,
  net d'impôt selon l'âge du plan, pire moment par rapport aux sommes versées.
- **Répartition** : jusqu'à quatre supports avec leurs pourcentages, rééquilibrage annuel en option.
- **Frais** (`fees.py`) : pourcentage, minimum par ordre et forfait, combinables ; préréglages
  dans l'écran, valeurs par défaut dans `.env` (`ORDER_FEE_RATE`, `ORDER_FEE_MIN`, `ORDER_FEE_FIXED`).
- **Résultat selon la date de départ** : le même plan démarré chaque mois de l'historique, en
  courbe, avec le pire, le médian, le meilleur résultat et la part des plans terminés en perte.
- **Mode objectif** : pour une somme visée nette d'impôt et en euros d'aujourd'hui, calcule le
  versement mensuel qui aurait suffi dans 9 périodes passées sur 10, une sur deux, ou seulement
  les meilleures.
- Dans la simulation, les positions en actions et en ETF sont listées séparément.

## Backtest

`analysis/backtest.py` rejoue la stratégie sur 1 à 15 ans : à chaque revue, achat à l'ouverture
suivante des titres les mieux notés (score minimal, plafond sectoriel, filtre de marché
optionnel), à parts égales ; sortie au stop (N × ATR) ou à l'échéance ; frais sur chaque ordre.
Le résultat est comparé à l'univers équipondéré et à l'ETF de référence : rendement annualisé, perte
maximale, volatilité, Sharpe, détail par année.

Sorties : objectif de gain optionnel (vente dès qu'il est touché en séance) et stop suiveur
(remonté chaque soir à N × ATR sous la clôture, il remplace l'échéance). « Comparer les sorties »
rejoue aussi échéance seule, objectifs +10/+20/+30 % et stop suiveur, pour voir laquelle rapporte
le plus sur l'historique.

Limites : biais du survivant réduit mais pas supprimé (voir « Univers daté »),
fondamentaux et actualités non rejoués, exécution sans décalage de cours.

## Simulation et automatisation

- **Portefeuille fictif** : 10 000 € par défaut (plafond 150 000 € comme un PEA), ordres au
  dernier cours de clôture, frais de 0,5 %, pas de vente à découvert. Un achat reprend le stop,
  l'objectif et l'échéance de la dernière recommandation sur le titre. Un achat déjà fait se
  saisit avec sa date (cours de clôture de ce jour-là, ou prix réellement payé).
- **Frais** : taux unique (`ORDER_FEE_RATE`) ou par paliers (`ORDER_FEE_TIERS`, par exemple
  Crédit Agricole Invest Store Intégral : `500:0.0048,1000:0.0018` et `ORDER_FEE_RATE=0.0012`).
- **Surveillance en séance** (fenêtre ouverte uniquement) : toutes les 5 minutes entre 9 h et
  17 h 45, les cours du moment des positions (différés d'environ 15 min) sont comparés au stop et à
  l'objectif ; un bandeau prévient. Rien n'est enregistré : l'historique des analyses n'est pas touché.
- **Aucun ordre automatique** : l'appli n'achète ni ne vend jamais d'elle-même ; elle signale
  (alertes), l'utilisateur décide.
- **Scan quotidien** : `python -m app.daily_scan`, lancé par une tâche planifiée (cron), produit
  l'analyse commune puis envoie les alertes à chaque compte validé.
- **Alertes** : nouvelles entrées dans le top, positions au stop / à l'objectif / à l'échéance,
  raison d'achat disparue (score sous `EXIT_SCORE`, 50 par défaut, ou sortie du top), secteur
  au-delà de `MAX_SECTOR_PCT` % du montant investi
  (à partir de 3 actions détenues) (40 par défaut). Visibles dans l'application, et envoyées à l'adresse du compte
  si `SMTP_*` est renseigné (STARTTLS exigé). L'écran Compte indique la configuration détectée et
  envoie un e-mail de test. Une adresse Outlook, Hotmail ou Live ne peut pas servir d'expéditeur :
  Microsoft n'accepte plus l'authentification par mot de passe pour ces comptes.
- **Fiscalité** : gain net si tout était retiré aujourd'hui — 31,4 % avant 5 ans (12,8 % d'impôt
  sur le revenu + 18,6 % de prélèvements sociaux), 18,6 % après (taux 2026, modifiables dans `.env`).
- **Pertinence** : chaque recommandation est comparée au gain annoncé une fois sa durée écoulée.

## Données et base

- Les cours sont conservés dans la table `prices` et rafraîchis toutes les 6 heures. Si la
  source ne répond pas, les derniers cours en base sont utilisés.
- Sources : `yfinance`, puis en secours l'API « chart » de Yahoo interrogée directement. Les
  deux dépendent de Yahoo : le secours couvre une panne de la bibliothèque, pas de Yahoo.
- PostgreSQL : `uv sync --extra postgres` puis `DATABASE_URL` dans `.env` (ou le profil
  `postgres` de `docker-compose.yml`).
- Les indices (tickers commençant par `^`) sont téléchargés sur tout leur historique.
- Les titres que le scan n'a pas pu noter (ticker périmé, cotation arrêtée) sont listés sous
  le top, pour corriger `sbf120.csv` ou `eurozone.csv`. La mise à jour des listes reste manuelle.
- **Sauvegarde** : avant chaque scan quotidien, une copie datée de la base SQLite est écrite dans
  `backend/backups/` (API `backup` de SQLite, cohérente même pendant une écriture), et les sept
  plus récentes sont conservées. Rien n'est fait sous PostgreSQL : utiliser ses propres outils.
- Nouvelle migration après modification de `models.py` :
  `uv run alembic revision --autogenerate -m "description"`.

## Sécurité

- Mots de passe hachés en Argon2id, 12 caractères minimum, temps de réponse constant au login.
- JWT court dans un cookie `HttpOnly`, `SameSite=Strict`, `Secure` en production ; rien dans le
  `localStorage`. La déconnexion révoque tous les jetons émis.
- Anti-CSRF : en-tête `X-Requested-With` exigé sur les requêtes modifiantes, CORS limité aux
  origines déclarées.
- Limitation des tentatives de connexion par IP et par e-mail.
- Toutes les entrées validées par Pydantic ; tickers restreints à l'univers ; requêtes SQL via l'ORM.
- En-têtes : CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, HSTS en HTTPS, `no-store` sur l'API.
- Clés (OpenRouter, SMTP, signature) uniquement côté serveur, dans `.env` non versionné, jamais
  journalisées ; e-mails envoyés uniquement après STARTTLS.
- Titres de presse traités comme non fiables : XML analysé par `defusedxml`, consigne anti-injection,
  sortie du modèle validée par un schéma strict et bornée avant d'influencer le score.
- OpenAPI/Swagger désactivés en production.

## Mesures à refaire

Les chiffres publiés ici jusqu'au 11 décembre 2026 avaient été mesurés sur le SBF 120 seul,
avant l'élargissement à la zone euro puis le retour à un univers parisien, et avant le
changement de référence. Ils ne décrivaient plus ce que l'appli calcule : ils ont été retirés
plutôt que laissés en l'état.

À refaire sur l'univers courant, dans cet ordre :

1. **Backtest** (écran Backtest) : 10 ans, réglages par défaut. Relever le rendement annualisé
   de la stratégie, de l'univers équipondéré et de l'ETF de référence.
2. **Validation walk-forward** (même écran, en bas) : relever les stratégies retenues, s'il y en a.
3. **Calibration** : elle se recalcule à chaque scan ; relever le gain de Brier à 40 séances dans
   l'écran Simulation.

Ce que montrait la dernière mesure valable (SBF 120, 2016-2026, référence CAC 40) : la stratégie
rendait −2,6 % par an contre +10,4 % pour l'univers équipondéré et +9,2 % pour l'ETF, et aucune
des quatre stratégies de la validation walk-forward n'était retenue. Rien n'indique que le
changement d'univers y change quoi que ce soit, mais c'est à vérifier.

## Validation walk-forward

`analysis/walkforward.py` teste quatre stratégies à faible rotation — momentum 12 mois, faible
volatilité, leur combinaison, et le score PEA Radar — sous forme de portefeuilles équipondérés
des 10 ou 20 meilleurs titres, rééquilibrés chaque mois ou chaque trimestre.

Le réglage de chaque stratégie est choisi sur 3 ans (meilleur ratio de Sharpe), puis appliqué à
l'année suivante ; on avance d'un an et on recommence. Seules les années de test sont jugées.
« Sélection automatique » suit chaque année la stratégie la mieux classée sur les 3 années
précédentes.

Règle de verdict, fixée à l'avance : une stratégie n'est retenue que si son rendement annualisé
dépasse à la fois celui de l'ETF de référence et celui de l'univers équipondéré, et qu'elle bat l'ETF
au moins 60 % des années de test. L'univers équipondéré profite du même biais du survivant que
les stratégies, d'où l'obligation de le battre lui aussi.

L'écran Opportunités affiche un bandeau qui rappelle le résultat du dernier backtest : tant que
le classement ne bat pas ses références, les cartes ne sont pas des recommandations d'achat.

## Limites connues

- Les cours et fondamentaux viennent de Yahoo Finance (non officiel) ; la couverture des
  fondamentaux et des dates de résultats est inégale sur les valeurs françaises.
- Les compositions d'indices (relevées fin 2026), les secteurs, l'éligibilité PEA et la liste d'ETF (`app/data/`)
  sont à vérifier et à tenir à jour.
- L'estimation de gain est mesurée sur le même historique que celui qui sert au classement :
  elle est optimiste par construction. Le backtest et la simulation servent à la confronter à la réalité.
- Limiteur de débit, cache mémoire et planificateur : prévus pour une seule instance.
