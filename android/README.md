# Resonance Android — MVP autonome

Client Android natif **Kotlin + Jetpack Compose** qui fonctionne sans le service Docker Resonance. Cette première version valide une chaîne complète Qobuz en **MP3 direct** : connexion par jeton, recherche de titres et téléchargement dans `Music/Resonance`.

> Abonnement Qobuz actif requis. Usage personnel uniquement. Le projet n’est pas affilié à Qobuz et doit respecter ses CGU ainsi que la loi locale.

## Périmètre du MVP

- Android 10 (API 29) ou supérieur, interface Compose en français.
- Validation du jeton avec le profil Qobuz, puis recherche de 20 titres.
- Téléchargement MP3 direct dans `Music/Resonance` via MediaStore, sans permission de stockage large.
- WorkManager, contrainte réseau, retries exponentiels et notification de premier plan avec progression.
- Jeton chiffré en AES-GCM avec une clé non exportable d’Android Keystore.

Limites explicites de cette version :

- Qobuz uniquement, pas encore Tidal.
- MP3 direct uniquement, pas de FLAC/Hi-Res ni de repli par segments chiffrés.
- Pas encore d’albums, de playlists, de pochettes ou de tags audio.
- La configuration éphémère du player Qobuz peut changer et nécessiter une mise à jour du parseur.
- Les appels avec un compte réel n’ont pas été exécutés pendant le développement : la chaîne de téléchargement doit encore être validée sur un appareil avec un abonnement de test.

## Build

Prérequis : JDK 21, Android SDK Platform 36 et Build Tools 36.0.0.

```bash
cd android
./gradlew testDebugUnitTest lintDebug assembleDebug
```

L’APK debug est généré dans `app/build/outputs/apk/debug/app-debug.apk`. Le workflow `.github/workflows/android.yml` exécute les mêmes vérifications sur les pull requests et dépose l’APK dans les artifacts GitHub Actions pendant 14 jours, sans publication sur un store.

L’artifact est signé avec la clé **debug** et réservé aux tests personnels. Android peut demander d’autoriser l’installation depuis une source inconnue. Il ne convient pas à une distribution en production.

## Connexion

1. Connectez-vous à [play.qobuz.com](https://play.qobuz.com) dans un navigateur.
2. Ouvrez les outils développeur, puis **Application** ou **Stockage**.
3. Dans **Local Storage** → `https://play.qobuz.com`, ouvrez `localuser` et copiez la valeur de `token`.
4. Collez ce jeton dans Resonance Android et touchez **Connecter Qobuz**.

Le jeton donne accès au compte : ne le partagez pas. Il est validé avant enregistrement, chiffré sur l’appareil et exclu des sauvegardes Android. Il n’est jamais placé dans les données WorkManager, les URL, les notifications ou les journaux. Les candidats de configuration du player restent en mémoire et les URL signées ne sont pas journalisées.

## Vérifications

Les tests JVM utilisent des bundles synthétiques et MockWebServer : signature, parseur, validation du jeton, recherche, erreurs assainies, redirections, limites de réponse, progression et ViewModel. Le parseur a également été validé une fois contre le bundle public Qobuz actuel, sans afficher ses valeurs.

Aucune requête de recherche ou de téléchargement n’a été faite avec un vrai compte pendant le développement.

## Étapes suivantes

- Valider le MP3 direct sur appareil, puis ajouter le FLAC et le repli par segments.
- Ajouter Tidal avec des identifiants client fournis par l’utilisateur, sans les copier depuis `tiddl`.
- Ajouter albums, playlists, pochettes et métadonnées.
- Ajouter des tests instrumentés MediaStore/Keystore sur émulateur.
