# Déployer Pilot 100 sur Railway

Pourquoi Railway et pas cette session : le réseau sortant d'une session
Claude (ce conteneur, ou le pont vers votre Mac) passe par la liste
blanche du compte, qui bloque Tavily et OpenAI (vérifié le 23 déc. 2026).
Un service Railway a un accès réseau normal, sans ce filtre, parce qu'il
tourne hors de toute session Claude.

**Tout ce qui suit touche à votre compte, vos clés ou votre carte bancaire
— donc à faire par vous, dans les interfaces de Railway et des
fournisseurs, jamais collé dans ce chat.** Je peux relire ce que vous
copiez-collez ici si une étape bloque, sans jamais voir les vraies clés.

## 0. Ce qui est déjà prêt dans le dépôt (poussé le 23 déc. 2026)

- `Dockerfile` — une seule image, trois rôles possibles.
- `docker-entrypoint.sh` — choisit le rôle (`collect` / `analyse` /
  `dashboard`) selon la variable d'environnement `SERVICE_ROLE`.
- `railway.toml` — dit à Railway d'utiliser ce Dockerfile.
- `cli/dashboard.py` — écoute désormais sur le port `$PORT` que Railway
  fournit automatiquement.

## 1. Créer le projet Railway

1. railway.app → New Project → **Deploy from GitHub repo** →
   `sylvainlevydsl-ai/pilot100`.
2. Railway détecte le `Dockerfile` et propose un premier service — ne le
   configurez pas encore, on va en faire trois à partir de la même image.

## 2. Ajouter la base Postgres+pgvector

Le Postgres « officiel » proposé par Railway dans son catalogue de
templates n'a PAS pgvector préinstallé. Le plus simple :

1. Dans le projet → **+ New** → **Docker Image**.
2. Image : `pgvector/pgvector:pg16` (image officielle du projet pgvector,
   Postgres 16 avec l'extension déjà compilée).
3. Ajoutez un volume persistant monté sur `/var/lib/postgresql/data`
   (sinon les données disparaissent à chaque redéploiement).
4. Variables à définir sur ce service : `POSTGRES_USER`,
   `POSTGRES_PASSWORD` (choisissez un mot de passe fort vous-même —
   jamais ici), `POSTGRES_DB=pilot100`.
5. Une fois démarré, notez l'URL de connexion interne que Railway
   affiche (`postgresql://...@postgres.railway.internal:5432/pilot100`)
   — c'est votre `PILOT100_DB_DSN`.

## 3. Appliquer le schéma (une seule fois)

Depuis votre machine, avec la CLI Railway (`railway login`, `railway
link` sur ce projet) :

```bash
railway run --service <nom-du-service-postgres> psql "$DATABASE_URL" -f schema/schema.sql
```

(ou copiez-collez le contenu de `schema/schema.sql` dans l'onglet
« Query » du service Postgres sur railway.app, si vous préférez ne pas
installer la CLI).

## 4. Créer les trois services applicatifs

Toujours dans le même projet Railway, trois services **à partir du même
dépôt GitHub** (Railway reconstruit la même image Docker pour chacun) :

| Service | `SERVICE_ROLE` | Réseau public | Rôle |
|---|---|---|---|
| `pilot100-collect` | `collect` | non | DISCOVER/COLLECT/AUTHENTICATE/DEDUPLICATE |
| `pilot100-analyse` | `analyse` | non | READ/ANALYSE |
| `pilot100-dashboard` | `dashboard` | oui (Generate Domain) | tableau de bord |

Pour chacun, variables d'environnement (Settings → Variables) :

```
PILOT100_DB_DSN=<l'URL interne notée à l'étape 2>
PILOT100_RUN_NAME=<nom du run réel, pas "validate-phase2">
PILOT100_HARD_SPEND_CAP_USD=<votre plafond réel>
PILOT100_WARN_SPEND_CAP_USD=<en dessous du plafond dur>
PILOT100_STORAGE_ROOT=/app/data
ANTHROPIC_API_KEY=<votre vraie clé>
OPENAI_API_KEY=<votre vraie clé>
SEARCH_API_PROVIDER=tavily
SEARCH_API_KEY=<votre vraie clé Tavily>
SERVICE_ROLE=collect   # ou analyse, ou dashboard selon le service
```

(Noms exacts — copiés directement de `config/settings.py`, pas
reconstruits de mémoire. Si une variable manque au démarrage,
`pydantic-settings` fait échouer le service tout de suite avec le nom
exact de la variable manquante, plutôt que d'échouer silencieusement
plus tard.)

`pilot100-collect` et `pilot100-analyse` n'ont besoin d'aucun domaine
public. `pilot100-dashboard` seul doit avoir **Generate Domain** activé
(Settings → Networking) si vous voulez le consulter depuis un
navigateur.

## 5. Avant de lancer un vrai mandat

Toujours en attente, comme déjà signalé :
- un vrai sujet de recherche,
- `sources/allowlist.yaml` peuplé et validé domaine par domaine,
- un petit test réel (3-5 documents) avant les 100 documents complets.

Une fois les trois services démarrés sans erreur et `sources/allowlist.yaml`
rempli, la commande pour lancer un mandat reste celle de
`docs/HANDOVER.md` (`python -m cli.pilot100 init-run ...` puis `submit`),
exécutée via `railway run` ou directement dans un des services — à faire
quand vous aurez confirmé le sujet et le plafond réels.
