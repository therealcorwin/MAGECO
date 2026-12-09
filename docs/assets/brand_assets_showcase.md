# 🌟 Identité Visuelle MAGECO — Assets Graphiques

Ce document présente les éléments d'identité graphique créés pour l'écosystème **MAGECO** (*Concept 4 : Patrimoine & Maison*).

Tous les fichiers sources vectoriels (SVG), matriciels (PNG, JPG) sont situés dans ce dossier [`docs/assets/`](./), et les icônes runtime de l'application dans [`mageco/resources/`](../../mageco/resources/).

---

## 🪟 1. Icône pour Application Windows

L'icône a été conçue selon les spécifications modernes **Windows 11 Fluent Design** :
- **Forme :** Squircle sombre biseauté avec reflet verre acrylique (*Acrylic Material*).
- **Emblème :** Toiture protectrice en dégradé cyan-violet (`#38BDF8` $\rightarrow$ `#7C3AED`) abritant les 4 barres de croissance financière (bleu roi et vert émeraude `#10B981`) avec cheminée moderne et point lumineux culminant.
- **Format Windows natif :** Fichier `app_icon.ico` intégrant **13 résolutions** (16×16, 20×20, 24×24, 30×30, 32×32, 36×36, 40×40, 48×48, 64×64, 72×72, 96×96, 128×128, 256×256) pour une netteté parfaite dans la barre des tâches, le bureau, l'explorateur de fichiers et le menu Démarrer.

<p align="center">
  <img src="../../mageco/resources/app_icon.png" width="220" alt="Icône Vectorielle Windows 11" />
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="./app_icon_3d_render.jpg" width="220" alt="Rendu 3D Glassmorphism Fluent" />
</p>

### 📁 Fichiers associés :
* [app_icon.ico](../../mageco/resources/app_icon.ico) : Fichier d'icône Windows multi-résolutions (16 à 256 px).
* [app_icon.png](../../mageco/resources/app_icon.png) : PNG 512×512 transparent.
* [app_icon_1024.png](./app_icon_1024.png) : PNG 1024×1024 ultra haute définition (Microsoft Store / installeurs).
* [app_icon_win11.svg](./app_icon_win11.svg) : Source vectorielle SVG modifiable.
* [app_icon_3d_render.jpg](./app_icon_3d_render.jpg) : Rendu artistique 3D Glassmorphism.

---

## 🌐 2. Bannière pour un Site Web & Landing Page

Conçue au format ultra-large panoramique (1920×640 px), idéale pour un **Hero Header** de site web, une documentation ou une page produit :
- **Gauche :** Branding MAGECO avec emblème rayonnant, proposition de valeur (*"Prenez le contrôle souverain de votre argent..."*), badges de sécurité (*100% Local, Open Banking DSP2, Assistant IA MCP*) et boutons d'action (*Télécharger Windows* / *GitHub*).
- **Droite :** Mockup d'interface glassmorphism avec indicateur de patrimoine net (+8,4%), mini-flux de trésorerie Sankey et catégorisation en direct.

<p align="center">
  <img src="./website_banner.png" width="100%" alt="Bannière Web Widescreen Vectorielle (1920x640)" />
</p>
<p align="center">
  <img src="./website_banner_3d_render.jpg" width="100%" alt="Bannière Web 3D Cinématique" />
</p>

### 📁 Fichiers associés :
* [website_banner.svg](./website_banner.svg) : Source vectorielle SVG évolutive (1920×640).
* [website_banner.png](./website_banner.png) : Export PNG 1920×640 haute fidélité.
* [website_banner_3d_render.jpg](./website_banner_3d_render.jpg) : Rendu cinématique 3D haute résolution.

---

## 🐙 3. Assets pour GitHub

Deux visuels calibrés selon les exigences exactes de la plateforme GitHub :

### A. Avatar GitHub (Profil / Organisation) — 800×800 px
- Délimité avec une **zone de sécurité circulaire (Safe-Zone)** : les angles et éléments ne sont jamais tronqués lorsque GitHub applique son masque circulaire sur les profils, commentaires de Pull Requests et issues.
- Symbole Concept 4 agrandi avec typographie épurée *"MAGECO PATRIMOINE & FINANCES"*.

<p align="center">
  <img src="./github_avatar.png" width="220" alt="Avatar GitHub Profil & Organisation (800x800)" />
</p>

### B. Aperçu Social de Dépôt (Social Preview) — 1280×640 px
- Ratio standard **2:1 (1280×640 px)** requis par GitHub dans `Settings` $\rightarrow$ `General` $\rightarrow$ sous la section **Social preview**.
- Affiché automatiquement lors du partage du lien du dépôt sur Discord, Twitter/X, LinkedIn, Slack et WhatsApp.
- Met en avant la stack technique : **Python 3.12**, **PySide6**, **SQLite**, **Open Banking**, **MCP IA** et **Windows 11**.

<p align="center">
  <img src="./github_social_preview.png" width="100%" alt="GitHub Repository Social Preview (1280x640)" />
</p>

### 📁 Fichiers associés :
* [github_avatar.svg](./github_avatar.svg) & [github_avatar.png](./github_avatar.png) (800×800 px)
* [github_social_preview.svg](./github_social_preview.svg) & [github_social_preview.png](./github_social_preview.png) (1280×640 px)

---

## 🛠️ 4. Guide d'Application Rapide

### Configuration sur GitHub :
1. **Avatar d'organisation ou de profil :** Rendez-vous dans les paramètres GitHub (`Settings` $\rightarrow$ `Profile`), cliquez sur votre photo et uploadez `github_avatar.png`.
2. **Social Preview du dépôt :** Sur la page de votre repository, allez dans `Settings` $\rightarrow$ `General` $\rightarrow$ sous la section **Social preview**, cliquez sur **Edit** puis sélectionnez `github_social_preview.png`.

### Intégration sur un site Web :
```html
<!-- En-tête OpenGraph / Réseaux sociaux -->
<meta property="og:title" content="MAGECO — Gestion de Patrimoine & Finances" />
<meta property="og:description" content="Application locale souveraine pour le suivi de vos comptes et budgets." />
<meta property="og:image" content="https://votredomaine.com/resources/github_social_preview.png" />
<meta property="og:image:width" content="1280" />
<meta property="og:image:height" content="640" />

<!-- Bannière Hero en HTML / CSS -->
<section class="hero-banner">
  <img src="resources/website_banner.png" alt="MAGECO Hero Banner" width="100%" />
</section>
```

### Script de régénération automatique :
Si vous modifiez les couleurs ou les dimensions des SVG, régénérez tous les formats PNG et ICO en une commande :
```bash
poetry run python scripts/build_icons.py
```
