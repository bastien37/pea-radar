#!/usr/bin/env bash
# Installation et mise à jour de PEA Radar sur alwaysdata, à lancer en SSH :
#   ~/pea-radar/deploy/alwaysdata/deploy.sh
# Récupère la branche « alwaysdata » (code + front déjà compilé par GitHub Actions),
# installe les dépendances Python avec uv, crée backend/.env la première fois, puis
# redémarre le site si l'API alwaysdata est configurée.
set -euo pipefail

main() {
    local repo="${PEA_REPO:-https://github.com/bastien37/pea-radar}"
    local branch="${PEA_BRANCH:-alwaysdata}"
    local app_dir="${PEA_APP_DIR:-$HOME/pea-radar}"
    local data_dir="${PEA_DATA_DIR:-$HOME/pea-radar-data}"
    local account
    account="$(basename "$HOME")"
    umask 077
    mkdir -p "$data_dir"

    echo "==> Code (branche $branch)"
    if [ -d "$app_dir/.git" ]; then
        git -C "$app_dir" fetch --depth 1 origin "$branch"
        git -C "$app_dir" reset --hard FETCH_HEAD
    else
        git clone --depth 1 --branch "$branch" "$repo" "$app_dir"
    fi
    git -C "$app_dir" log -1 --format='    %h %s'
    [ -f "$app_dir/frontend/dist/index.html" ] || {
        echo "frontend/dist absent : la branche $branch doit être produite par GitHub Actions." >&2
        exit 1
    }

    echo "==> uv"
    export PATH="$HOME/.local/bin:$PATH"
    if ! command -v uv >/dev/null; then
        curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
    fi

    cd "$app_dir/backend"
    if [ ! -f .env ]; then
        echo "==> Création de backend/.env (compte $account)"
        local key
        key="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
        sed -e "s/__COMPTE__/$account/g" -e "s/__SECRET_KEY__/$key/" \
            "$app_dir/deploy/alwaysdata/env.example" > .env
        chmod 600 .env
        echo "    Renseignez OPENROUTER_API_KEY dans $app_dir/backend/.env"
    fi

    echo "==> Dépendances Python"
    # Interpréteur fourni par alwaysdata (pas de téléchargement : le disque est compté).
    local python extras=()
    python="$(PYTHON_VERSION="${PYTHON_VERSION:-3.13}" python -c 'import sys; print(sys.executable)')"
    grep -q '^DATABASE_URL=postgresql' .env && extras=(--extra postgres)
    UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy \
        uv sync --locked --no-dev --python "$python" "${extras[@]}"
    uv cache clean >/dev/null 2>&1 || true
    .venv/bin/python -c "import app.main" # configuration et imports valides avant redémarrage
    chmod +x "$app_dir/deploy/alwaysdata/start.sh"

    restart "$account" "$data_dir/deploy.env"
    echo "==> Terminé. Espace disque occupé :"
    du -sh "$app_dir" "$data_dir"
}

restart() {
    local account="$1" conf="$2"
    # Facultatif : ALWAYSDATA_API_KEY et ALWAYSDATA_SITE_ID dans ~/pea-radar-data/deploy.env
    [ -f "$conf" ] && . "$conf"
    if [ -n "${ALWAYSDATA_API_KEY:-}" ] && [ -n "${ALWAYSDATA_SITE_ID:-}" ]; then
        echo "==> Redémarrage du site $ALWAYSDATA_SITE_ID"
        curl -fsS -X POST --basic --user "$ALWAYSDATA_API_KEY account=$account:" \
            "https://api.alwaysdata.com/v1/site/$ALWAYSDATA_SITE_ID/restart/" >/dev/null
    else
        echo "==> Redémarrez le site depuis l'administration (Web > Sites > Redémarrer)"
    fi
}

main "$@" # tout le script est lu avant que git ne le remplace
exit
