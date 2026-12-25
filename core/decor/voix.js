// Voix des agents : un texte lu à voix haute, seulement après un clic.
// Collé devant `ecouter.js` et `accueil.js` par `core/decor/__init__.py`.

const synthese = window.speechSynthesis;

// Les voix installées sur l'appareil. Une voix « en ligne » enverrait le texte à un serveur.
const voixInstallees = () => (synthese?.getVoices() ?? [])
  .filter((v) => v.localService && v.lang.toLowerCase().startsWith("fr"))
  .sort((a, b) => a.name.localeCompare(b.name));

async function choisirVoix(rang) {
  // Chrome donne la liste un peu après la première demande.
  for (let essai = 0; synthese && essai < 20 && !voixInstallees().length; essai++) {
    await new Promise((suite) => setTimeout(suite, 50));
  }
  const voix = voixInstallees();
  return voix.length ? voix[rang % voix.length] : null;
}

class Lecteur {
  constructor(signal, prevenir = () => {}) {
    this.prevenir = prevenir; // appelé quand la voix commence ou s'arrête
    this.tour = null; // la lecture en cours : une ancienne ne doit pas arrêter la nouvelle
    this.element = document.createElement("div");
    this.bouton = document.createElement("button");
    this.libelle = document.createElement("span");
    this.note = document.createElement("span");
    const ondes = document.createElement("span");
    this.element.className = "voix";
    ondes.className = "ondes";
    ondes.setAttribute("aria-hidden", "true");
    ondes.append(...Array.from({ length: 4 }, () => document.createElement("i")));
    this.note.className = "note";
    this.note.setAttribute("role", "status");
    this.bouton.type = "button";
    this.bouton.append(ondes, this.libelle);
    this.element.append(this.bouton, this.note);

    this.bouton.addEventListener("click", () => (this.tour ? this.arreter() : this.lire()), { signal });
    // Un seul agent parle à la fois, même entre deux boutons dessinés à des endroits différents.
    document.addEventListener("voix", (e) => { if (e.detail !== this) this.finir(); }, { signal });
    window.addEventListener("pagehide", () => this.arreter(), { signal });
    voixInstallees(); // la première demande lance le chargement de la liste
  }

  preparer(dit) {
    this.dit = dit;
    if (!this.tour) this.finir();
  }

  async lire() {
    const tour = {};
    synthese?.cancel();
    document.dispatchEvent(new CustomEvent("voix", { detail: this }));
    this.tour = tour;
    this.note.textContent = "";
    this.montrer(true);
    const { phrases, rang, hauteur, vitesse } = this.dit;
    const voix = await choisirVoix(rang);
    if (this.tour !== tour) return; // arrêtée pendant l'attente
    if (!voix) return this.finir("Aucune voix française n'est installée sur cet appareil.");

    // Gardées dans `tour` : Chrome oublie une phrase que rien ne retient, et sa fin n'arrive pas.
    tour.file = phrases.map((texte) => Object.assign(new SpeechSynthesisUtterance(texte), {
      voice: voix, lang: voix.lang, pitch: hauteur, rate: vitesse,
    }));
    const terminer = (message) => { if (this.tour === tour) this.finir(message); };
    tour.file.at(-1).onend = () => terminer();
    for (const phrase of tour.file) {
      phrase.onerror = () => terminer("La lecture s'est arrêtée. Réessayez.");
      synthese.speak(phrase);
    }
  }

  arreter() {
    if (!this.tour) return;
    this.finir();
    synthese.cancel();
  }

  finir(message = "") {
    this.tour = null;
    this.note.textContent = message;
    this.montrer(false);
  }

  montrer(parle) {
    this.libelle.textContent = parle ? "Arrêter la voix" : `Écouter ${this.dit.nom}`;
    this.element.classList.toggle("parle", parle);
    this.prevenir(parle);
  }
}
