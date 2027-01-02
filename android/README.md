# Resonance Android — MVP autonome Tidal

Client Android natif **Kotlin + Jetpack Compose** qui fonctionne sans le service Docker Resonance. Cette version remplace le précédent MVP Qobuz par une chaîne **Tidal** : connexion par jeton d’accès, recherche de titres et téléchargement **HIGH/M4A** ou **LOSSLESS/FLAC** dans `Music/Resonance`.

> Abonnement Tidal actif requis. Usage personnel uniquement. Le projet n’est pas affilié à Tidal et doit respecter ses CGU ainsi que la loi locale.

## Périmètre du MVP

- Android 10 (API 29) ou supérieur, interface Compose en français.
- Validation du jeton avec `sessions`, qui fournit aussi le pays utilisé pour la recherche.
- Recherche de 20 titres disponibles, avec choix **HIGH/M4A** ou **LOSSLESS/FLAC**.
- Lecture des manifests BTS directs non chiffrés et utilisation du premier miroir de fichier complet.
- Téléchargement via MediaStore, sans permission de stockage large.
- WorkManager, contrainte réseau, retries exponentiels et notification de premier plan avec progression.
- Jeton chiffré en AES-GCM avec une clé non exportable d’Android Keystore.

Limites explicites de cette version :

- Tidal uniquement ; l’ancien client Qobuz est supprimé de cette version.
- Pas de Hi-Res DASH, de manifest chiffré ni de renouvellement automatique du jeton. Une réponse 401 demande de saisir un nouveau jeton.
- Pas encore d’albums, de playlists, de pochettes ou de tags audio.
- Les appels avec un compte réel n’ont pas été exécutés pendant le développement : la chaîne de téléchargement doit encore être validée sur un appareil avec un abonnement de test.

## Build

Prérequis : JDK 21, Android SDK Platform 36 et Build Tools 36.0.0.

```bash
cd android
./gradlew testDebugUnitTest lintDebug assembleDebug
```

L’APK debug est généré dans `app/build/outputs/apk/debug/app-debug.apk`. Le workflow `.github/workflows/android.yml` exécute les mêmes vérifications et dépose `resonance-android-tidal-debug` dans les artifacts GitHub Actions pendant 14 jours, sans publication sur un store.

L’artifact est signé avec la clé **debug** et réservé aux tests personnels. Android peut demander d’autoriser l’installation depuis une source inconnue. Si une version debug précédente est installée, désinstallez-la d’abord en cas de conflit de signature. Ce build ne convient pas à une distribution en production.

## Connexion

1. Dans votre configuration `tiddl` existante, ouvrez `auth.json`.
2. Copiez uniquement la valeur du champ `token`. Ne copiez pas `refresh_token` et ne fournissez aucun `client_secret`.
3. Collez ce jeton d’accès dans Resonance Android et touchez **Connecter Tidal**.

Le jeton donne accès au compte : ne le partagez pas. Il est validé avant enregistrement, chiffré sur l’appareil et exclu des sauvegardes Android. Il n’est jamais placé dans les données WorkManager, les URL, les notifications ou les journaux. Les URL de manifests signées ne sont pas journalisées.

## Vérifications

Les 27 tests JVM utilisent des manifests synthétiques et MockWebServer : session et pays, recherche, paramètres de qualité, parseur FLAC/M4A, refus des manifests chiffrés/DASH, validation des CDN, redirections, limites de réponse, progression et ViewModel.

Aucune requête de recherche ou de téléchargement n’a été faite avec un vrai compte pendant le développement.

## Étapes suivantes

- Valider HIGH et LOSSLESS sur appareil avec un compte de test.
- Ajouter le renouvellement OAuth avec des identifiants fournis par l’utilisateur, sans copier ceux de `tiddl`.
- Ajouter le Hi-Res DASH, les albums, les playlists, les pochettes et les métadonnées.
- Ajouter des tests instrumentés MediaStore/Keystore sur émulateur.
