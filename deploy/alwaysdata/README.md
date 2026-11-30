# Déploiement sur alwaysdata

L'application tourne comme un site de type **Programme utilisateur** : uvicorn sert l'API et
le front compilé, alwaysdata fournit le HTTPS. Le front est compilé par GitHub Actions sur la
branche `alwaysdata` ; le serveur n'a besoin ni de Node.js ni de compilation.

## Offre à choisir

Mesuré sur PEA Radar : ~130 Mo de RAM au repos, ~350 Mo pendant un scan avec 10 ans de cours,
davantage avec les 15 ans réels. **L'offre gratuite (256 Mo) ne suffit pas** : le scan serait
interrompu faute de mémoire. Prendre au minimum l'offre **Small (1 Go de RAM)**.
Disque : ~250 Mo pour l'application, quelques dizaines de Mo pour la base.

## Première installation

1. **Accès SSH** : *Accès distant > SSH*, activer la connexion par mot de passe (ou ajouter
   une clé), puis `ssh <compte>@ssh-<compte>.alwaysdata.net`.
2. **Installer** :

   ```bash
   git clone --depth 1 -b alwaysdata https://github.com/bastien37/pea-radar ~/pea-radar
   ~/pea-radar/deploy/alwaysdata/deploy.sh
   ```

   Le script installe uv et les dépendances (Python 3.13 d'alwaysdata), puis crée
   `~/pea-radar/backend/.env` avec une `SECRET_KEY` aléatoire, `ENVIRONMENT=prod`,
   `COOKIE_SECURE=true`, l'adresse `https://<compte>.alwaysdata.net` et une base SQLite dans
   `~/pea-radar-data/` (hors du code, donc jamais touchée par une mise à jour).
3. **Clé OpenRouter** : `nano ~/pea-radar/backend/.env`, renseigner `OPENROUTER_API_KEY`.
4. **Créer le site** : *Web > Sites > Ajouter un site*
   - Adresses : `<compte>.alwaysdata.net` (ou votre domaine : l'ajouter aussi dans `CORS_ORIGINS`)
   - Type : **Programme utilisateur**
   - Commande : `/home/<compte>/pea-radar/deploy/alwaysdata/start.sh --host $IP --port $PORT`
   - Onglet SSL : cocher **Forcer le HTTPS**
   - Avancé : **Temps d'inactivité** porté à 120 minutes (voir plus bas)
5. **Créer votre compte tout de suite** : ouvrir `https://<compte>.alwaysdata.net`. Le premier
   compte créé est le seul autorisé ; ne laissez pas le site en ligne sans l'avoir créé.

## Scan planifié : réveiller le site

alwaysdata arrête le processus d'un site après le temps d'inactivité sans requête et le
relance à la requête suivante. Le planificateur intégré ne tourne donc que si le site est
éveillé. Dans *Avancé > Tâches planifiées*, ajouter :

- Type : **URL à appeler** → `https://<compte>.alwaysdata.net/api/health`
- Fréquence (cron) : `*/15 18-19 * * 1-5`

Le site reste ainsi éveillé de 18 h à 20 h les jours ouvrés, et le scan de `SCAN_SCHEDULE`
(18:30 par défaut) part dans la minute. S'il est manqué, il part à la visite suivante du jour.

Un calcul long (scan, backtest, walk-forward) s'arrête si le site s'endort : garder l'onglet
ouvert pendant le calcul (il interroge le serveur) ou allonger le temps d'inactivité. Au
redémarrage, les calculs coupés sont marqués « Interrompu » et peuvent être relancés.

## Mises à jour

Chaque push sur `main` dont la CI passe régénère la branche `alwaysdata`. Ensuite, en SSH :

```bash
~/pea-radar/deploy/alwaysdata/deploy.sh
```

puis *Web > Sites > Redémarrer*. Les migrations de la base s'appliquent au démarrage.

Redémarrage automatique (facultatif) : créer un jeton dans *Profil > Jetons d'API*, noter
l'identifiant du site (colonne ID de *Web > Sites*), puis :

```bash
printf 'ALWAYSDATA_API_KEY=%s\nALWAYSDATA_SITE_ID=%s\n' 'le-jeton' '123456' > ~/pea-radar-data/deploy.env
chmod 600 ~/pea-radar-data/deploy.env
```

## Options

- **PostgreSQL** : créer base et utilisateur dans *Bases de données > PostgreSQL*, remplacer
  `DATABASE_URL` dans `.env` (modèle en commentaire), relancer `deploy.sh` (il installe le
  pilote) puis redémarrer. La base SQLite n'est pas migrée automatiquement.
- **E-mails d'alerte** : créer une adresse dans *E-mails > Adresses*, puis
  `SMTP_HOST=smtp-<compte>.alwaysdata.net`, `SMTP_PORT=587`, `SMTP_USER` / `SMTP_FROM` =
  cette adresse, `SMTP_PASSWORD` = son mot de passe. Tester depuis l'écran Compte.
- **Sauvegarde** : la base est le fichier `~/pea-radar-data/pea_radar.db` ; alwaysdata
  sauvegarde le compte chaque jour.

## Sécurité propre à l'hébergement

- `start.sh` fait confiance à l'en-tête `X-Forwarded-For` posé par le proxy d'alwaysdata, pour
  que la limite de tentatives de connexion s'applique à l'adresse réelle du visiteur.
- `.env` et `deploy.env` sont créés en `chmod 600`, hors du dépôt.
- Un seul processus uvicorn (pas de `--workers`) : limiteur, cache et planificateur sont en
  mémoire. alwaysdata ne lance jamais deux instances d'un même site.

Journaux : *Web > Sites*, puis le journal du site, ou le dossier `~/admin/logs/`.
