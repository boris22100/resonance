# Resonance

Interface web conteneurisée pour [tiddl](https://github.com/oskvr37/tiddl) : connexion Tidal en un clic (flux « device code »), choix du dossier de destination, suivi des téléchargements. Plus de Python, de FFmpeg ni de PATH à gérer sous Windows.

> Abonnement Tidal actif requis. Usage personnel uniquement : tiddl n'est pas affilié à Tidal et son auteur rappelle que l'usage doit respecter les CGU de Tidal et la loi locale.

## Démarrage

```bash
cp .env.example .env     # éditez MUSIC_DIR (ex. D:/Musique/Tidal sous Windows)
docker compose up -d --build
```

Ouvrez http://localhost:8080 → « Se connecter à Tidal » → ouvrez le lien affiché, validez, c'est tout.

## Choix du répertoire
Docker ne peut pas parcourir tout votre disque : on choisit **deux niveaux** :
1. `MUSIC_DIR` dans `.env` = dossier racine de l'hôte monté sur `/music`.
2. Dans l'interface : sous-dossier (création possible), confiné à `/music` (anti path-traversal côté serveur).

## Le piège du tuto, et comment il est traité
- **Python 3.12 → tiddl 2.8.0 en silence** : tiddl 3.x exige Python ≥ 3.13. Avec le Python 3.12 du tuto, `pip install tiddl` choisit la 2.8.0 (syntaxe `tiddl url … download`, bug `facebookUid`). L'image utilise Python 3.13 + `tiddl==3.4.4` (épinglé dans `requirements.txt`, syntaxe `tiddl download -p … url …`).
- **`facebookUid`** : obligatoire (`int`) en 2.8.0, déjà optionnel en 3.4.4. `patch_facebookuid.py` est exécuté au build : idempotent, no-op en 3.x, build en échec si le champ reste obligatoire. À utiliser si vous rétrogradez tiddl en 2.x dans `requirements.txt` (changez alors l'image de base et les commandes dans `app/main.py`).
- **FFmpeg / PATH / alias Microsoft Store** : installé dans l'image, sans objet.

## Sécurité
- Port publié sur `127.0.0.1` uniquement : l'interface n'a pas d'authentification et détient votre jeton Tidal (volume `resonance-config`). Pour l'exposer, placez-la derrière un reverse proxy avec authentification.
- Les URL sont validées par liste blanche et le CLI est lancé sans shell.

## CI (GitHub Actions)
`.github/workflows/ci.yml` : tests (pytest, Python 3.13), vulnérabilités (pip-audit sur `requirements.txt` + Trivy sur l'image), secrets (gitleaks), accessibilité (pa11y-ci, WCAG 2 AA), puis build de l'image **linux/amd64 uniquement** publiée sur `ghcr.io/<owner>/resonance` (branche `main` et tags `v*`). Dependabot surveille pip, Docker et Actions.
