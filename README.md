# Agent de surveillance Pronote

Un petit script Python qui surveille ton Pronote comme je le fais ici :
il se connecte, lit tes devoirs, tes notes, ton emploi du temps, tes absences
et tes retards, et te prévient quand il y a du nouveau.

Il y a aussi une **interface web** dans `docs/`, façon ChatGPT :
tu poses tes questions (« Quels devoirs pour demain ? », « Mes dernières
notes ? »...) et elle répond à partir des données Pronote lues par l'agent.
Un tableau de bord classique est aussi disponible (`dashboard.html`).

## Interface web (GitHub Pages)

1. Sur GitHub, va dans **Settings → Pages**.
2. Dans **Build and deployment → Source**, choisis **Deploy from a branch**.
3. Choisis la branche **main** et le dossier **/docs**, puis **Save**.
   (Si le site affiche le README au lieu du chat, c'est que le dossier
   est encore réglé sur **/ (root)** : repasse-le sur **/docs**.)
4. Après quelques minutes, le site est en ligne à
   `https://alpharocket35.github.io/pronote_ai_agent/`.

⚠️ GitHub Pages n'héberge que des fichiers statiques : le chat répond
uniquement à partir de `docs/status.json`, il ne discute pas librement
comme ChatGPT. Pour une vraie IA, il faudrait un serveur avec une clé
d'API (par exemple sur un Raspberry Pi ou un petit VPS).

Le tableau de bord lit `docs/status.json`. Par défaut, le fichier contient
des données de démonstration. Pour publier tes vraies données, lance le
script avec `PUBLISH_STATUS=1` :

```bash
export PUBLISH_STATUS=1
venv/bin/python pronote_agent.py
```

⚠️ **Attention : le dépôt est public.** Avec `PUBLISH_STATUS=1`, tes
devoirs, tes notes et ton emploi du temps sont visibles par tout le monde
sur GitHub Pages. Ne l'active que si ça te va, ou passe le dépôt en privé
(Settings → Danger Zone → Change visibility).

## Installation

```bash
python3 -m venv venv
venv/bin/pip install pronotepy requests
```

## Configuration

Le script ne contient **aucun mot de passe en dur**. Tout passe par des
variables d'environnement :

```bash
export PRONOTE_URL="https://0351054f.index-education.net/pronote/"
export PRONOTE_USERNAME="ton identifiant ÉduConnect"
export PRONOTE_PASSWORD="ton mot de passe ÉduConnect"
```

Pour recevoir les alertes sur ton téléphone, crée un topic gratuit sur
[ntfy.sh](https://ntfy.sh) et ajoute :

```bash
export NTFY_TOPIC="ton-topic-secret"
```

Puis installe l'appli ntfy sur ton téléphone et abonne-toi à ce topic.

## Lancement

```bash
venv/bin/python pronote_agent.py
```

Le premier lancement crée juste la baseline (l'état de référence).
Les lancements suivants n'affichent quelque chose que s'il y a du nouveau.

## Appli web avec connexion personnelle (recommandé)

GitHub Pages ne peut pas faire tourner de code serveur : il ne peut donc
pas demander à chaque visiteur de se connecter avec son propre compte.
C'est pour ça que l'appli web est séparée : `app.py` est un petit serveur
que tu lances chez toi. Chacun s'y connecte avec SON compte ÉduConnect,
et rien n'est enregistré ni partagé.

```bash
pip install -r requirements-web.txt
python app.py
```

Puis ouvre http://127.0.0.1:5000 dans ton navigateur : page de connexion,
puis tes devoirs, tes notes et ton emploi du temps, lus en direct depuis
Pronote. Sans variables d'environnement, les identifiants vivent
seulement en mémoire et sont effacés à la déconnexion. Ne l'expose pas
sur internet sans HTTPS.

### Session automatique + notifications sur le téléphone

Si tu définis ces variables d'environnement (une fois pour toutes, dans
PowerShell — ferme et rouvre PowerShell après) :

```powershell
setx PRONOTE_URL "https://0351054f.index-education.net/pronote/"
setx PRONOTE_USERNAME "ton-identifiant"
setx PRONOTE_PASSWORD "ton-mot-de-passe"
setx NTFY_TOPIC "ton-sujet-ntfy"
```

l'appli se connecte toute seule au démarrage (plus besoin de passer par
la page de connexion), vérifie Pronote toutes les 10 minutes en
arrière-plan, et t'envoie une notification sur ton téléphone (ntfy) dès
qu'il y a un nouveau devoir, une nouvelle note, une absence, un cours
annulé, etc. Pronote coupe sa session tout seul au bout de quelques
heures : quand ça arrive, l'appli se reconnecte automatiquement avec tes
identifiants, donc de ton point de vue la session ne s'arrête jamais.
Le bouton « Se déconnecter » coupe vraiment la session (auto comprise)
jusqu'à ta prochaine connexion manuelle.

⚠️ Laisse la fenêtre noire (`python app.py`) ouverte et ton PC allumé :
c'est elle qui vérifie Pronote et envoie les notifs. Si tu la fermes,
plus de vérification ni de notification jusqu'au prochain lancement.

L'appli a aussi un **chat** (bouton « 💬 Discuter avec mon Pronote » en
haut du tableau de bord) : pose tes questions en français — « Quels
devoirs pour demain ? », « Mes dernières notes ? », « Y a-t-il un cours
annulé ? », « Emploi du temps de demain ? » — il répond avec tes vraies
données en direct, sans rien publier. C'est le remplaçant privé du chat
GitHub Pages, qui ne peut pas utiliser de données réelles sans les
rendre publiques.

## Automatisation toutes les 15 minutes

### Option 1 : GitHub Actions (recommandé, gratuit, rien à laisser allumé)

Le fichier `.github/workflows/surveillance.yml` fait tourner le script
toutes les 15 minutes sur les serveurs de GitHub, et met à jour le site
web tout seul. Il suffit d'ajouter tes secrets une fois :

1. Dans ton dépôt : **Settings → Secrets and variables → Actions**.
2. **New repository secret**, un par un :
   - `PRONOTE_URL` → `https://0351054f.index-education.net/pronote/`
   - `PRONOTE_USERNAME` → ton identifiant ÉduConnect
   - `PRONOTE_PASSWORD` → ton mot de passe ÉduConnect
   - `NTFY_TOPIC` → ton sujet ntfy (le nom aléatoire)
3. Onglet **Actions** → **Surveillance Pronote** → **Run workflow**
   pour tester une première fois.

### Option 2 : sur ton PC (cron / planificateur)

```cron
*/15 * * * * cd /chemin/vers/pronote-agent && PRONOTE_URL="..." PRONOTE_USERNAME="..." PRONOTE_PASSWORD="..." venv/bin/python pronote_agent.py >> surveillance.log 2>&1
```

Après chaque exécution, envoie `docs/status.json` sur GitHub pour que
le site se mette à jour :

```bash
git add docs/status.json
git commit -m "Mise à jour des données"
git push
```

## Comment ça marche

- **Connexion** : `pronotepy` avec la fonction `ent.ac_rennes`, qui gère
  l'ENT Toutatice (académie de Rennes). Pour un autre ENT, remplace par
  la fonction adaptée (liste complète dans `pronotepy.ent`).
- **Lecture seule** : le script ne modifie rien dans Pronote, ne répond
  à aucun QCM, ne valide rien.
- **Comparaison** : l'état actuel est comparé à `baseline.json`. Un cours
  déjà signalé comme annulé n'est pas renvoyé.
- **Alertes** : nouveau devoir, nouvelle note, cours annulé, classe
  absente, nouvelle absence ou nouveau retard.

## Limites

- Le script se reconnecte à chaque exécution (il ne garde pas la session
  ouverte comme le fait le navigateur). Toutes les 15 minutes, c'est
  raisonnable ; plus souvent, ça ne sert à rien.
- La connexion réelle avec ÉduConnect n'a pas encore été testée avec de
  vrais identifiants : c'est la partie à vérifier en premier.
- Ne mets jamais ce dossier sur GitHub ou ailleurs avec tes identifiants.
