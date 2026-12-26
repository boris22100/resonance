# Resonance

Interface web conteneurisée pour [tiddl](https://github.com/oskvr37/tiddl) (Tidal) et [qobuz-dl Ultimate](https://github.com/Sei969/qobuz-dl) (Qobuz) : connexion, choix du dossier de destination et suivi des téléchargements. Python, FFmpeg et les CLI sont installés dans l’image Docker.

> Un abonnement payant actif pour le service choisi est requis. Usage personnel uniquement : ces outils ne sont pas affiliés aux plateformes et leur usage doit respecter leurs CGU et la loi locale.

## Démarrage

Prérequis : Docker Engine ou Docker Desktop avec Compose v2.

```bash
cp .env.example .env     # éditez MUSIC_DIR (ex. D:/Musique sous Windows)
docker compose up -d --build
```

Ouvrez [http://localhost:8080](http://localhost:8080) et choisissez le service. Pour Tidal, cliquez sur « Se connecter à Tidal », ouvrez le lien affiché et validez l'appareil.

## Configuration Qobuz

`qobuz-dl Ultimate` n'accepte plus la connexion par mot de passe. Dans Resonance :

1. Connectez-vous à [play.qobuz.com](https://play.qobuz.com) dans votre navigateur.
2. Ouvrez les outils développeur avec F12, puis « Application » ou « Stockage ».
3. Dans « Local Storage » → « https://play.qobuz.com », ouvrez `localuser` et copiez la valeur de `token`.
4. Dans Resonance, choisissez **Qobuz**, saisissez votre e-mail et ce jeton, puis cliquez sur « Connecter Qobuz ».

L’indicateur « Connecté » confirme seulement la présence d’un jeton configuré : sa validité et les droits de l’abonnement sont vérifiés par `qobuz-dl` lors du premier téléchargement.

Le jeton est transmis au CLI par stdin et n’apparaît ni dans les arguments ni dans les journaux de Resonance. La configuration générée désactive le trousseau OS et la récupération automatique des paroles. Le jeton est enregistré dans `qobuz-dl/config.ini` sur le volume `resonance-config`, avec le mode `0600`. Ne partagez ni ce fichier ni le jeton.

## Choix du répertoire
Docker ne peut pas parcourir tout votre disque : on choisit **deux niveaux** :
1. `MUSIC_DIR` dans `.env` = dossier racine de l'hôte monté sur `/music`.
2. Dans l'interface : sous-dossier (création possible), confiné à `/music` (anti path-traversal côté serveur).

## Versions embarquées et compatibilité Tidal
- L’image utilise Python 3.13 et FFmpeg. Les versions `tiddl==3.4.4` et `qobuz-dl-ultimate==2.7.4` sont épinglées dans `requirements.txt`.
- `tiddl==3.4.4` exige Python ≥ 3.13 et utilise la syntaxe `tiddl download -p … url …`.
- `patch_facebookuid.py` est un garde-fou idempotent pour les anciennes versions 2.x de tiddl. Il est sans effet avec la version 3.4.4 embarquée et fait échouer le build si `facebookUid` reste obligatoire.

## Sécurité
- Port publié sur `127.0.0.1` uniquement : l'interface n'a pas d'authentification et détient vos jetons Tidal et Qobuz (volume `resonance-config`). Pour l'exposer, placez-la derrière un reverse proxy avec authentification.
- Les ressources sont normalisées en identifiants ou URL canoniques, avec une liste blanche des hôtes pour les URL distantes. Les CLI sont lancés sans shell.

## CI (GitHub Actions)
`.github/workflows/ci.yml` exécute les tests (pytest, Python 3.13), pip-audit, gitleaks, pa11y-ci (WCAG 2 AA), puis le build **linux/amd64**, Trivy et un smoke test. Les pull requests sont testées sans publication. L’image est publiée sur `ghcr.io/<owner>/resonance` lors des pushs sur `main`, des tags `v*` et des exécutions planifiées. Dependabot surveille pip, Docker et GitHub Actions.
