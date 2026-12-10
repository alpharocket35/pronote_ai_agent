// Tableau de bord Pronote AI Agent.
// Lit docs/status.json (écrit par pronote_agent.py à chaque vérification).
// Si le fichier est absent ou marqué "demo", on affiche des données d'exemple.

function el(id) { return document.getElementById(id); }

function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
}

function fmtHeure(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("fr-FR", {
    weekday: "short", day: "numeric", month: "short",
    hour: "2-digit", minute: "2-digit",
  });
}

function afficher(donnees) {
  el("eleve").textContent = donnees.eleve || "—";
  el("classe").textContent = donnees.classe || "—";
  el("derniere-verif").textContent = fmtHeure(donnees.derniere_verification);

  const alertes = el("alertes");
  alertes.innerHTML = "";
  if (donnees.alertes && donnees.alertes.length > 0) {
    donnees.alertes.forEach(function (a) {
      const span = document.createElement("span");
      span.className = "badge warn";
      span.textContent = "🆕 " + a;
      alertes.appendChild(span);
    });
  } else {
    const span = document.createElement("span");
    span.className = "badge ok";
    span.textContent = "✅ Rien de nouveau";
    alertes.appendChild(span);
  }

  const devoirs = el("devoirs");
  devoirs.innerHTML = "";
  (donnees.devoirs || []).forEach(function (d) {
    const li = document.createElement("li");
    li.innerHTML = "<strong>" + d.matiere + "</strong> — " + d.description +
      ' <span class="date">pour le ' + fmtDate(d.date) + "</span>";
    devoirs.appendChild(li);
  });
  if (!donnees.devoirs || donnees.devoirs.length === 0) {
    devoirs.innerHTML = "<li>Aucun devoir en attente 🎉</li>";
  }

  const notes = el("notes");
  notes.innerHTML = "";
  (donnees.notes || []).forEach(function (n) {
    const li = document.createElement("li");
    li.innerHTML = "<strong>" + n.matiere + "</strong> : " + n.note +
      ' <span class="date">' + fmtDate(n.date) + "</span>";
    notes.appendChild(li);
  });
  if (!donnees.notes || donnees.notes.length === 0) {
    notes.innerHTML = "<li>Aucune note récente.</li>";
  }

  const edt = el("edt");
  edt.innerHTML = "";
  const parJour = {};
  (donnees.cours || []).forEach(function (c) {
    (parJour[c.date] = parJour[c.date] || []).push(c);
  });
  Object.keys(parJour).sort().forEach(function (jour) {
    const h3 = document.createElement("h3");
    h3.textContent = fmtDate(jour);
    edt.appendChild(h3);
    const ul = document.createElement("ul");
    ul.className = "liste";
    parJour[jour].forEach(function (c) {
      const li = document.createElement("li");
      let texte = c.debut + "–" + c.fin + " · <strong>" + c.matiere + "</strong>";
      if (c.prof) texte += " (" + c.prof + ")";
      if (c.salle) texte += " · salle " + c.salle;
      if (c.annule) texte += ' <span class="badge warn">Annulé</span>';
      if (c.classe_absente) texte += ' <span class="badge warn">Classe absente</span>';
      li.innerHTML = texte;
      ul.appendChild(li);
    });
    edt.appendChild(ul);
  });
  if (!donnees.cours || donnees.cours.length === 0) {
    edt.innerHTML = "<p>Aucun cours affiché.</p>";
  }

  el("absences").textContent = donnees.absences_total ?? "—";
  el("absences-nj").textContent = donnees.absences_non_justifiees ?? "—";
  el("retards").textContent = donnees.retards_total ?? "—";
}

fetch("status.json")
  .then(function (r) { if (!r.ok) throw new Error("pas de status.json"); return r.json(); })
  .then(function (donnees) {
    if (donnees.demo) el("demo-banner").hidden = false;
    afficher(donnees);
  })
  .catch(function () {
    el("demo-banner").hidden = false;
    afficher({
      eleve: "Exemple Élève", classe: "2 MTNE 1",
      derniere_verification: new Date().toISOString(),
      alertes: [], devoirs: [], notes: [], cours: [],
      absences_total: 0, absences_non_justifiees: 0, retards_total: 0,
    });
  });

// Générateur de configuration : tout se passe dans le navigateur,
// rien n'est envoyé sur un serveur.
el("cfg-generer").addEventListener("click", function () {
  const url = el("cfg-url").value.trim();
  const user = el("cfg-user").value.trim();
  const pass = el("cfg-pass").value;
  const publish = el("cfg-publish").checked;
  if (!url || !user || !pass) {
    alert("Remplis l'adresse Pronote, ton identifiant et ton mot de passe.");
    return;
  }
  const lignes = [
    "export PRONOTE_URL=\"" + url + "\"",
    "export PRONOTE_USERNAME=\"" + user + "\"",
    "export PRONOTE_PASSWORD=\"" + pass + "\"",
  ];
  if (publish) lignes.push("export PUBLISH_STATUS=1");
  lignes.push("", "venv/bin/python pronote_agent.py");
  const sortie = el("cfg-sortie");
  sortie.textContent = lignes.join("\n");
  sortie.hidden = false;
});
