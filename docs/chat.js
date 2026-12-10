// Chat Pronote AI — interface façon ChatGPT, 100 % côté navigateur.
// Les réponses viennent de docs/status.json, écrit par pronote_agent.py.
// GitHub Pages n'héberge que des fichiers statiques : pas de serveur, pas
// de vraie IA ici. Pour discuter librement, il faudrait un backend avec
// une clé d'API (par exemple sur un Raspberry Pi ou un petit VPS).

let donnees = null;

function el(id) { return document.getElementById(id); }

function fmtDate(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
}

function ajouterMessage(texte, qui) {
  const div = document.createElement("div");
  div.className = "msg " + qui;
  div.textContent = texte;
  el("messages").appendChild(div);
  el("messages").scrollTop = el("messages").scrollHeight;
  return div;
}

function demainISO() {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
}

function aujourdHuiISO() {
  return new Date().toISOString().slice(0, 10);
}

function repondre(question) {
  const q = question.toLowerCase();
  if (!donnees) return "Je n'ai pas encore chargé tes données Pronote. Réessaie dans quelques secondes.";

  // Données privées : rien n'est publié ici. Chacun se connecte avec
  // son propre compte via l'appli web (python app.py).
  if (donnees.prive) return "Tes données Pronote sont privées et ne sont pas publiées sur ce site. Lance l'appli web sur ton PC avec « python app.py », ouvre http://127.0.0.1:5000 et connecte-toi avec ton compte ÉduConnect pour voir tes devoirs, tes notes et ton emploi du temps. 🙂";

  // Devoirs
  if (q.includes("devoir") || q.includes("leçon") || q.includes("lecon") || q.includes("travail")) {
    const cible = q.includes("demain") ? demainISO() : null;
    const liste = (donnees.devoirs || []).filter(function (d) { return !cible || d.date === cible; });
    if (liste.length === 0) return cible ? "Aucun devoir pour demain. 🎉" : "Aucun devoir en attente. 🎉";
    let out = cible ? "Devoirs pour demain (" + fmtDate(cible) + ") :\n" : "Devoirs à faire :\n";
    liste.forEach(function (d) { out += "• " + d.matiere + " (" + fmtDate(d.date) + ") : " + d.description + "\n"; });
    return out.trim();
  }

  // Notes
  if (q.includes("note") || q.includes("moyenne") || q.includes("résultat") || q.includes("resultat")) {
    const notes = donnees.notes || [];
    if (notes.length === 0) return "Aucune note récente trouvée.";
    let out = "Tes dernières notes :\n";
    notes.forEach(function (n) { out += "• " + n.matiere + " : " + n.note + " (" + fmtDate(n.date) + ")\n"; });
    return out.trim();
  }

  // Cours annulés / prof absent
  if (q.includes("annul") || q.includes("absent") || q.includes("prof")) {
    const annules = (donnees.cours || []).filter(function (c) { return c.annule || c.classe_absente; });
    if (annules.length === 0) return "Aucun cours annulé, aucun prof absent pour aujourd'hui et demain. ✅";
    let out = "Cours concernés :\n";
    annules.forEach(function (c) {
      out += "• " + c.matiere + " le " + fmtDate(c.date) + " de " + c.debut + " à " + c.fin;
      if (c.annule) out += " — annulé";
      if (c.classe_absente) out += " — classe absente";
      out += "\n";
    });
    return out.trim();
  }

  // Emploi du temps
  if (q.includes("emploi") || q.includes("cours") || q.includes("horaire") || q.includes("demain") || q.includes("aujourd")) {
    const jour = q.includes("demain") ? demainISO() : aujourdHuiISO();
    const cours = (donnees.cours || []).filter(function (c) { return c.date === jour; });
    if (cours.length === 0) return "Pas de cours trouvé pour " + fmtDate(jour) + ".";
    let out = "Emploi du temps — " + fmtDate(jour) + " :\n";
    cours.forEach(function (c) {
      out += "• " + c.debut + "–" + c.fin + " : " + c.matiere;
      if (c.prof) out += " (" + c.prof + ")";
      if (c.salle) out += " · salle " + c.salle;
      if (c.annule) out += " [annulé]";
      out += "\n";
    });
    return out.trim();
  }

  // Vie scolaire
  if (q.includes("absence") || q.includes("retard")) {
    return "Absences : " + (donnees.absences_total ?? "—") + " dont " +
      (donnees.absences_non_justifiees ?? "—") + " non justifiées.\nRetards : " +
      (donnees.retards_total ?? "—") + ".";
  }

  // Bonjour / aide
  if (q.includes("bonjour") || q.includes("salut") || q.includes("aide") || q.includes("quoi") || q.includes("que peux")) {
    return "Salut ! 👋 Je peux te répondre sur ton Pronote :\n" +
      "• « Quels devoirs pour demain ? »\n" +
      "• « Mes dernières notes ? »\n" +
      "• « Y a-t-il un cours annulé ? »\n" +
      "• « Emploi du temps de demain ? »\n" +
      "• « Mes absences et retards ? »";
  }

  return "Je ne sais répondre qu'aux questions sur ton Pronote (devoirs, notes, emploi du temps, absences, cours annulés). Essaie une des suggestions en dessous. 🙂";
}

function envoyer(question) {
  const texte = (question || el("input").value).trim();
  if (!texte) return;
  ajouterMessage(texte, "user");
  el("input").value = "";
  const attente = ajouterMessage("…", "assistant typing");
  setTimeout(function () {
    attente.classList.remove("typing");
    attente.textContent = repondre(texte);
    el("messages").scrollTop = el("messages").scrollHeight;
  }, 500);
}

el("form").addEventListener("submit", function (e) {
  e.preventDefault();
  envoyer();
});

document.querySelectorAll("#suggestions button").forEach(function (b) {
  b.addEventListener("click", function () { envoyer(b.textContent); });
});

el("nouveau").addEventListener("click", function () {
  el("messages").innerHTML = "";
  accueillir();
});

function accueillir() {
  ajouterMessage(
    "Salut ! 👋 Je suis ton assistant Pronote. Demande-moi tes devoirs, tes notes ou ton emploi du temps.",
    "assistant"
  );
}

fetch("status.json")
  .then(function (r) { if (!r.ok) throw new Error("pas de status.json"); return r.json(); })
  .then(function (d) {
    donnees = d;
    if (d.demo) el("demo-banner").hidden = false;
    el("side-statut").textContent = "Dernière vérification : " +
      new Date(d.derniere_verification).toLocaleString("fr-FR", {
        day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
      });
    accueillir();
  })
  .catch(function () {
    el("demo-banner").hidden = false;
    donnees = { devoirs: [], notes: [], cours: [], absences_total: 0, absences_non_justifiees: 0, retards_total: 0 };
    accueillir();
  });
