"""Diagnostic EduConnect (sans identifiants) : suit la connexion jusqu'a
la page EduConnect, pour voir ou le parcours s'arrete.

Utilisation :
    python diag_educonnect.py

Copie-colle ensuite tout ce qui s'affiche et envoie-le a Muse.
Aucun identifiant n'est demande, rien n'est envoye nulle part.
"""

import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
MON_ESPACE = "https://www.toutatice.fr/portail/auth/MonEspace"

session = requests.Session()

# 1. Page de decouverte.
r = session.get(MON_ESPACE, headers=HEADERS, timeout=30)
print("etape 1 - decouverte : status", r.status_code, "| url :", r.url)
soup = BeautifulSoup(r.text, "html.parser")
form = None
for f in soup.find_all("form"):
    noms = {b.get("name") for b in f.find_all("button")}
    if "_saml_idp" in noms:
        form = f
        break
if form is None:
    print("etape 1 - ERREUR : formulaire de choix du profil introuvable")
    raise SystemExit(1)
payload = {}
for inp in form.find_all("input"):
    if inp.get("name"):
        payload[inp["name"]] = inp.get("value", "")
payload["_saml_idp"] = "eleve-educonnect"
action = urljoin(r.url, form.get("action") or "Ctrl")

# 2. Choix du profil Eleve / EduConnect.
r = session.post(action, data=payload, headers=HEADERS, timeout=30)
print("etape 2 - apres choix Eleve/EduConnect : status", r.status_code)
print("etape 2 - url finale :", r.url)
print("etape 2 - historique des redirections :", [x.url for x in r.history])

# 3. Page atteinte : est-ce bien le formulaire EduConnect ?
soup = BeautifulSoup(r.text, "html.parser")
print("etape 3 - titre :", soup.title.string.strip() if soup.title and soup.title.string else "?")
for f in soup.find_all("form"):
    print("etape 3 - formulaire action :", f.get("action"))
    for i in f.find_all("input"):
        print(f"  input name={i.get('name')!r} type={i.get('type')!r}")
texte = soup.get_text(" ", strip=True)
print("etape 3 - texte (300 premiers caracteres) :", texte[:300])
