// Accueil : le récit d'une vente. Le défilement fait avancer la caméra d'un agent à l'autre.
// Collé à la suite de `monde.js` et `lettres.js` par `core/decor/__init__.py`.

const RAYON = 4.6; // distance entre un agent et l'orchestrateur
const TAILLE = 0.72;
const ORDRE = [
  "sales", "customer_intelligence", "security", "humain", "payment", "financial_analyst", "strategy",
];
const PAS = (Math.PI * 2) / ORDRE.length;
const ETROIT = 900; // comme dans `accueil.css`
const ARRIVEE_MS = 2100;
const ACCROCHE = "Six agents vendent.\nAucun n'encaisse seul.";

const autour = (angle, rayon, y) => [Math.sin(angle) * rayon, y, Math.cos(angle) * rayon];
const place = (n) => autour(n * PAS, RAYON, TAILLE);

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

class Recit {
  constructor(racine) {
    this.racine = racine.querySelector(".accueil");
    this.un = (selecteur) => this.racine.querySelector(selecteur);
    this.defileur = document.querySelector('[data-testid="stMain"]');
    this.canvas = this.un("canvas");
    this.fin = new AbortController();
    this.but = 0; // place dans le récit, de 0 (titre) au nombre d'écrans
    this.ici = 0;
    this.souris = { x: 0, y: 0, vx: 0, vy: 0 };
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
    try {
      this.atelier = new Atelier(this.canvas, (t, ecart) => this.composer(t, ecart));
    } catch (erreur) {
      console.warn("Décor 3D indisponible :", erreur.message);
      this.racine.classList.add("sans-decor");
      return;
    }
    const options = { signal: this.fin.signal, passive: true };
    this.defileur.addEventListener("scroll", () => this.situer(), options);
    this.racine.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse" || calme()) return;
      const cadre = this.canvas.getBoundingClientRect();
      this.souris.vx = ((e.clientX - cadre.left) / cadre.width - 0.5) * 2;
      this.souris.vy = ((e.clientY - cadre.top) / cadre.height - 0.5) * 2;
      this.atelier.demander();
    }, options);
    this.taille = new ResizeObserver(() => this.mesurer());
    this.taille.observe(this.racine);
    if (calme()) this.debut = -Infinity;
    this.mesurer();
    this.ici = this.but; // retour sur la page au milieu du récit : pas de traversée
  }

  mesurer() {
    if (!this.atelier) return;
    const origine = this.racine.getBoundingClientRect().top;
    this.centres = [...this.racine.querySelectorAll(".ecran")].map((e) => {
      const cadre = e.getBoundingClientRect();
      return cadre.top - origine + cadre.height / 2;
    });
    this.format = this.canvas.clientWidth / this.canvas.clientHeight;
    this.etroit = innerWidth <= ETROIT;
    this.vues = this.centres.map((_, n) => this.vue(n));
    this.situer();
  }

  situer() {
    const milieu = this.defileur.getBoundingClientRect().top - this.racine.getBoundingClientRect().top + this.canvas.clientHeight / 2;
    const suivant = this.centres.findIndex((c) => c > milieu);
    if (suivant === -1) this.but = this.centres.length - 1;
    else if (suivant === 0) this.but = 0;
    else this.but = suivant - 1 + (milieu - this.centres[suivant - 1]) / (this.centres[suivant] - this.centres[suivant - 1]);
    this.atelier.demander();
  }

  // Caméra et message pour chaque écran du récit.
  vue(n) {
    const { etroit, format } = this;
    const droite = etroit ? 0 : 0.34 * format;
    const fin = this.centres.length - 1;
    let v;
    if (n === 0) {
      // Sur un grand écran, le texte s'éloigne du bord : la scène se décale avec lui.
      const bord = Math.max(0.055, 0.5 - 640 / this.canvas.clientWidth);
      v = {
        oeil: etroit ? [6.2, 6.4, 10.4] : [5.2, 4.4, 10.2], cible: [0, 0.7, 0], focale: etroit ? 1.48 : 2.12 * Math.min(1, format / 1.75),
        decalage: etroit ? [0, -0.42] : [(0.36 + (bord - 0.055) * 0.5) * format, -0.14], message: [0.6, 0.5, 2.5], puissance: 2.3,
      };
    } else if (n <= ORDRE.length) {
      const angle = (n - 1) * PAS;
      const [x, , z] = place(n - 1);
      const camera = angle + 0.75;
      const vers = (a, d, y) => [x + Math.sin(a) * d, y, z + Math.cos(a) * d];
      v = {
        oeil: vers(camera, 3.7, 1.42), cible: [x, 0.74, z], focale: etroit ? 1.35 : 2.35,
        decalage: etroit ? [0, 0.4] : [droite, 0.02], message: vers(camera - 0.62, 1.5, 0.2), puissance: 1.25,
      };
    } else if (n < fin) {
      v = {
        oeil: [0.6, 15.5, 7.5], cible: [0, 0, 0], focale: etroit ? 1.2 : 2.3,
        decalage: etroit ? [0, 0.55] : [droite, 0], message: [0, 3.6, 0], puissance: 4.5,
      };
    } else {
      v = {
        oeil: autour(-PAS / 2, 12.2, 1.25), cible: [0, 0.9, 0], focale: etroit ? 1.3 : 2.7,
        decalage: etroit ? [0, 0.62] : [0, 0.5], message: autour(-PAS / 2, 3.1, 0.4), puissance: 2.6,
      };
    }
    v.lacets = [Math.atan2(v.oeil[0], v.oeil[2]) + 0.35, ...ORDRE.map((_, k) => {
      const [x, , z] = place(k);
      return Math.atan2(v.oeil[0] - x, v.oeil[2] - z);
    })];
    return v;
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
    const suivi = calme() ? 1 : 1 - Math.exp(-ecart / 130);
    this.ici += (this.but - this.ici) * suivi;
    if (Math.abs(this.but - this.ici) < 0.0008) this.ici = this.but;
    const s = this.souris;
    s.x += (s.vx - s.x) * suivi;
    s.y += (s.vy - s.y) * suivi;
    const sourisBouge = Math.hypot(s.vx - s.x, s.vy - s.y) > 0.002;

    const n = Math.min(Math.floor(this.ici), this.vues.length - 2);
    const reste = this.ici - n;
    const t = deplacer(borner((reste - 0.12) / 0.76)); // la caméra s'arrête devant chaque agent
    const [a, b] = [this.vues[n], this.vues[n + 1]];
    const mix = (cle) => melanger(a[cle], b[cle], t);

    const arrivee = borner((maintenant - this.debut) / ARRIVEE_MS);
    const tombe = (k) => (1 - entrer(borner(arrivee * 1.9 - 0.1 * k))) * 9;
    const oeil = mix("oeil");
    const cote = unitaire(croiser(moins(mix("cible"), oeil), [0, 1, 0]));
    const ampleur = this.etroit ? 0 : 0.55;
    const camera = [oeil[0] + cote[0] * s.x * ampleur, oeil[1] - s.y * ampleur * 0.45, oeil[2] + cote[2] * s.x * ampleur];

    const lacets = a.lacets.map((l, k) => {
      const ecartAngle = Math.atan2(Math.sin(b.lacets[k] - l), Math.cos(b.lacets[k] - l));
      return l + ecartAngle * t;
    });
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
      oeil: camera,
      cible: mix("cible"),
      focale: mix("focale") * (0.88 + 0.12 * entrer(arrivee)),
      decalage: mix("decalage"),
      anneau: RAYON,
      bouge: this.ici !== this.but || arrivee < 1 || sourisBouge || Boolean(this.parle && !calme()),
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
    this.fin.abort();
    this.taille?.disconnect();
    this.atelier?.arreter();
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
