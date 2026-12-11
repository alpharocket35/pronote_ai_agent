"""Pronote web avec connexion personnelle + session automatique.

Chaque visiteur se connecte avec SON propre compte ÉduConnect : il n'y a
aucune donnée publiée, rien n'est partagé entre les visiteurs.

Session automatique (nouveau) :
  - Si les variables d'environnement PRONOTE_USERNAME / PRONOTE_PASSWORD
    (et PRONOTE_URL) sont définies, l'appli se connecte toute seule au
    démarrage, sans passer par la page de connexion.
  - Un thread en arrière-plan vérifie Pronote toutes les 10 minutes :
    il compare avec baseline.json et envoie une notification ntfy sur
    ton téléphone (NTFY_TOPIC) dès qu'il y a un nouveau devoir, une
    nouvelle note, une absence, un cours annulé, etc.
  - Pronote coupe sa session tout seul au bout de quelques heures :
    quand ça arrive, l'appli se reconnecte automatiquement avec les
    identifiants des variables d'environnement. De ton point de vue,
    la session ne s'arrête donc jamais.
  - Le bouton "Se déconnecter" coupe vraiment la session (auto comprise)
    jusqu'à ta prochaine connexion manuelle.

Sans variables d'environnement, l'appli marche comme avant : connexion
manuelle par le formulaire, identifiants en mémoire seulement.

Lancement sur ton PC :
  1. pip install -r requirements-web.txt
  2. (optionnel, pour la session auto + les notifs)
     setx PRONOTE_URL "https://0351054f.index-education.net/pronote/"
     setx PRONOTE_USERNAME "ton-identifiant"
     setx PRONOTE_PASSWORD "ton-mot-de-passe"
     setx NTFY_TOPIC "ton-sujet-ntfy"
     puis ferme et rouvre PowerShell.
  3. python app.py  (laisse la fenêtre noire ouverte : c'est elle qui
     vérifie Pronote et envoie les notifs)
  4. Ouvre http://127.0.0.1:5000 dans ton navigateur.

⚠️ À ne pas exposer tel quel sur internet : ce petit serveur est fait
pour tourner chez toi (ton PC, ton Raspberry Pi) ou sur un hébergeur
avec HTTPS. Sans HTTPS, le mot de passe transiterait en clair.
"""

import os
import secrets
import threading
import time
from datetime import datetime

import pronotepy
from flask import Flask, redirect, render_template, request, session, url_for

from pronote_agent import (
    PRONOTE_URL as ENV_URL,
    USERNAME as ENV_USER,
    PASSWORD as ENV_PASS,
    charger_baseline,
    detecter_nouveautes,
    ent_toutatice,
    etat_actuel,
    notifier,
    repondre,
    sauver_baseline,
)

app = Flask(__name__)
# Clé secrète pour signer les cookies de session. Change-la en production
# avec une variable d'environnement FLASK_SECRET.
app.secret_key = os.environ.get("FLASK_SECRET", secrets.token_hex(16))

# Sessions ouvertes : jeton -> client Pronote connecté.
# En mémoire seulement, jamais écrit sur le disque.
SESSIONS: dict[str, pronotepy.Client] = {}

URL_PAR_DEFAUT = "https://0351054f.index-education.net/pronote/"

# Numéro de version affiché en bas de la page de connexion : il permet de
# vérifier d'un coup d'œil quelle version de l'appli répond vraiment.
VERSION = "v5 - 2026-12-11 (session auto + notifs)"

INTERVALLE_VERIF_MIN = 10

# Session automatique : client connecté avec les identifiants des variables
# d'environnement, vérifié toutes les 10 minutes en arrière-plan, avec
# notifs ntfy sur le téléphone. "actif" passe à False quand on se
# déconnecte manuellement : la session reste coupée jusqu'à la prochaine
# connexion manuelle.
AUTO = {"client": None, "actif": True, "derniere_verif": None, "etat": "Démarrage…"}
_VERROU = threading.Lock()


def connecter_auto():
    """Connexion avec les identifiants des variables d'environnement.

    Renvoie le client connecté, ou None si les variables ne sont pas
    définies ou si la connexion échoue.
    """
    if not ENV_URL or not ENV_USER or not ENV_PASS:
        return None
    try:
        client = pronotepy.Client(ENV_URL, ENV_USER, ENV_PASS, ent=ent_toutatice)
        if client.logged_in:
            print(f"[AUTO] connecté : {client.info.name}")
            return client
    except Exception as e:
        print(f"[AUTO] connexion impossible : {type(e).__name__}: {e}")
    return None


def _remplacer_client(ancien, nouveau):
    """Remplace un client expiré partout (sessions navigateur + auto)."""
    with _VERROU:
        for jeton, c in list(SESSIONS.items()):
            if c is ancien:
                SESSIONS[jeton] = nouveau
        if AUTO["client"] is ancien:
            AUTO["client"] = nouveau


def etat_avec_reconnexion(client):
    """Lit l'état Pronote ; si la session a expiré, se reconnecte et réessaie.

    La reconnexion utilise les identifiants des variables d'environnement.
    Lève une exception si la reconnexion est impossible (ex. pas de
    variables définies) : l'utilisateur doit alors se reconnecter à la main.
    """
    try:
        return etat_actuel(client)
    except Exception:
        print("[AUTO] session expirée, reconnexion…")
        if not AUTO["actif"]:
            raise
        nouveau = connecter_auto()
        if nouveau is None:
            raise
        _remplacer_client(client, nouveau)
        return etat_actuel(nouveau)


def _client_pour_verif():
    """Le client à vérifier : la session auto, sinon une session navigateur."""
    with _VERROU:
        if AUTO["client"] is not None:
            return AUTO["client"]
        for c in list(SESSIONS.values()):
            return c
    return None


def verifier_une_fois():
    """Une vérification : lit Pronote, compare à la baseline, notifie.

    C'est le cœur de la surveillance en arrière-plan : même logique que
    pronote_agent.py (baseline + ntfy), mais en réutilisant la session
    déjà ouverte au lieu de se reconnecter à chaque fois.
    """
    client = _client_pour_verif()
    if client is None:
        if not AUTO["actif"]:
            return
        client = connecter_auto()
        if client is None:
            return
        with _VERROU:
            AUTO["client"] = client
    try:
        etat = etat_avec_reconnexion(client)
    except Exception as e:
        print(f"[AUTO] lecture impossible : {e}")
        with _VERROU:
            AUTO["etat"] = "Session expirée — reconnecte-toi."
            if AUTO["client"] is client:
                AUTO["client"] = None
        return
    ancien = charger_baseline()
    if not ancien:
        sauver_baseline(etat)
        print("[AUTO] première vérification : baseline créée.")
    else:
        alertes = detecter_nouveautes(ancien, etat)
        for alerte in alertes:
            notifier("Pronote", alerte)
        if not alertes:
            print("[AUTO] rien de nouveau.")
        sauver_baseline(etat)
    with _VERROU:
        AUTO["derniere_verif"] = datetime.now().isoformat(timespec="minutes")
        AUTO["etat"] = "Connecté — vérification toutes les 10 min."


def _boucle_surveillance():
    """Vérifie Pronote toutes les 10 minutes, en arrière-plan."""
    while True:
        try:
            verifier_une_fois()
        except Exception as e:
            print(f"[AUTO] erreur inattendue : {e}")
        time.sleep(INTERVALLE_VERIF_MIN * 60)


_SURVEILLANCE_DEMARREE = False


def demarrer_surveillance():
    """Lance le thread de surveillance (une seule fois)."""
    global _SURVEILLANCE_DEMARREE
    if _SURVEILLANCE_DEMARREE:
        return
    _SURVEILLANCE_DEMARREE = True
    threading.Thread(target=_boucle_surveillance, daemon=True).start()


def client_connecte():
    """Renvoie le client Pronote de la session, ou None si non connecté."""
    jeton = session.get("jeton")
    if not jeton:
        return None
    return SESSIONS.get(jeton)


@app.route("/", methods=["GET"])
def accueil():
    client = client_connecte()
    if client:
        return redirect(url_for("tableau_de_bord"))
    # Session automatique déjà connectée ? On entre directement.
    with _VERROU:
        auto_client = AUTO["client"]
    if auto_client is not None:
        jeton = secrets.token_hex(16)
        SESSIONS[jeton] = auto_client
        session["jeton"] = jeton
        return redirect(url_for("tableau_de_bord"))
    return render_template(
        "login.html",
        url_par_defaut=URL_PAR_DEFAUT,
        version=VERSION,
        auto_possible=bool(ENV_USER and ENV_PASS),
    )


@app.route("/login", methods=["POST"])
def connexion():
    url = (request.form.get("pronote_url") or "").strip() or URL_PAR_DEFAUT
    identifiant = (request.form.get("username") or "").strip()
    mot_de_passe = request.form.get("password") or ""

    if not identifiant or not mot_de_passe:
        return render_template(
            "login.html",
            url_par_defaut=URL_PAR_DEFAUT,
            version=VERSION,
            auto_possible=bool(ENV_USER and ENV_PASS),
            erreur="Renseigne ton identifiant et ton mot de passe.",
        )

    try:
        client = pronotepy.Client(url, identifiant, mot_de_passe, ent=ent_toutatice)
    except Exception as e:
        # On affiche l'erreur exacte pour pouvoir diagnostiquer
        # (elle ne contient jamais le mot de passe) : le détail complet
        # (traceback) s'affiche dans le terminal ET sur la page, pour voir
        # la ligne exacte sans avoir à chercher dans le bon terminal.
        import traceback
        detail = traceback.format_exc()
        print(f"[ERREUR CONNEXION] {type(e).__name__}: {e}")
        print(detail)
        return render_template(
            "login.html",
            url_par_defaut=URL_PAR_DEFAUT,
            version=VERSION,
            auto_possible=bool(ENV_USER and ENV_PASS),
            erreur=f"Connexion impossible ({type(e).__name__} : {str(e)[:200]}). "
            "Vérifie tes identifiants, l'adresse Pronote et ta connexion internet.",
            detail=detail[-2000:],
        )

    if not client.logged_in:
        return render_template(
            "login.html",
            url_par_defaut=URL_PAR_DEFAUT,
            version=VERSION,
            auto_possible=bool(ENV_USER and ENV_PASS),
            erreur="Identifiants refusés par Pronote ou par l'ENT.",
        )

    jeton = secrets.token_hex(16)
    SESSIONS[jeton] = client
    session["jeton"] = jeton
    # Une connexion manuelle (re)active aussi la session automatique :
    # la surveillance en arrière-plan utilise ce client, et se reconnectera
    # toute seule avec les variables d'environnement si Pronote coupe.
    with _VERROU:
        AUTO["client"] = client
        AUTO["actif"] = True
        AUTO["etat"] = "Connecté — vérification toutes les 10 min."
    return redirect(url_for("tableau_de_bord"))


@app.route("/dashboard", methods=["GET"])
def tableau_de_bord():
    client = client_connecte()
    if not client:
        return redirect(url_for("accueil"))

    try:
        etat = etat_avec_reconnexion(client)
    except Exception:
        # Session Pronote expirée côté serveur et reconnexion auto impossible.
        SESSIONS.pop(session.get("jeton", ""), None)
        session.pop("jeton", None)
        return render_template(
            "login.html",
            url_par_defaut=URL_PAR_DEFAUT,
            version=VERSION,
            auto_possible=bool(ENV_USER and ENV_PASS),
            erreur="Ta session Pronote a expiré, reconnecte-toi.",
        )

    with _VERROU:
        auto_actif = AUTO["actif"]
        derniere_verif = AUTO["derniere_verif"]
        etat_auto = AUTO["etat"]
    return render_template(
        "dashboard.html",
        etat=etat,
        auto_actif=auto_actif,
        derniere_verif=derniere_verif,
        etat_auto=etat_auto,
    )


@app.route("/chat", methods=["GET", "POST"])
def discussion():
    """Chat façon ChatGPT, avec les données en direct du compte connecté.

    Les réponses viennent de pronote_agent.repondre() : mêmes questions
    que le chat GitHub Pages, mais avec les vraies données live, en
    privé (rien n'est publié, tout reste sur ton PC).
    """
    client = client_connecte()
    if not client:
        return redirect(url_for("accueil"))

    if request.args.get("nouveau"):
        session.pop("discussion", None)
        return redirect(url_for("discussion"))

    historique = session.get("discussion", [])
    if request.method == "POST":
        question = (request.form.get("question") or "").strip()
        if question:
            try:
                etat = etat_avec_reconnexion(client)
            except Exception:
                SESSIONS.pop(session.get("jeton", ""), None)
                session.pop("jeton", None)
                return render_template(
                    "login.html",
                    url_par_defaut=URL_PAR_DEFAUT,
                    version=VERSION,
                    auto_possible=bool(ENV_USER and ENV_PASS),
                    erreur="Ta session Pronote a expiré, reconnecte-toi.",
                )
            historique = historique + [
                {"role": "moi", "texte": question},
                {"role": "assistant", "texte": repondre(question, etat)},
            ]
            session["discussion"] = historique[-20:]

    return render_template(
        "chat.html",
        version=VERSION,
        historique=historique,
        eleve=client.info.name,
        classe=client.info.class_name,
    )


@app.route("/logout", methods=["GET"])
def deconnexion():
    SESSIONS.pop(session.get("jeton", ""), None)
    session.pop("jeton", None)
    # Déconnexion manuelle : la session automatique s'arrête aussi,
    # jusqu'à la prochaine connexion manuelle (sinon le bouton ne
    # servirait à rien : l'appli se reconnecterait toute seule).
    with _VERROU:
        AUTO["client"] = None
        AUTO["actif"] = False
        AUTO["etat"] = "Déconnecté manuellement."
    return redirect(url_for("accueil"))


if __name__ == "__main__":
    demarrer_surveillance()
    # Accessible seulement depuis ton PC (127.0.0.1).
    # Pour le rendre accessible sur ton réseau local, remplace par
    # host="0.0.0.0" — mais seulement chez toi, jamais sans HTTPS.
    app.run(host="127.0.0.1", port=5000, debug=False)
