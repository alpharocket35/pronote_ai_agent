"""Diagnostic Toutatice (v2) : affiche les formulaires ET les boutons de
la page de choix du profil, pour savoir comment choisir "Eleve / EduConnect".

Utilisation :
    python diag_toutatice.py

Copie-colle ensuite tout ce qui s'affiche et envoie-le a Muse.
Aucun identifiant n'est demande, rien n'est envoye nulle part.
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

for num, f in enumerate(soup.find_all("form"), 1):
    print(f"--- formulaire {num} : action={f.get('action')!r} method={f.get('method')!r}")
    for i in f.find_all("input"):
        valeur = (i.get("value") or "")[:100]
        print(f"  input name={i.get('name')!r} type={i.get('type')!r} value={valeur!r}")
    for b in f.find_all("button"):
        print(f"  button type={b.get('type')!r} name={b.get('name')!r} value={b.get('value')!r} texte={b.get_text(' ', strip=True)!r}")

# Liens de choix de profil, s'il y en a en dehors des formulaires.
for a in soup.find_all("a"):
    texte = a.get_text(" ", strip=True)
    if texte and ("lve" in texte or "duConnect" in texte or "arent" in texte or "nseignant" in texte):
        print(f"lien : texte={texte!r} href={(a.get('href') or '')[:160]!r}")
