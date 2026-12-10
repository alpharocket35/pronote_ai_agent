#!/usr/bin/env python3
"""
Agent de surveillance Pronote — Lycée Charles Tillon, Rennes (ENT Toutatice).

Ce que fait ce script, à chaque exécution :
  1. Se connecte à Pronote via l'ENT Toutatice (académie de Rennes).
  2. Lit les devoirs, les dernières notes, l'emploi du temps (aujourd'hui et
     demain), les absences et les retards — en lecture seule, sans rien modifier.
  3. Compare avec la dernière vérification (baseline.json).
  4. Affiche ce qui est nouveau (et l'envoie sur ntfy.sh si configuré).

Installation :
    python3 -m venv venv
    venv/bin/pip install pronotepy requests

Configuration (variables d'environnement, jamais de mot de passe en dur) :
    PRONOTE_URL       adresse Pronote du lycée
                      (ex. https://0351054f.index-education.net/pronote/)
    PRONOTE_USERNAME  identifiant ÉduConnect / ENT
    PRONOTE_PASSWORD  mot de passe ÉduConnect / ENT
    NTFY_TOPIC        (optionnel) topic ntfy.sh pour recevoir les alertes
                      sur ton téléphone, ex. pronote-antoine-xyz

Lancement manuel :
    PRONOTE_URL=... PRONOTE_USERNAME=... PRONOTE_PASSWORD=... venv/bin/python pronote_agent.py

Automatisation toutes les 15 minutes (crontab) :
    */15 * * * * cd /chemin/vers/pronote-agent && PRONOTE_URL=... PRONOTE_USERNAME=... PRONOTE_PASSWORD=... venv/bin/python pronote_agent.py >> surveillance.log 2>&1

Attention : ne partage jamais tes identifiants et ne mets pas ce script
sur un dépôt public. Une vérification toutes les 15 minutes suffit :
plus fréquent, c'est inutile et ça peut attirer l'attention de Pronote.
"""

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import pronotepy
from pronotepy import ent as pronote_ent
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, parse_qs


def _connexion_educonnect(session, url, username, password):
    """Connexion ÉduConnect en gérant sa page intermédiaire.

    La page d'arrivée d'ÉduConnect n'est pas le formulaire
    d'identification : c'est une page "Chargement des Informations de
    Session" (formulaire avec csrf_token et champs shib_idp_ls_*).
    Sans JavaScript, il faut soumettre ce formulaire pour continuer
    vers le vrai formulaire (j_username / j_password). La fonction
    _educonnect() de pronotepy ne gère pas cette étape : elle postait
    les identifiants directement sur la page intermédiaire, d'où
    "Fail to connect with EduConnect".
    """
    from pronotepy.exceptions import ENTLoginError

    HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    page = session.get(url, headers=HEADERS, timeout=30)
    for _ in range(5):
        soup = BeautifulSoup(page.text, "html.parser")
        form = soup.find("form")
        if form is None:
            break
        champs = {
            i.get("name"): i.get("value", "")
            for i in form.find_all("input")
            if i.get("name")
        }
        action = urljoin(page.url, form.get("action") or page.url)
        if "j_username" in champs:
            champs["j_username"] = username
            champs["j_password"] = password
            champs["_eventId_proceed"] = ""
            reponse = session.post(action, data=champs, headers=HEADERS, timeout=30)
            # La réponse doit contenir le formulaire SAMLResponse à
            # renvoyer (sinon, identifiants probablement faux).
            soup2 = BeautifulSoup(reponse.text, "html.parser")
            saml = soup2.find("input", {"name": "SAMLResponse"})
            if not saml:
                raise ENTLoginError(
                    "Fail to connect with EduConnect : probably wrong login information"
                )
            payload = {"SAMLResponse": saml.get("value")}
            relais = soup2.find("input", {"name": "RelayState"})
            if relais:
                payload["RelayState"] = relais["value"]
            form2 = soup2.find("form")
            url_retour = urljoin(reponse.url, form2["action"]) if form2 is not None else reponse.url
            return session.post(url_retour, headers=HEADERS, data=payload, timeout=30)
        # Page intermédiaire : on soumet le formulaire tel quel.
        page = session.post(action, data=champs, headers=HEADERS, timeout=30)
    raise ENTLoginError("EduConnect : formulaire d'identification introuvable")


def ent_toutatice(username, password, pronote_url=None):
    """Connexion ENT Toutatice (académie de Rennes) — version corrigée.

    La fonction ac_rennes() de pronotepy 2.15.7 est cassée pour le
    Toutatice actuel : la page https://www.toutatice.fr/portail/auth/MonEspace
    redirige désormais vers un "Service Découverte" (ent.toutatice.fr)
    où l'on choisit son profil, et le champ _saml_idp qu'elle cherche
    n'existe plus sur cette page (d'où TypeError: 'NoneType' object is
    not subscriptable).

    Cette version refait le parcours à jour, vérifié le 2026-12-10 :
      1. GET MonEspace -> redirection vers la page de découverte.
      2. Choix du profil "Élève avec ÉduConnect" (bouton _saml_idp
         = 'eleve-educonnect') dans le formulaire de découverte.
      3. ÉduConnect : la page d'arrivée est une page intermédiaire
         "Chargement des Informations de Session" (sans JavaScript, il
         faut soumettre son formulaire pour continuer). On soumet ses
         formulaires jusqu'à atteindre le vrai formulaire
         d'identification (j_username / j_password), puis on s'y
         connecte. La fonction _educonnect() de pronotepy ne gère pas
         cette page intermédiaire : elle postait les identifiants
         directement dessus, d'où "Fail to connect with EduConnect".
      4. Finalisation côté Toutatice (comme l'ancien ac_rennes).
    """
    HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    mon_espace = "https://www.toutatice.fr/portail/auth/MonEspace"
    toutatice_auth = "https://ent.toutatice.fr/idp/Authn/RemoteUser"

    with requests.Session() as session:
        # 1. Page de découverte (choix du profil de connexion).
        response = session.get(mon_espace, headers=HEADERS, timeout=30)
        soup = BeautifulSoup(response.text, "html.parser")
        form = None
        for f in soup.find_all("form"):
            noms = {b.get("name") for b in f.find_all("button")}
            if "_saml_idp" in noms:
                form = f
                break
        if form is None:
            raise Exception(
                "Toutatice : formulaire de choix du profil introuvable "
                f"(page reçue : {response.url}, titre : "
                f"{soup.title.string.strip() if soup.title and soup.title.string else '?'})"
            )
        payload = {}
        for inp in form.find_all("input"):
            if inp.get("name"):
                payload[inp["name"]] = inp.get("value", "")
        # 2. Profil "Élève avec ÉduConnect".
        payload["_saml_idp"] = "eleve-educonnect"
        action = urljoin(response.url, form.get("action") or "Ctrl")
        response = session.post(action, data=payload, headers=HEADERS, timeout=30)
        educonnect_url = response.url

        # 3. ÉduConnect, avec sa page intermédiaire de chargement de session.
        _connexion_educonnect(session, educonnect_url, username, password)

        # 4. Finalisation côté Toutatice.
        # Il y a deux cookies IDP_JSESSIONID (un pour Toutatice, un pour
        # ÉduConnect) : session.cookies.get() lève CookieConflictError.
        # On prend celui du domaine Toutatice.
        def _cookie(nom, domaine):
            for c in session.cookies:
                if c.name == nom and domaine in c.domain:
                    return c.value
            return None

        params = {
            "conversation": parse_qs(urlparse(educonnect_url).query)["execution"][0],
            "redirectToLoaderRemoteUser": 0,
            "sessionid": _cookie("IDP_JSESSIONID", "toutatice.fr"),
        }
        response = session.get(toutatice_auth, headers=HEADERS, params=params, timeout=30)
        # La réponse est du XML simple : on le lit avec le module
        # standard ElementTree (BeautifulSoup en mode "xml" demande la
        # librairie lxml, qui n'est pas installée par défaut).
        import xml.etree.ElementTree as ET

        try:
            racine = ET.fromstring(response.text)
        except ET.ParseError:
            raise Exception("Toutatice : réponse inattendue lors de la finalisation.")
        erreur = racine.find(".//erreurFonctionnelle")
        if erreur is None:
            erreur = racine.find(".//erreurTechnique")
        if erreur is not None and erreur.text:
            raise Exception("Toutatice : " + erreur.text.strip())
        conversation = racine.find(".//conversation")
        uid = racine.find(".//uidInSession")
        if conversation is None or uid is None:
            raise Exception("Toutatice : finalisation impossible (réponse incomplète).")
        params = {
            "conversation": conversation.text,
            "uidInSession": uid.text,
            "sessionid": _cookie("IDP_JSESSIONID", "toutatice.fr"),
        }
        session.get(toutatice_auth, headers=HEADERS, params=params, timeout=30)

        return session.cookies

BASE_DIR = Path(__file__).resolve().parent
BASELINE_FILE = BASE_DIR / "baseline.json"
# Fichier lu par le tableau de bord web (docs/index.html, GitHub Pages).
STATUS_FILE = BASE_DIR / "docs" / "status.json"

PRONOTE_URL = os.environ.get("PRONOTE_URL", "")
USERNAME = os.environ.get("PRONOTE_USERNAME", "")
PASSWORD = os.environ.get("PRONOTE_PASSWORD", "")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")
# Publier le tableau de bord ? Mettre PUBLISH_STATUS=1 pour que le script
# écrive docs/status.json. ATTENTION : le dépôt est public, donc les
# devoirs, notes et emploi du temps publiés sont visibles par tout le monde.
# Ne l'active que si ça te va, ou passe le dépôt en privé.
PUBLISH_STATUS = os.environ.get("PUBLISH_STATUS", "") == "1"


def charger_baseline() -> dict:
    """Lit la dernière vérification connue (ou {} au premier lancement)."""
    if BASELINE_FILE.exists():
        return json.loads(BASELINE_FILE.read_text(encoding="utf-8"))
    return {}


def sauver_baseline(etat: dict) -> None:
    """Enregistre l'état actuel pour la prochaine comparaison."""
    BASELINE_FILE.write_text(
        json.dumps(etat, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def publier_statut(etat: dict, alertes: list[str]) -> None:
    """Écrit docs/status.json pour le tableau de bord web (GitHub Pages).

    Ne contient que des infos d'affichage : pas d'identifiant, pas de mot
    de passe, pas d'adresse. N'est appelé que si PUBLISH_STATUS=1.
    """
    from datetime import datetime

    statut = {
        "demo": False,
        "derniere_verification": datetime.now().isoformat(timespec="minutes"),
        "eleve": etat["eleve"],
        "classe": etat["classe"],
        "alertes": alertes,
        "devoirs": [d for d in etat["devoirs"] if not d["fait"]],
        "notes": etat["notes"][:5],
        "cours": etat["cours"],
        "absences_total": len(etat["absences"]),
        "absences_non_justifiees": sum(
            1 for a in etat["absences"] if not a["justifiee"]
        ),
        "retards_total": len(etat["retards"]),
    }
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(
        json.dumps(statut, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Tableau de bord mis à jour : {STATUS_FILE}")


def notifier(titre: str, message: str) -> None:
    """Affiche l'alerte et l'envoie sur ntfy.sh si un topic est configuré."""
    print(f"[NOUVEAU] {titre} : {message}")
    if NTFY_TOPIC:
        try:
            requests.post(
                f"https://ntfy.sh/{NTFY_TOPIC}",
                data=message.encode("utf-8"),
                headers={"Title": titre.encode("utf-8")},
                timeout=10,
            )
        except requests.RequestException as exc:
            print(f"Envoi ntfy échoué : {exc}", file=sys.stderr)


def etat_actuel(client: pronotepy.Client) -> dict:
    """Lit les infos utiles dans Pronote et les met dans un dictionnaire."""
    aujourd_hui = date.today()

    # Devoirs : aujourd'hui et les 14 prochains jours.
    devoirs = []
    for devoir in client.homework(aujourd_hui, aujourd_hui + timedelta(days=14)):
        devoirs.append(
            {
                "date": devoir.date.isoformat(),
                "matiere": devoir.subject.name,
                "description": devoir.description.strip()[:200],
                "fait": devoir.done,
            }
        )

    # Dernières notes de la période en cours, triées de la plus récente
    # à la plus ancienne (Pronote ne les renvoie pas toujours dans l'ordre).
    notes = []
    notes_triees = sorted(
        client.current_period.grades,
        key=lambda n: n.date,
        reverse=True,
    )
    for note in notes_triees[:10]:
        notes.append(
            {
                "date": note.date.isoformat(),
                "matiere": note.subject.name,
                "note": f"{note.grade}/{note.out_of}",
            }
        )

    # Emploi du temps : la semaine complète (aujourd'hui + 6 jours),
    # pour que le tableau de bord et le chat affichent tout.
    cours = []
    for decalage in range(7):
        jour = aujourd_hui + timedelta(days=decalage)
        for lecon in client.lessons(jour):
            cours.append(
                {
                    "date": jour.isoformat(),
                    "debut": lecon.start.strftime("%H:%M"),
                    "fin": lecon.end.strftime("%H:%M"),
                    "matiere": lecon.subject.name if lecon.subject else "?",
                    "prof": lecon.teacher_name,
                    "salle": lecon.classroom,
                    "annule": lecon.canceled,
                    "classe_absente": lecon.status == "Classe absente",
                }
            )

    # Absences et retards de la période en cours.
    absences = [
        {
            "date": a.from_date.isoformat(),
            "justifiee": a.justified,
        }
        for a in client.current_period.absences
    ]
    retards = [
        {
            "date": r.date.isoformat(),
            "duree_minutes": r.minutes,
            "justifie": r.justified,
        }
        for r in client.current_period.delays
    ]

    return {
        "eleve": client.info.name,
        "classe": client.info.class_name,
        "devoirs": devoirs,
        "notes": notes,
        "cours": cours,
        "absences": absences,
        "retards": retards,
    }


def _formater_date(iso: str) -> str:
    """'2026-12-14' -> 'lun. 14 déc. 2026'."""
    jours = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
    mois = ["janv.", "févr.", "mars", "avr.", "mai", "juin",
            "juil.", "août", "sept.", "oct.", "nov.", "déc."]
    d = date.fromisoformat(iso)
    return f"{jours[d.weekday()]} {d.day} {mois[d.month - 1]} {d.year}"


def repondre(question: str, etat: dict) -> str:
    """Répond à une question sur Pronote à partir de l'état en direct.

    Même logique que le chat GitHub Pages (docs/chat.js), mais avec les
    données en direct du client connecté : privées, sans rien publier.
    """
    q = question.lower()
    aujourd_hui = date.today()
    demain = aujourd_hui + timedelta(days=1)

    # Devoirs
    if any(m in q for m in ("devoir", "leçon", "lecon", "travail")):
        cible = demain.isoformat() if "demain" in q else None
        liste = [d for d in etat.get("devoirs", []) if not cible or d["date"] == cible]
        if not liste:
            return "Aucun devoir pour demain. 🎉" if cible else "Aucun devoir en attente. 🎉"
        titre = f"Devoirs pour demain ({_formater_date(cible)}) :" if cible else "Devoirs à faire :"
        lignes = [titre]
        lignes += [f"• {d['matiere']} ({_formater_date(d['date'])}) : {d['description']}" for d in liste]
        return "\n".join(lignes)

    # Notes
    if any(m in q for m in ("note", "moyenne", "résultat", "resultat")):
        notes = etat.get("notes", [])
        if not notes:
            return "Aucune note récente trouvée."
        lignes = ["Tes dernières notes :"]
        lignes += [f"• {n['matiere']} : {n['note']} ({_formater_date(n['date'])})" for n in notes]
        return "\n".join(lignes)

    # Cours annulés / prof absent
    if any(m in q for m in ("annul", "absent", "prof")):
        annules = [c for c in etat.get("cours", []) if c["annule"] or c["classe_absente"]]
        if not annules:
            return "Aucun cours annulé, aucun prof absent pour aujourd'hui et demain. ✅"
        lignes = ["Cours concernés :"]
        for c in annules:
            ligne = f"• {c['matiere']} le {_formater_date(c['date'])} de {c['debut']} à {c['fin']}"
            if c["annule"]:
                ligne += " — annulé"
            if c["classe_absente"]:
                ligne += " — classe absente"
            lignes.append(ligne)
        return "\n".join(lignes)

    # Emploi du temps
    if any(m in q for m in ("emploi", "cours", "horaire", "demain", "aujourd")):
        jour = demain if "demain" in q else aujourd_hui
        cours = [c for c in etat.get("cours", []) if c["date"] == jour.isoformat()]
        if not cours:
            return f"Pas de cours trouvé pour {_formater_date(jour.isoformat())}."
        lignes = [f"Emploi du temps — {_formater_date(jour.isoformat())} :"]
        for c in cours:
            ligne = f"• {c['debut']}–{c['fin']} : {c['matiere']}"
            if c["prof"]:
                ligne += f" ({c['prof']})"
            if c["salle"]:
                ligne += f" · salle {c['salle']}"
            if c["annule"]:
                ligne += " [annulé]"
            lignes.append(ligne)
        return "\n".join(lignes)

    # Vie scolaire
    if "absence" in q or "retard" in q:
        absences = etat.get("absences", [])
        non_justifiees = sum(1 for a in absences if not a["justifiee"])
        retards = etat.get("retards", [])
        return f"Absences : {len(absences)} dont {non_justifiees} non justifiées.\nRetards : {len(retards)}."

    # Bonjour / aide
    if any(m in q for m in ("bonjour", "salut", "aide", "quoi", "que peux")):
        return ("Salut ! 👋 Je peux te répondre sur ton Pronote :\n"
                "• « Quels devoirs pour demain ? »\n"
                "• « Mes dernières notes ? »\n"
                "• « Y a-t-il un cours annulé ? »\n"
                "• « Emploi du temps de demain ? »\n"
                "• « Mes absences et retards ? »")

    return "Je ne sais répondre qu'aux questions sur ton Pronote (devoirs, notes, emploi du temps, absences, cours annulés). Essaie une des suggestions en dessous. 🙂"


def detecter_nouveautes(ancien: dict, nouveau: dict) -> list[str]:
    """Compare l'ancien et le nouvel état, retourne des alertes lisibles."""
    alertes = []

    anciens_devoirs = {(d["date"], d["matiere"], d["description"]) for d in ancien.get("devoirs", [])}
    for devoir in nouveau["devoirs"]:
        cle = (devoir["date"], devoir["matiere"], devoir["description"])
        if cle not in anciens_devoirs:
            alertes.append(
                f"Nouveau devoir — {devoir['matiere']} pour le {devoir['date']} : "
                f"{devoir['description']}"
            )

    anciennes_notes = {(n["date"], n["matiere"], n["note"]) for n in ancien.get("notes", [])}
    for note in nouveau["notes"]:
        cle = (note["date"], note["matiere"], note["note"])
        if cle not in anciennes_notes:
            alertes.append(
                f"Nouvelle note — {note['matiere']} le {note['date']} : {note['note']}"
            )

    # Un cours déjà annulé / déjà marqué « classe absente » lors de la
    # vérification précédente ne doit pas être signalé une deuxième fois.
    anciens_annules = {
        (c["date"], c["matiere"], c["debut"])
        for c in ancien.get("cours", [])
        if c["annule"]
    }
    anciennes_absences_classe = {
        (c["date"], c["matiere"], c["debut"])
        for c in ancien.get("cours", [])
        if c["classe_absente"]
    }
    for lecon in nouveau["cours"]:
        cle = (lecon["date"], lecon["matiere"], lecon["debut"])
        if lecon["annule"] and cle not in anciens_annules:
            alertes.append(
                f"Cours annulé — {lecon['matiere']} le {lecon['date']} "
                f"de {lecon['debut']} à {lecon['fin']} ({lecon['prof']})"
            )
        elif lecon["classe_absente"] and cle not in anciennes_absences_classe:
            alertes.append(
                f"Classe absente — {lecon['matiere']} le {lecon['date']} "
                f"de {lecon['debut']} à {lecon['fin']}"
            )

    if len(nouveau["absences"]) > len(ancien.get("absences", [])):
        alertes.append("Nouvelle absence enregistrée.")
    if len(nouveau["retards"]) > len(ancien.get("retards", [])):
        alertes.append("Nouveau retard enregistré.")

    return alertes


def main() -> int:
    if not PRONOTE_URL or not USERNAME or not PASSWORD:
        print(
            "Il manque PRONOTE_URL, PRONOTE_USERNAME ou PRONOTE_PASSWORD.\n"
            "Ne mets jamais ton mot de passe dans le code : passe-le en "
            "variable d'environnement.",
            file=sys.stderr,
        )
        return 1

    # Connexion via l'ENT Toutatice (académie de Rennes) avec la fonction
    # corrigée ent_toutatice (voir en haut du fichier). Pour un autre ENT,
    # remplace-la par la fonction adaptée (voir pronotepy.ent).
    client = pronotepy.Client(
        PRONOTE_URL, USERNAME, PASSWORD, ent=ent_toutatice
    )
    if not client.logged_in:
        print("Connexion à Pronote échouée (identifiants ou ENT).", file=sys.stderr)
        return 1

    print(f"Connecté : {client.info.name} — {client.info.class_name}")
    nouveau = etat_actuel(client)
    ancien = charger_baseline()

    if not ancien:
        print("Première vérification : baseline créée, aucune alerte.")
        alertes = []
    else:
        alertes = detecter_nouveautes(ancien, nouveau)
        for alerte in alertes:
            notifier("Pronote", alerte)
        if not alertes:
            print("Rien de nouveau.")

    sauver_baseline(nouveau)
    if PUBLISH_STATUS:
        publier_statut(nouveau, alertes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
