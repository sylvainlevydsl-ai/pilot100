# Polyphony — moteur de dialogue direct Claude–ChatGPT (candidate v2.3)

Source récupérée telle quelle depuis le conteneur Railway du service `adventurous-compassion`
(déploiement `a1950ef1-5fe7-40e3-b569-6196895b0a9b`) le 26 décembre 2026, fichier par fichier
via la console Railway, empreintes comparées (voir MANIFESTE.json). Aucune clé, aucune variable
d'environnement, aucun secret inclus — `OPENAI_API_KEY` et `ANTHROPIC_API_KEY` sont lus depuis
l'environnement par `polyphony_engine.py`.

Statut tel que vérifié le 26 décembre 2026 : 50 tests locaux réussis, 3/3 dialogues réels complets,
12/12 appels fournisseurs, 6/6 citations réciproques vérifiées. Contrôle fait au niveau de la
fonction HTTP FastAPI dans le conteneur, pas sur le domaine public ; la disponibilité HTTP du
service après redéploiement reste à vérifier.

## Déploiement durable (ce qui manquait au 26 décembre)

Le moteur tournait depuis une source locale copiée à la main dans le conteneur Railway, sans
dépôt relié — donc non reproductible et non versionné. Ce dossier comble ce point : relier ce
dépôt (racine `dialogue-engine/`) à un service Railway (nouveau, ou en remplaçant la source
locale du service `adventurous-compassion`) rend le déploiement reproductible et review-able.

Étapes restantes, hors de portée d'un push de code seul :
1. Dans Railway, régler la racine du service sur `dialogue-engine/` de ce dépôt (au lieu d'une
   source locale), ou créer un nouveau service pointant dessus.
2. Vérifier `/`, l'authentification, les limites de tours, et au moins un dialogue complet sur
   `/debate` après le redéploiement.
3. Vérifier que le relais étudiant existant continue de fonctionner et qu'aucune variable en
   attente n'est appliquée par inadvertance (voir Polyphony_Dialogue_Railway_Bilan_2026-12-26.md).

Jamais inclure de clé API dans ce dossier.
