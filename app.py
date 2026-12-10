"""Pronote web avec connexion personnelle.

Chaque visiteur se connecte avec SON propre compte ÉduConnect : il n'y a
aucune donnée publiée, rien n'est partagé entre les visiteurs.

Comment ça marche :
  - La page d'accueil demande l'adresse Pronote du lycée, l'identifiant
    et le mot de passe ÉduConnect.
  - Le serveur se connecte à Pronote avec ces identifiants, lit les
    devoirs, les notes et l'emploi du temps, et les affiche.
  - Les identifiants ne sont JAMAIS écrits sur le disque : ils vivent
    seulement en mémoire, dans la session du visiteur. À la déconnexion
    (ou au redémarrage du serveur), tout est effacé.

Lancement sur ton PC :
  1. pip install -r requirements-web.txt
  2. python app.py
  3. Ouvre http://127.0.0.1:5000 dans ton navigateur et connecte-toi.

⚠️ À ne pas exposer tel quel sur internet : ce petit serveur est fait
pour tourner chez toi (ton PC, ton Raspberry Pi) ou sur un hébergeur
avec HTTPS. Sans HTTPS, le mot de passe transiterait en clair.
"""

import os
import secrets

import pronotepy
from flask import Flask, redirect, render_template, request, session, url_for

from pronote_agent import etat_actuel, ent_toutatice, repondre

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
VERSION = "v4 - 2026-12-10 21h00 (detail erreur sur la page)"


def client_connecte():
    """Renvoie le client Pronote de la session, ou None si non connecté."""
    jeton = session.get("jeton")
    if not jeton:
        return None
    return SESSIONS.get(jeton)


@app.route("/", methods=["GET"])
def accueil():
    if client_connecte():
        return redirect(url_for("tableau_de_bord"))
    return render_template("login.html", url_par_defaut=URL_PAR_DEFAUT, version=VERSION)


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
            erreur=f"Connexion impossible ({type(e).__name__} : {str(e)[:200]}). "
            "Vérifie tes identifiants, l'adresse Pronote et ta connexion internet.",
            detail=detail[-2000:],
        )

    if not client.logged_in:
        return render_template(
            "login.html",
            url_par_defaut=URL_PAR_DEFAUT,
            version=VERSION,
            erreur="Identifiants refusés par Pronote ou par l'ENT.",
        )

    jeton = secrets.token_hex(16)
    SESSIONS[jeton] = client
    session["jeton"] = jeton
    return redirect(url_for("tableau_de_bord"))


@app.route("/dashboard", methods=["GET"])
def tableau_de_bord():
    client = client_connecte()
    if not client:
        return redirect(url_for("accueil"))

    try:
        etat = etat_actuel(client)
    except Exception:
        # Session Pronote expirée côté serveur : on déconnecte proprement.
        SESSIONS.pop(session.get("jeton", ""), None)
        session.pop("jeton", None)
        return render_template(
            "login.html",
            url_par_defaut=URL_PAR_DEFAUT,
            version=VERSION,
            erreur="Ta session Pronote a expiré, reconnecte-toi.",
        )

    return render_template("dashboard.html", etat=etat)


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
                etat = etat_actuel(client)
            except Exception:
                SESSIONS.pop(session.get("jeton", ""), None)
                session.pop("jeton", None)
                return render_template(
                    "login.html",
                    url_par_defaut=URL_PAR_DEFAUT,
                    version=VERSION,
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
    return redirect(url_for("accueil"))


if __name__ == "__main__":
    # Accessible seulement depuis ton PC (127.0.0.1).
    # Pour le rendre accessible sur ton réseau local, remplace par
    # host="0.0.0.0" — mais seulement chez toi, jamais sans HTTPS.
    app.run(host="127.0.0.1", port=5000, debug=False)
