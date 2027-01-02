# Resonance

Interface web conteneurisée pour [tiddl](https://github.com/oskvr37/tiddl) (Tidal) et [qobuz-dl Ultimate](https://github.com/Sei969/qobuz-dl) (Qobuz) : connexion, choix du dossier de destination, suivi des téléchargements et import de playlists publiques. Python, FFmpeg et les CLI sont installés dans l’image Docker.

> Un abonnement payant actif pour le service choisi est requis. Usage personnel uniquement : ces outils ne sont pas affiliés aux plateformes et leur usage doit respecter leurs CGU et la loi locale.

## Application Android autonome

Un client natif Kotlin/Jetpack Compose est en cours de développement dans [`android/`](android/README.md), indépendamment du service Docker. Le MVP actuel permet de rechercher et télécharger des titres **Tidal en HIGH/M4A ou LOSSLESS/FLAC** sur Android 10+, avec stockage du jeton dans Android Keystore et téléchargements en arrière-plan. Le Hi-Res DASH, le renouvellement du jeton et les playlists ne sont pas encore pris en charge par ce client.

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

L’indicateur « Connecté » confirme seulement la présence d’un jeton et d’un `app_id` configurés : leur validité et les droits de l’abonnement sont vérifiés lors de la première utilisation.

Le jeton est transmis au CLI par stdin et n’apparaît ni dans les arguments ni dans les journaux de Resonance. La configuration générée désactive le trousseau OS et la récupération automatique des paroles. Le jeton est enregistré dans `qobuz-dl/config.ini` sur le volume `resonance-config`, avec le mode `0600`. Ne partagez ni ce fichier ni le jeton.

## Import de playlists

L’onglet **Import de playlist** apparaît dès qu’un compte Tidal ou Qobuz est connecté. Il permet de créer une playlist dans ce compte à partir de l’URL publique d’une playlist **Spotify, Apple Music, Deezer ou YouTube Music**. Aucun identifiant du service source ni service de transfert tiers n’est utilisé.

1. Choisissez le compte de destination connecté.
2. Collez l’URL d’une playlist source publique, accessible sans connexion.
3. Facultativement, choisissez son nom, puis cliquez sur **Importer dans le compte**.

L’import **crée une playlist privée** dans le compte de destination et y ajoute les titres reconnus ; il ne télécharge aucun fichier audio. La recherche utilise l’ISRC lorsqu’il est disponible, puis une correspondance prudente du titre, de l’artiste et de la durée. Les titres non trouvés, ambigus ou en doublon sont listés dans le rapport. Si aucune correspondance fiable n’est trouvée, aucune playlist n’est créée.

Limites et particularités :
- 500 titres source maximum, ajoutés par lots de 100 avec une pause de 120 ms entre les recherches ;
- la page publique Spotify n'expose que les 50 premiers titres : l’import peut donc être incomplet et un avertissement l’indique ;
- les pages publiques peuvent changer ou refuser l’accès : dans ce cas, l’import échoue avant la création ;
- si la playlist est créée puis que l’ajout est interrompu, elle peut rester **partielle** : son lien, le nombre de titres ajoutés et le rapport d’erreur sont conservés dans le suivi.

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
- L’import valide chaque URL source, pagination et redirection avant la requête, limite la taille des réponses et refuse les redirections des API de destination. Les jetons Tidal et Qobuz ne sont jamais inclus dans les rapports ou les journaux.

## CI (GitHub Actions)
`.github/workflows/ci.yml` exécute les tests (pytest, Python 3.13), pip-audit, gitleaks, pa11y-ci (WCAG 2 AA), puis le build **linux/amd64**, Trivy et un smoke test. `.github/workflows/android.yml` exécute les tests JVM, le lint et le build de l’APK Android. Les pull requests sont testées sans publication sur un store ou un registre ; l’APK debug Android est déposé comme artifact temporaire. L’image est publiée sur `ghcr.io/<owner>/resonance` lors des pushs sur `main`, des tags `v*` et des exécutions planifiées. Dependabot surveille pip, Docker, Gradle et GitHub Actions.
