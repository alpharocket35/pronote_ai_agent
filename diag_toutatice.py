"""Diagnostic Toutatice : affiche ce que renvoie vraiment la page de
connexion, pour comprendre pourquoi la librairie pronotepy n'y trouve
plus le formulaire attendu.

Utilisation :
    python diag_toutatice.py

Copie-colle ensuite tout ce qui s'affiche et envoie-le à Muse.
Aucun identifiant n'est demandé, rien n'est envoyé nulle part.
"""

import requests
from bs4 import BeautifulSoup

URL = "https://www.toutatice.fr/portail/auth/MonEspace"

try:
    r = requests.get(
        URL,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        timeout=30,
    )
except Exception as e:
    print(f"ERREUR : impossible de joindre la page ({type(e).__name__} : {e})")
    raise SystemExit(1)

print("status :", r.status_code)
print("url finale :", r.url)

soup = BeautifulSoup(r.text, "html.parser")
print("titre :", soup.title.string.strip() if soup.title and soup.title.string else "?")

forms = soup.find_all("form")
print("nombre de formulaires :", len(forms))
for f in forms:
    print("form action :", f.get("action"))
    for i in f.find_all("input"):
        valeur = (i.get("value") or "")[:80]
        print(f"  input name={i.get('name')!r} type={i.get('type')!r} value={valeur!r}")

texte = soup.get_text(" ", strip=True)
print("texte (300 premiers caracteres) :", texte[:300])
