// Accueil : le récit d'une vente. Le défilement fait avancer la caméra d'un agent à l'autre.
// Collé à la suite de `monde.js`, `lettres.js`, `voix.js` et `cercle.js` par `core/decor/__init__.py`.

const ARRIVEE_MS = 2100;
const ACCROCHE = "Six agents vendent.\nAucun n'encaisse seul.";

const RECITS = new WeakMap();

export default function ({ data, parentElement, setTriggerValue }) {
  if (!RECITS.has(parentElement)) RECITS.set(parentElement, new Recit(parentElement));
  const recit = RECITS.get(parentElement);
  recit.demander = (page) => setTriggerValue("page", page);
  recit.ecrire(data);
  return () => {
    recit.arreter();
    RECITS.delete(parentElement);
  };
}

function creer(nom, classe, contenu) {
  const element = document.createElement(nom);
  if (classe) element.className = classe;
  if (Array.isArray(contenu)) element.append(...contenu);
  else if (contenu !== undefined) element.textContent = contenu;
  return element;
}

function lienVers(page, classe, contenu) {
  const lien = creer("a", classe, contenu);
  lien.href = page;
  lien.dataset.page = page;
  return lien;
}

// Ce que l'agent produit vraiment, montré à côté de son texte.
const PREUVES = {
  bulles: (bulles) => creer("div", "bulles", bulles.map((b) => creer("p", b.auteur, b.texte))),
  fiche: (lignes) => creer("dl", "fiche", lignes.flatMap(([nom, valeur]) => [creer("dt", "", nom), creer("dd", "", valeur)])),
  attaque: (texte) => creer("div", "attaque", [creer("p", "client", texte), creer("strong", "tampon", "Bloqué")]),
  demande: (texte) => creer("div", "demande", [creer("p", "", texte), creer("span", "badge", "En attente d'un humain")]),
  echeances: (parts) => creer("ol", "echeances", parts.map(([montant, jour]) => creer("li", "", [creer("strong", "", montant), creer("span", "", jour)]))),
  chiffres: (lignes) => creer("dl", "chiffres", lignes.map(([nom, nombre]) => creer("div", "", [creer("dd", "", nombre.toLocaleString("fr-FR")), creer("dt", "", nom)]))),
};

class Recit extends Voyage {
  constructor(racine) {
    super(racine.querySelector("canvas"));
    this.racine = racine.querySelector(".accueil");
    this.un = (selecteur) => this.racine.querySelector(selecteur);
    this.debut = performance.now() + 120;
    this.racine.addEventListener("click", (e) => this.suivre(e), { signal: this.fin.signal });
    this.fixes = [
      new Titre(this.un("h1"), ACCROCHE),
      ...["limites", "portes"].map((nom) => this.un(`.${nom} h2`)).map((h2) => new Titre(h2, h2.textContent)),
    ];
    this.titres = [];
    suivreLaSouris(() => [...this.fixes, ...this.titres], this.fin.signal);
  }

  ecrire(data) {
    const cle = JSON.stringify(data);
    if (cle === this.cle) return;
    this.cle = cle;
    this.un(".mode").textContent = data.mode;
    this.un(".actions").replaceChildren(...data.actions.map((a, k) => lienVers(a.page, k ? "second" : "principal", [a.texte])));
    this.titres = [];
    this.lecteurs?.forEach((lecteur) => lecteur.arreter());
    this.lecteurs = [];
    this.un(".etapes").replaceChildren(...data.etapes.map((e, k) => {
      const preuve = Object.entries(e.preuve).map(([type, contenu]) => PREUVES[type](contenu));
      const titre = creer("h2");
      this.titres.push(new Titre(titre, e.titre));
      const nom = creer("p", "nom", [creer("strong", "", e.nom), creer("span", "", e.role)]);
      const bloc = creer("div", "bloc", [nom, titre, creer("p", "texte", e.texte), ...preuve]);
      if (e.voix) {
        const lecteur = new Lecteur(this.fin.signal, (parle) => this.animer(parle ? k + 1 : 0));
        lecteur.preparer(e.voix);
        this.lecteurs.push(lecteur);
        nom.append(lecteur.element);
        nom.after(creer("p", "sens", e.sens));
      }
      return creer("section", `ecran etape ${e.agent}`, [bloc]);
    }));
    this.un(".limites ul").replaceChildren(...data.limites.map((texte) => creer("li", "", texte)));
    this.un(".portes nav").replaceChildren(...data.portes.map((p) => lienVers(p.page, "porte", [creer("strong", "", p.titre), creer("span", "", p.texte)])));
    this.un(".noms").replaceChildren(...data.etapes.map((e) => creer("span", "", e.nom)));
    if (!this.atelier) this.monter();
    else this.mesurer();
  }

  // L'agent qui parle s'éclaire au rythme de sa voix.
  animer(k) {
    this.parle = k;
    this.atelier?.demander();
  }

  // Un lien passe par la barre du haut, ou par Python si la barre ne l'a pas. Suivre l'adresse
  // rechargerait tout et fermerait la session.
  suivre(e) {
    const lien = e.composedPath().find((n) => n.dataset?.page);
    if (!lien || e.ctrlKey || e.metaKey) return;
    const nom = (l) => l.querySelector('[data-testid="stMarkdownContainer"]')?.textContent.trim();
    const cible = [...document.querySelectorAll('.st-key-menu [data-testid="stPageLink-NavLink"]')]
      .find((l) => nom(l) === lien.dataset.page);
    e.preventDefault();
    this.defileur.scrollTo(0, 0);
    if (cible) cible.click();
    else this.demander(lien.dataset.page);
  }

  monter() {
    if (calme()) this.debut = -Infinity;
    try {
      this.partir(this.racine);
    } catch (erreur) {
      console.warn("Décor 3D indisponible :", erreur.message);
      this.racine.classList.add("sans-decor");
      return;
    }
    this.taille.observe(this.racine);
  }

  trouver() {
    return [...this.racine.querySelectorAll(".ecran")].map((e) => this.hauteur(e));
  }

  // Caméra et message pour chaque écran du récit.
  vue(n) {
    const { etroit, format } = this;
    const fin = this.centres.length - 1;
    if (n === 0) {
      // Sur un grand écran, le texte s'éloigne du bord : la scène se décale avec lui.
      const bord = Math.max(0.055, 0.5 - 640 / this.canvas.clientWidth);
      return {
        oeil: etroit ? [6.2, 6.4, 10.4] : [5.2, 4.4, 10.2], cible: [0, 0.7, 0], focale: etroit ? 1.48 : 2.12 * Math.min(1, format / 1.75),
        decalage: etroit ? [0, -0.42] : [(0.36 + (bord - 0.055) * 0.5) * format, -0.14], message: [0.6, 0.5, 2.5], puissance: 2.3,
      };
    }
    if (n <= ORDRE.length) return devantAgent(n - 1, this);
    if (n < fin) {
      return {
        oeil: [0.6, 15.5, 7.5], cible: [0, 0, 0], focale: etroit ? 1.2 : 2.3,
        decalage: etroit ? [0, 0.55] : [0.34 * format, 0], message: [0, 3.6, 0], puissance: 4.5,
      };
    }
    return {
      oeil: autour(-PAS / 2, 12.2, 1.25), cible: [0, 0.9, 0], focale: etroit ? 1.3 : 2.7,
      decalage: etroit ? [0, 0.62] : [0, 0.5], message: autour(-PAS / 2, 3.1, 0.4), puissance: 2.6,
    };
  }

  // Entre deux agents, le message repasse toujours par l'orchestrateur.
  trajet(n, t) {
    const [de, vers] = [this.vues[n], this.vues[n + 1]];
    if (n < 1 || n >= ORDRE.length) return melanger(de.message, vers.message, deplacer(t));
    const [a, b] = [(n - 1) * PAS, n * PAS];
    const points = [
      de.message, autour(a + 0.27, RAYON - 0.1, 0.4), autour(a + 0.3, 2.1, 0.4),
      autour(b - 0.3, 2.1, 0.4), autour(b - 0.27, RAYON - 0.1, 0.4), vers.message,
    ];
    return courbe(points, deplacer(t));
  }

  composer(maintenant, ecart) {
    const { n, reste, mix, oeil, lacets, bouge } = this.avancer(ecart);
    const arrivee = borner((maintenant - this.debut) / ARRIVEE_MS);
    const tombe = (k) => (1 - entrer(borner(arrivee * 1.9 - 0.1 * k))) * 9;
    const eclat = (k) => borner(1.25 - Math.abs(this.ici - k) * 2.6);
    const message = this.trajet(n, borner((reste - 0.08) / 0.84));
    const venue = entrer(borner(arrivee * 2.4 - 1.4));
    const scene = {
      billes: [[0, 1.05 + tombe(0), 0, 1.05], ...ORDRE.map((_, k) => {
        const [x, y, z] = place(k);
        return [x, y + tombe(k + 1), z, TAILLE];
      })],
      matieres: this.matieres ??= [matiere("orchestrateur"), ...ORDRE.map(matiere)],
      tours: lacets.map((l, k) => [Math.cos(l), Math.sin(l), k ? eclat(k) * (k === this.parle ? 1.5 + Math.sin(maintenant / 95) * 0.7 : 1) : 0]),
      message: melanger([message[0] - 7, message[1] + 2.5, message[2] + 3], message, venue),
      puissance: mix("puissance") * venue,
      oeil,
      cible: mix("cible"),
      focale: mix("focale") * (0.88 + 0.12 * entrer(arrivee)),
      decalage: mix("decalage"),
      anneau: RAYON,
      bouge: bouge || arrivee < 1 || Boolean(this.parle && !calme()),
    };
    this.nommer(scene, arrivee);
    return scene;
  }

  // Le nom de chaque agent, au sol devant lui, sur les vues d'ensemble.
  nommer(scene, arrivee) {
    const fin = this.vues.length - 1;
    const loin = Math.min(Math.abs(this.ici), Math.abs(this.ici - (fin - 1)));
    const force = borner(1 - loin * 4) * borner(arrivee * 4 - 3);
    const noms = this.un(".noms");
    noms.style.opacity = force;
    if (!force) return;
    const [l, h] = [this.canvas.clientWidth, this.canvas.clientHeight];
    const disques = scene.billes.map(([x, y, z, r]) => {
      const p = Monde.projeter(scene, [x, y, z], this.format);
      return { x: p.x * l, y: p.y * h, z: p.z, r: ((r * scene.focale) / p.z) * (h / 2) };
    });
    [...noms.children].forEach((nom, k) => {
      const d = disques[k + 1];
      const y = d.y + d.r + 5;
      const demi = nom.offsetWidth / 2;
      // Un nom posé sur un agent plus proche serait illisible.
      const cache = disques.some((a) => a.z < d.z - 0.1 && Math.hypot(Math.max(0, Math.abs(a.x - d.x) - demi), a.y - y - 9) < a.r + 6);
      const enBas = this.etroit && y > h - 62; // la place de « Faites défiler »
      nom.style.opacity = cache || enBas || d.x + demi > l || d.x < demi ? 0 : 1;
      nom.style.transform = `translate(${(d.x - demi).toFixed(1)}px, ${y.toFixed(1)}px)`;
    });
  }

  arreter() {
    this.lecteurs?.forEach((lecteur) => lecteur.arreter());
    super.arreter();
  }
}

// Courbe lisse qui passe par tous les points (Catmull-Rom).
function courbe(points, t) {
  const x = borner(t) * (points.length - 1);
  const n = Math.min(Math.floor(x), points.length - 2);
  const u = x - n;
  const [a, b, c, d] = [points[Math.max(0, n - 1)], points[n], points[n + 1], points[Math.min(points.length - 1, n + 2)]];
  return b.map((v, i) => 0.5 * (2 * v + (c[i] - a[i]) * u + (2 * a[i] - 5 * v + 4 * c[i] - d[i]) * u * u
    + (3 * v - a[i] - 3 * c[i] + d[i]) * u ** 3));
}
