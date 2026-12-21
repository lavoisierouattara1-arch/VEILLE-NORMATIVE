# Veille réglementaire et normative – notifications Android

Ce projet vérifie **chaque jour** 147 textes et normes (lois, décrets, normes ISO/IEC, conventions) et 6 sources officielles
(JOBF, LégiBurkina, ABNORM, ARSE, Ministère de l'Énergie, ARCOP). Quand quelque chose de nouveau apparaît, il envoie une
**notification sur ton téléphone Android**. Un clic sur la notification ouvre directement l'information publiée.
Un tableau de bord (application installable sur Android) centralise toutes les nouveautés et la version suivie de chaque texte.

Coût : 0 FCFA (GitHub gratuit + ntfy gratuit).

## Installation (environ 15 minutes)

### 1. Application de notification sur Android
1. Installe l'application **ntfy** (Google Play ou F-Droid).
2. Ouvre-la, appuie sur **+** et abonne-toi à un sujet **secret et difficile à deviner**, par exemple `veille-sonabel-k7x92q`.
   Toute personne qui connaît ce nom peut lire tes notifications : choisis-le long et ne le partage pas.

### 2. Dépôt GitHub
1. Crée un compte sur github.com si nécessaire, puis un **nouveau dépôt** (nom au choix, par exemple `veille`).
   Choisis **Private** (privé) si tu veux garder ton référentiel confidentiel.
   Pour un dépôt privé, GitHub Pages demande une offre payante : si tu restes sur l'offre gratuite, choisis **Public** (le dépôt ne contiendra que des textes publics).
2. Dépose tout le contenu de ce dossier dans le dépôt (bouton **Add file → Upload files**, y compris les dossiers `docs`, `state` et `.github`).
   Si le dossier `.github` n'est pas envoyé par le navigateur, crée le fichier `.github/workflows/veille.yml` avec **Add file → Create new file** et colles-y son contenu.

### 3. Secret de notification
Dans le dépôt : **Settings → Secrets and variables → Actions → New repository secret**
- Nom : `NTFY_TOPIC`
- Valeur : le nom du sujet choisi à l'étape 1 (ex. `veille-sonabel-k7x92q`)

### 4. Tableau de bord (GitHub Pages)
**Settings → Pages → Build and deployment** : Source = *Deploy from a branch*, Branch = `main`, dossier = `/docs`, puis **Save**.
Après une minute, l'adresse apparaît : `https://TON-COMPTE.github.io/NOM-DU-DEPOT/`.

### 5. Premier lancement
Onglet **Actions** → « Veille réglementaire » → **Run workflow**.
Tu reçois la notification « Veille initialisée ». Ce premier passage sert de **référence de départ** : il n'envoie pas les
anciennes actualités. Ensuite, le contrôle se fait automatiquement tous les jours à 06h00.

### 6. Installer l'application sur Android
Ouvre l'adresse du tableau de bord dans Chrome → menu ⋮ → **Installer l'application** (ou « Ajouter à l'écran d'accueil »).
Un badge indique le nombre de nouveautés non lues.

## Ce que tu reçois

| Notification | Signification |
|---|---|
| **Nouvelle édition possible** | Un titre cite une édition d'une norme plus récente que la version suivie (ex. « ISO 9001:2026 » alors que la version suivie est 2015). |
| **Source officielle** | Un nouveau lien est apparu sur le site d'une source surveillée (JOBF, ABNORM, ARSE…). |
| **Mise à jour** | Une actualité cite explicitement le texte ou la norme surveillé. |
| Récapitulatif | Les autres actualités, plus vagues, regroupées dans le tableau de bord. |

## Ce qu'il faut savoir (limites)
- La détection repose sur **Google Actualités** et sur la lecture des **pages d'accueil des sites officiels**. Elle ne garantit
  pas de repérer tous les textes. Les journaux officiels publiés uniquement en PDF ou derrière un abonnement (JOBF) peuvent
  échapper à la détection. Vérifie toujours à la source officielle avant d'agir.
- Si un site officiel change de structure ou bloque les robots, la source apparaîtra comme « injoignable » dans le tableau de bord.
- La colonne **Version en vigueur suivie** est pré-remplie seulement pour quelques normes. Elle est à vérifier et à compléter
  dans `docs/data/catalog.json` (champ `version`, et `url` pour le lien du texte officiel). Sans version renseignée, la
  détection de « nouvelle édition » ne peut pas fonctionner pour cette norme.
- Les requêtes de chaque texte (`q`) et les mots à repérer (`match`) se modifient aussi dans `catalog.json`.
- Les exécutions planifiées de GitHub peuvent avoir quelques minutes de retard.

## Ajouter une source ou un texte
- Source : ajoute une ligne `{ "id": "…", "name": "…", "url": "https://…" }` dans `docs/data/sources.json`.
- Texte : ajoute un objet dans `docs/data/catalog.json` en copiant un existant.
