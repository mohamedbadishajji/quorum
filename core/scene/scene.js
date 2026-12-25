// Scène 3D du dashboard, dessinée dans un canvas sans aucune bibliothèque.
//
// Deux vues :
// - « jours » : un calendrier, une barre par jour. La projection n'a pas de perspective :
//   deux barres de même valeur ont la même hauteur à l'écran, devant comme derrière.
// - « equipe » : les agents autour de l'orchestrateur. Les points qui circulent
//   représentent les messages du journal.
//
// Streamlit appelle la fonction exportée à chaque changement de données. La scène est
// gardée entre deux appels : les barres passent de l'ancienne valeur à la nouvelle.

const PLEIN = [16, 168, 148]; // #10a894
const CONTROLE = [217, 130, 43]; // #d9822b
const MUET = [104, 133, 126];
const SOL = [24, 74, 65];
const ENCRE = "#e8f4f1";
const ENCRE_DOUCE = "#a3c2bb";

const COTE = 0.66; // largeur d'une barre, pour une case de 1
const HAUTEUR = 2.5; // hauteur de la plus grande barre
const RAYON = 3.1; // distance entre un agent et l'orchestrateur
const JOURS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."];
// Ordre du parcours de vente autour de l'orchestrateur
const ORBITE = [
  "sales", "customer_intelligence", "security", "humain", "payment", "financial_analyst", "strategy",
];
const CENTRE = "orchestrateur";
const VETO = new Set(["security", "humain"]);
const ETROIT = 600; // en dessous, les noms des agents passent sous les sphères

const CAMERAS = {
  jours: { lacet: -0.6, tangage: 0.78 },
  equipe: { lacet: 0, tangage: 0.55 },
};

const borner = (v, min, max) => Math.min(max, Math.max(min, v));
const melanger = (a, b, t) => a + (b - a) * t;
const entrer = (t) => 1 - (1 - t) ** 5; // ease-out : ce qui apparaît
const deplacer = (t) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2); // ease-in-out
const teinte = (c, k, a = 1) => `rgba(${c.map((v) => Math.round(borner(v * k, 0, 255))).join()},${a})`;

const melangerCouleurs = (c, blanc) => c.map((v) => melanger(v, 255, blanc));

const dt = (millimes) =>
  (millimes / 1000).toLocaleString("fr-FR", {
    minimumFractionDigits: millimes % 1000 ? 3 : 0,
    maximumFractionDigits: 3,
  }) + " DT";
const compter = (n, mot) => `${n.toLocaleString("fr-FR")} ${mot}${n > 1 ? "s" : ""}`;
const enDate = (iso) => new Date(iso + "T00:00:00Z");
const formater = (options) => {
  const format = new Intl.DateTimeFormat("fr-FR", { ...options, timeZone: "UTC" });
  return (iso) => format.format(enDate(iso)).replace(/(^| )1 /, "$11er ");
};
const dateLongue = formater({ weekday: "long", day: "numeric", month: "long" });
const dateCourte = formater({ day: "numeric", month: "short" });

const MESURES = {
  revenu: {
    plein: (j) => j.encaisse,
    total: (j) => j.engage,
    lire: dt,
    legende: [["", "Encaissé"], ["verre", "À encaisser, paiements en 3 fois"]],
  },
  ventes: {
    plein: (j) => j.ventes,
    total: (j) => j.ventes,
    lire: (n) => compter(n, "vente"),
    legende: [["", "Ventes du jour"]],
  },
  conversations: {
    plein: (j) => j.conversations,
    total: (j) => j.conversations,
    lire: (n) => compter(n, "conversation"),
    legende: [["", "Conversations ouvertes dans la journée"]],
  },
};
const LEGENDE_EQUIPE = [
  ["rond", "Agent"],
  ["controle", "Peut bloquer un paiement"],
];

const SCENES = new WeakMap();

export default function ({ data, parentElement }) {
  let scene = SCENES.get(parentElement);
  if (!scene) {
    scene = new Scene(parentElement);
    SCENES.set(parentElement, scene);
  }
  scene.recevoir(data);
  return () => {
    scene.arreter();
    SCENES.delete(parentElement);
  };
}

class Scene {
  constructor(racine) {
    const un = (selecteur) => racine.querySelector(selecteur);
    this.cadre = un(".scene");
    this.canvas = un("canvas");
    this.ctx = this.canvas.getContext("2d");
    this.bulle = un(".bulle");
    this.legende = un(".legende");
    this.lecture = un(".lecture");
    this.mesures = un(".mesures");
    this.boutonPause = un(".pause");
    this.boutonRecentrer = un(".recentrer");
    this.aide = un(".aide");
    this.commandes = un(".commandes");
    this.pied = un(".pied");

    this.barres = [];
    this.noeuds = [];
    this.liens = [];
    this.semaines = 1;
    this.mouvements = [];
    this.vue = "jours";
    this.mesure = "revenu";
    this.etat = { equipe: 0, lacet: -0.45, tangage: 0 }; // equipe : 0 = jours, 1 = équipe
    this.elan = 0;
    this.horloge = 0; // avance seulement quand l'équipe bouge
    this.choisi = null;
    this.pause = false;
    this.visible = true;
    this.ratio = Math.min(window.devicePixelRatio || 1, 2);
    this.lenteur = { images: 0, total: 0 };

    this.fin = new AbortController();
    this.ecouter();
  }

  // --- Données ---

  recevoir(data) {
    const premier = this.barres.length === 0;
    const anciennes = new Map(this.barres.map((b) => [b.jour, b]));
    const lundi = (enDate(data.jours[0].jour).getUTCDay() + 6) % 7;
    this.semaines = Math.ceil((lundi + data.jours.length) / 7);
    this.barres = data.jours.map((donnees, n) => {
      const barre = anciennes.get(donnees.jour) ?? { jour: donnees.jour, haut: 0, plein: 0, eclat: 0 };
      const change = JSON.stringify(barre.donnees) !== JSON.stringify(donnees);
      barre.donnees = donnees;
      barre.x = ((lundi + n) % 7) - 3;
      barre.z = Math.floor((lundi + n) / 7) - (this.semaines - 1) / 2;
      if (change && !premier) this.eclairer(barre);
      return barre;
    });

    const anciens = new Map(this.noeuds.map((n) => [n.id, n]));
    this.noeuds = data.agents.map((agent) => {
      const noeud = anciens.get(agent.id) ?? { eclat: 0 };
      if (noeud.actions < agent.actions) this.eclairer(noeud);
      const rang = ORBITE.indexOf(agent.id);
      const angle = (rang / ORBITE.length) * Math.PI * 2;
      const rayon = agent.id === CENTRE ? 0 : RAYON;
      return Object.assign(noeud, agent, { rang, x: Math.sin(angle) * rayon, z: Math.cos(angle) * rayon });
    });
    const parId = new Map(this.noeuds.map((n) => [n.id, n]));
    const plus = Math.max(1, ...data.liens.map((l) => l.nombre));
    this.liens = data.liens.map((l) => ({
      de: parId.get(l.de),
      vers: parId.get(l.vers),
      points: Math.max(1, Math.round((l.nombre / plus) * 7)),
    }));

    if (!this.barres.includes(this.choisi) && !this.noeuds.includes(this.choisi)) this.choisi = null;
    this.monter(premier);
    this.decrire();
    if (premier) this.animer(this.etat, "lacet", 0, 1500, entrer);
    this.demander();
  }

  // Signale une donnée qui vient de changer.
  eclairer(objet) {
    if (this.calme) return;
    objet.eclat = 1;
    this.animer(objet, "eclat", 0, 2600, entrer);
  }

  // Fait passer chaque barre à la valeur de la mesure choisie.
  monter(premier) {
    const mesure = MESURES[this.mesure];
    this.plus = Math.max(1, ...this.barres.map((b) => mesure.total(b.donnees)));
    this.barres.forEach((b, n) => {
      const attente = premier ? 150 + (b.x + 3 + n / 7) * 45 : (b.x + 3) * 18;
      const duree = premier ? 1000 : 600;
      this.animer(b, "haut", (mesure.total(b.donnees) / this.plus) * HAUTEUR, duree, entrer, attente);
      this.animer(b, "plein", (mesure.plein(b.donnees) / this.plus) * HAUTEUR, duree, entrer, attente);
    });
  }

  // --- Mouvement ---

  get calme() {
    return this.reduit.matches;
  }

  animer(objet, cle, vers, duree, courbe, attente = 0) {
    this.mouvements = this.mouvements.filter((m) => m.objet !== objet || m.cle !== cle);
    if (this.calme) objet[cle] = vers;
    else this.mouvements.push({ objet, cle, de: objet[cle], vers, duree, courbe, debut: performance.now() + attente });
    this.demander();
  }

  demander() {
    if (!this.image && this.visible) this.image = requestAnimationFrame((t) => this.tour(t));
  }

  tour(t) {
    this.image = 0;
    const ecart = Math.min(60, t - (this.avant ?? t));
    this.mouvements = this.mouvements.filter((m) => {
      const p = borner((t - m.debut) / m.duree, 0, 1);
      if (t >= m.debut) m.objet[m.cle] = melanger(m.de, m.vers, m.courbe(p));
      return p < 1;
    });
    if (Math.abs(this.elan) > 0.0002 && !this.prise) {
      this.tourner(this.elan * ecart, 0);
      this.elan *= 0.994 ** ecart;
    } else if (!this.prise) this.elan = 0;

    const circule = this.vue === "equipe" && !this.pause && !this.calme;
    if (circule) this.horloge += ecart / 1000;
    this.dessiner();
    this.surveiller(ecart);
    const continuer = circule || this.mouvements.length > 0 || this.elan !== 0;
    this.avant = continuer ? t : undefined;
    if (continuer) this.demander();
  }

  // Sur une machine lente, la scène réduit sa finesse au lieu de saccader.
  surveiller(ecart) {
    if (!ecart || this.ratio === 1) return;
    this.lenteur.images += 1;
    this.lenteur.total += ecart;
    if (this.lenteur.images < 50) return;
    if (this.lenteur.total / 50 > 24) {
      this.ratio = 1;
      this.mesurer();
    }
    this.lenteur = { images: 0, total: 0 };
  }

  tourner(lacet, tangage) {
    // Le calendrier garde toujours la semaine en cours devant.
    const base = CAMERAS[this.vue];
    this.etat.lacet = borner(this.etat.lacet + lacet, -1.3 - base.lacet, 1.3 - base.lacet);
    this.etat.tangage = borner(this.etat.tangage + tangage, 0.3 - base.tangage, 1.3 - base.tangage);
    this.montrerRecentrer(true);
  }

  // --- Commandes ---

  ecouter() {
    const options = { signal: this.fin.signal };
    this.reduit = window.matchMedia("(prefers-reduced-motion: reduce)");
    this.reduit.addEventListener("change", () => this.demander(), options);
    this.cadre.querySelectorAll("[data-vue]").forEach((b) =>
      b.addEventListener("click", () => this.changerVue(b.dataset.vue), options));
    this.mesures.querySelectorAll("[data-mesure]").forEach((b) =>
      b.addEventListener("click", () => this.changerMesure(b.dataset.mesure), options));
    this.boutonPause.addEventListener("click", () => {
      this.pause = !this.pause;
      this.boutonPause.textContent = this.pause ? "Reprendre" : "Mettre en pause";
      this.demander();
    }, options);
    this.boutonRecentrer.addEventListener("click", () => this.recentrer(), options);

    const c = this.canvas;
    c.addEventListener("pointerdown", (e) => {
      this.prise = { x: e.clientX, y: e.clientY };
      this.elan = 0;
      c.setPointerCapture(e.pointerId);
      this.choisir(this.viser(e));
    }, options);
    c.addEventListener("pointermove", (e) => {
      if (!this.prise) return this.choisir(this.viser(e));
      const dx = e.clientX - this.prise.x;
      const dy = e.clientY - this.prise.y;
      if (!this.prise.tourne && Math.hypot(dx, dy) < 5) return;
      this.prise = { x: e.clientX, y: e.clientY, tourne: true };
      c.classList.add("tourne");
      this.choisir(null);
      this.tourner(dx * 0.007, dy * 0.005);
      this.elan = this.calme ? 0 : dx * 0.0002;
      this.demander();
    }, options);
    const lacher = () => {
      this.prise = null;
      c.classList.remove("tourne");
      this.demander();
    };
    c.addEventListener("pointerup", lacher, options);
    c.addEventListener("pointercancel", lacher, options);
    c.addEventListener("pointerleave", () => this.choisir(null), options);
    c.addEventListener("blur", () => this.choisir(null), options);
    c.addEventListener("keydown", (e) => this.touche(e), options);

    this.observateurs = [
      new ResizeObserver(() => this.mesurer()),
      new IntersectionObserver(([vu]) => {
        this.visible = vu.isIntersecting;
        this.demander();
      }),
    ];
    this.observateurs.forEach((o) => o.observe(this.cadre));
  }

  arreter() {
    this.fin.abort();
    this.observateurs.forEach((o) => o.disconnect());
    cancelAnimationFrame(this.image);
    this.visible = false;
  }

  mesurer() {
    this.l = this.cadre.clientWidth;
    this.h = this.cadre.clientHeight;
    this.canvas.width = this.l * this.ratio;
    this.canvas.height = this.h * this.ratio;
    this.haut = this.commandes.offsetHeight + 22;
    this.bas = this.pied.offsetHeight + 16;
    this.dessiner(); // tout de suite : changer la taille d'un canvas l'efface
  }

  changerVue(vue) {
    if (vue === this.vue) return;
    this.vue = vue;
    const equipe = vue === "equipe";
    this.cadre.querySelectorAll("[data-vue]").forEach((b) =>
      b.setAttribute("aria-pressed", b.dataset.vue === vue));
    this.mesures.hidden = equipe;
    this.boutonPause.hidden = !equipe || this.calme;
    this.choisir(null);
    this.animer(this.etat, "equipe", equipe ? 1 : 0, 1100, deplacer);
    this.recentrer();
    this.decrire();
  }

  changerMesure(mesure) {
    this.mesure = mesure;
    this.mesures.querySelectorAll("[data-mesure]").forEach((b) =>
      b.setAttribute("aria-pressed", b.dataset.mesure === mesure));
    this.choisir(null);
    this.monter(false);
    this.decrire();
  }

  recentrer() {
    this.elan = 0;
    this.animer(this.etat, "lacet", 0, 700, deplacer);
    this.animer(this.etat, "tangage", 0, 700, deplacer);
    this.montrerRecentrer(false);
  }

  // Le bouton prend la place de l'aide : rien ne bouge autour.
  montrerRecentrer(oui) {
    this.boutonRecentrer.hidden = !oui;
    this.aide.hidden = oui;
  }

  touche(e) {
    const objets = this.vue === "jours" ? this.barres : this.noeuds;
    const actuel = objets.indexOf(this.choisi);
    const suivants = {
      ArrowRight: actuel + 1,
      ArrowLeft: actuel < 0 ? objets.length - 1 : actuel - 1,
      Home: 0,
      End: objets.length - 1,
    };
    if (e.key === "Escape") this.choisir(null);
    else if (e.key in suivants) {
      this.choisir(objets[borner(suivants[e.key], 0, objets.length - 1)]);
      this.lecture.textContent = this.phrases(this.choisi).join(", ");
    } else return;
    e.preventDefault();
  }

  viser(e) {
    const cadre = this.canvas.getBoundingClientRect();
    const x = e.clientX - cadre.left;
    const y = e.clientY - cadre.top;
    if (this.vue === "equipe") {
      return this.noeuds.find((n) => n.ecran && Math.hypot(n.ecran.x - x, n.ecran.y - y) < n.ecran.r + 12) ?? null;
    }
    // La dernière barre dessinée est devant les autres.
    return this.ordre?.findLast((b) => contient(b.contour, x, y)) ?? null;
  }

  choisir(objet) {
    if (objet === this.choisi) return;
    this.choisi = objet;
    this.demander();
  }

  // --- Textes ---

  phrases(objet) {
    if (this.vue === "equipe") {
      const veto = VETO.has(objet.id) ? ["Peut bloquer un paiement"] : [];
      const actions = objet.actions ? compter(objet.actions, "action") + " dans le journal" : "Aucune action pour l'instant";
      return [objet.nom, ...(objet.role ? [`Agent ${objet.role}`] : []), actions, ...veto];
    }
    const j = objet.donnees;
    const { lire, total } = MESURES[this.mesure];
    const suite = [dateLongue(j.jour)];
    if (this.mesure === "revenu" && j.engage) suite.push(`dont ${dt(j.encaisse)} encaissés`);
    if (this.mesure !== "ventes") suite.push(compter(j.ventes, "vente"));
    if (this.mesure !== "conversations") suite.push(compter(j.conversations, "conversation"));
    return [lire(total(j)), ...suite];
  }

  decrire() {
    const equipe = this.vue === "equipe";
    const mesure = MESURES[this.mesure];
    this.legende.replaceChildren(...(equipe ? LEGENDE_EQUIPE : mesure.legende).map(([classe, texte]) => {
      const li = document.createElement("li");
      li.className = classe;
      li.textContent = texte;
      return li;
    }));
    const record = this.record();
    this.canvas.setAttribute("aria-label", equipe
      ? "Équipe d'agents. " + this.noeuds.map((n) => `${n.nom}${n.role && `, ${n.role}`} : ${compter(n.actions, "action")}`).join(". ")
      : `Activité sur ${compter(this.barres.length, "jour")}. Meilleur jour : ${dateLongue(record.jour)}, `
        + `${mesure.lire(mesure.total(record.donnees))}. Flèches gauche et droite pour lire chaque jour.`);
  }

  // Le jour le plus haut ; le plus récent en cas d'égalité.
  record() {
    const { total } = MESURES[this.mesure];
    return this.barres.reduce((a, b) => (total(b.donnees) >= total(a.donnees) ? b : a));
  }

  placerBulle(x, y) {
    const { bulle } = this;
    const lignes = this.phrases(this.choisi);
    const cle = lignes.join("\n");
    if (bulle.dataset.cle !== cle) {
      bulle.dataset.cle = cle;
      bulle.replaceChildren(...lignes.map((texte, n) => {
        const ligne = document.createElement(n ? "span" : "strong");
        ligne.textContent = texte;
        return ligne;
      }));
    }
    bulle.hidden = false;
    const gauche = borner(x - bulle.offsetWidth / 2, 8, this.l - bulle.offsetWidth - 8);
    const dessus = y - bulle.offsetHeight - 14;
    const haut = dessus > 8 ? dessus : Math.min(y + 28, this.h - bulle.offsetHeight - 8);
    bulle.style.transform = `translate(${Math.round(gauche)}px, ${Math.round(haut)}px)`;
  }

  // --- Dessin ---

  cadrer() {
    const t = this.etat.equipe;
    const mix = (cle) => melanger(CAMERAS.jours[cle], CAMERAS.equipe[cle], t);
    // Un petit tour de caméra accompagne le passage d'une vue à l'autre.
    const lacet = mix("lacet") + this.etat.lacet + Math.sin(Math.PI * t) * 0.7
      + Math.sin(this.horloge * 0.3) * 0.16 * t;
    const tangage = mix("tangage") + this.etat.tangage + (this.l < ETROIT ? 0.4 * t : 0);
    const [cl, sl, ct, st] = [Math.cos(lacet), Math.sin(lacet), Math.cos(tangage), Math.sin(tangage)];
    // Aucune perspective pour les barres : elles doivent rester comparables.
    this.cam = { cl, sl, ct, st, echelle: 1, cx: 0, cy: 0, perspective: 0.045 * t };

    // La scène remplit toujours l'espace entre les commandes et la légende, quel que soit l'angle.
    const bord = this.semaines / 2;
    const coins = [
      [-4.6, 0, bord + 0.9], [4.6, 0, bord + 0.9], [-4.6, 0, -bord - 0.3], [4.6, 0, -bord - 0.3],
      [-3.4, HAUTEUR * 0.7, -bord], [3.4, HAUTEUR * 0.7, -bord],
    ].map((p) => this.projeter(...p));
    const [xs, ys] = [coins.map((p) => p.x), coins.map((p) => p.y)];
    const calendrier = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const cercle = [-RAYON - 2, RAYON + 2, -RAYON * st - 1.1 * ct - 1.2, RAYON * st + 0.9];
    const [gauche, droite, dessus, dessous] = calendrier.map((v, n) => melanger(v, cercle[n], t));
    const espace = this.h - this.haut - this.bas;
    const echelle = Math.min((this.l - 24) / (droite - gauche), espace / (dessous - dessus));
    this.cam.echelle = echelle;
    this.cam.cx = this.l / 2 - ((gauche + droite) / 2) * echelle;
    this.cam.cy = this.haut + espace / 2 - ((dessus + dessous) / 2) * echelle;
  }

  projeter(x, y, z) {
    const c = this.cam;
    const xr = x * c.cl - z * c.sl;
    const zr = x * c.sl + z * c.cl;
    const profondeur = y * c.st + zr * c.ct;
    const k = c.echelle / (1 - profondeur * c.perspective);
    return { x: c.cx + xr * k, y: c.cy - (y * c.ct - zr * c.st) * k, k, profondeur };
  }

  dessiner() {
    if (!this.l) return;
    const { ctx } = this;
    ctx.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    ctx.clearRect(0, 0, this.l, this.h);
    ctx.lineJoin = "round";
    this.police = getComputedStyle(this.cadre).fontFamily;
    this.cadrer();

    const t = this.etat.equipe;
    const jours = borner(1 - t * 2, 0, 1);
    const equipe = borner(t * 2 - 0.7, 0, 1.3);
    if (jours > 0) this.dessinerJours(jours);
    if (equipe > 0) this.dessinerEquipe(equipe);

    const cible = this.choisi?.ecran;
    if (cible) this.placerBulle(cible.x, cible.y - (cible.r ?? 0));
    else this.bulle.hidden = true;
  }

  polygone(points, couleur, contour) {
    const { ctx } = this;
    ctx.beginPath();
    points.forEach((p, n) => (n ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)));
    ctx.closePath();
    ctx.fillStyle = couleur;
    ctx.fill();
    if (contour) {
      ctx.strokeStyle = contour;
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  }

  ecrire(texte, x, y, { couleur = ENCRE_DOUCE, taille = 13, gras = 400, aligne = "center" } = {}) {
    const { ctx } = this;
    ctx.font = `${gras} ${taille}px ${this.police}`;
    ctx.fillStyle = couleur;
    ctx.textAlign = aligne;
    ctx.textBaseline = "middle";
    ctx.fillText(texte, x, y);
  }

  // Un texte sur fond sombre, lisible même devant une autre barre.
  etiquette(texte, x, y) {
    const { ctx } = this;
    ctx.font = `600 15px ${this.police}`;
    const l = ctx.measureText(texte).width + 16;
    ctx.fillStyle = "rgba(6,26,22,.78)";
    ctx.beginPath();
    ctx.roundRect(x - l / 2, y - 13, l, 26, 6);
    ctx.fill();
    this.ecrire(texte, x, y + 1, { couleur: ENCRE, taille: 15, gras: 600 });
  }

  // Les quatre coins d'un rectangle posé à la hauteur y.
  carre(x, y, z, demiX, demiZ = demiX) {
    return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => this.projeter(x + a * demiX, y, z + b * demiZ));
  }

  // Une boîte : le dessus et les côtés tournés vers nous. Renvoie son contour à l'écran.
  boite(x, z, demiX, demiZ, bas, haut, couleur, { alpha = 1, contour, lumiere = 1 } = {}) {
    const { ctx, cam } = this;
    const pied = this.carre(x, bas, z, demiX, demiZ);
    const tete = this.carre(x, haut, z, demiX, demiZ);
    [[0, -1], [1, 0], [0, 1], [-1, 0]].forEach(([nx, nz], n) => {
      if (nx * cam.sl + nz * cam.cl <= 0.001) return; // face cachée
      const suivant = (n + 1) % 4;
      const clarte = 0.62 + 0.3 * borner(0.45 - (nx * cam.cl - nz * cam.sl) * 0.9, 0, 1);
      const face = [pied[n], pied[suivant], tete[suivant], tete[n]];
      const degrade = ctx.createLinearGradient(0, Math.max(face[0].y, face[1].y), 0, Math.min(face[2].y, face[3].y));
      degrade.addColorStop(0, teinte(couleur, clarte * 0.72 * lumiere, alpha));
      degrade.addColorStop(1, teinte(couleur, clarte * 1.08 * lumiere, alpha));
      this.polygone(face, degrade, contour);
    });
    this.polygone(tete, teinte(couleur, 1.16 * lumiere, alpha), contour ?? teinte(couleur, 1.5, alpha * 0.7));
    return enveloppe([...pied, ...tete]);
  }

  dessinerJours(presence) {
    const { ctx } = this;
    const { total, lire } = MESURES[this.mesure];
    const bord = this.semaines / 2;
    const demi = COTE / 2;
    ctx.globalAlpha = presence;
    this.boite(0, 0, 3.75, bord + 0.25, -0.22, 0, SOL, { contour: "rgba(200,235,226,.14)" });

    // Repères au bord du sol : jours devant, début de semaine du côté le plus proche
    JOURS.forEach((nom, n) => {
      const p = this.projeter(n - 3, 0, bord + 0.72);
      this.ecrire(nom, p.x, p.y);
    });
    const cote = this.cam.sl >= 0 ? 1 : -1;
    this.barres.filter((b, n) => n === 0 || b.x === -3).forEach((b) => {
      const p = this.projeter(4 * cote, 0, b.z);
      this.ecrire(dateCourte(b.jour), p.x, p.y, { aligne: cote > 0 ? "left" : "right" });
    });

    for (const b of this.barres) {
      const sol = this.carre(b.x, 0, b.z, demi);
      this.polygone(sol, "rgba(210,240,232,.09)");
      if (b.haut > 0.01) {
        const ombre = this.carre(b.x + b.haut * 0.34, 0, b.z - b.haut * 0.16, demi);
        this.polygone(enveloppe([...sol, ...ombre]), "rgba(4,20,17,.28)");
      }
    }

    // Les barres du fond d'abord : celles de devant les recouvrent.
    const profondeur = (b) => this.projeter(b.x, 0, b.z).profondeur;
    this.ordre = [...this.barres].sort((a, b) => profondeur(a) - profondeur(b));
    for (const b of this.ordre) {
      const choisi = b === this.choisi;
      const plein = b.plein * presence;
      const haut = b.haut * presence;
      if (haut < 0.02) {
        b.contour = this.carre(b.x, 0, b.z, 0.5);
        if (choisi) this.polygone(b.contour, "rgba(210,240,232,.18)");
      } else {
        const lumiere = choisi ? 1.25 : 1 + b.eclat * 0.5;
        const bas = plein > 0.005 ? this.boite(b.x, b.z, demi, demi, 0, plein, PLEIN, { lumiere }) : [];
        const verre = haut - plein > 0.01
          ? this.boite(b.x, b.z, demi, demi, plein, haut, PLEIN, {
            alpha: choisi ? 0.45 : 0.3, contour: "rgba(150,232,219,.75)", lumiere: 1.35,
          })
          : [];
        b.contour = enveloppe([...bas, ...verre]);
      }
      b.ecran = this.projeter(b.x, haut, b.z);
      if (b.eclat > 0.01) this.onde(this.projeter(b.x, 0, b.z), b.eclat, 1.5);
    }

    const record = this.record();
    if (record !== this.choisi && total(record.donnees)) {
      ctx.globalAlpha = presence * borner(record.haut / HAUTEUR, 0, 1);
      this.etiquette(lire(total(record.donnees)), record.ecran.x, record.ecran.y - 30);
    }
    ctx.globalAlpha = 1;
  }

  // Un cercle qui s'élargit au sol : une donnée vient de changer.
  onde(p, eclat, rayon) {
    const { ctx } = this;
    const r = p.k * rayon * (1 - eclat * 0.75);
    ctx.save();
    ctx.globalAlpha *= eclat;
    ctx.strokeStyle = ENCRE;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.ellipse(p.x, p.y, r, r * this.cam.st, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
  }

  dessinerEquipe(apparition) {
    const { ctx, cam } = this;
    const present = (n) => entrer(borner(apparition - Math.max(0, n.rang) * 0.045, 0, 1));
    const altitude = (n) => melanger(-0.5, n.id === CENTRE ? 1.15 : 0.8, present(n));

    ctx.globalAlpha = borner(apparition, 0, 1);
    for (const [rayon, trait] of [[RAYON + 0.75, 0.1], [RAYON, 0.24], [1.2, 0.14]]) {
      const cercle = Array.from({ length: 72 }, (_, n) => {
        const a = (n / 72) * Math.PI * 2;
        return this.projeter(Math.cos(a) * rayon, 0, Math.sin(a) * rayon);
      });
      this.polygone(cercle, "rgba(120,200,184,.05)", `rgba(200,235,226,${trait})`);
    }

    // Une ombre et un fil jusqu'au sol donnent la hauteur de chaque agent.
    for (const n of this.noeuds) {
      const p = this.projeter(n.x, 0, n.z);
      const q = this.projeter(n.x, altitude(n), n.z);
      const r = p.k * 0.3;
      ctx.globalAlpha = present(n);
      ctx.fillStyle = "rgba(4,20,17,.38)";
      ctx.beginPath();
      ctx.ellipse(p.x, p.y, r, r * cam.st, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "rgba(200,235,226,.22)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(p.x, p.y);
      ctx.lineTo(q.x, q.y);
      ctx.stroke();
      if (n.eclat > 0.01) this.onde(p, n.eclat, 1.4);
    }

    for (const lien of this.liens) this.dessinerLien(lien, altitude, present);

    const profondeur = (n) => this.projeter(n.x, 0, n.z).profondeur;
    const ordre = [...this.noeuds].sort((a, b) => profondeur(a) - profondeur(b));
    for (const n of ordre) this.dessinerNoeud(n, altitude(n), present(n));
    ctx.globalAlpha = 1;
  }

  dessinerLien({ de, vers, points }, altitude, present) {
    const { ctx } = this;
    const a = [de.x, altitude(de), de.z];
    const b = [vers.x, altitude(vers), vers.z];
    const sommet = Math.max(a[1], b[1]) + 0.35 + Math.hypot(a[0] - b[0], a[2] - b[2]) * 0.3;
    const milieu = [(a[0] + b[0]) / 2, sommet, (a[2] + b[2]) / 2];
    const sur = (t) => this.projeter(...[0, 1, 2].map((i) =>
      (1 - t) ** 2 * a[i] + 2 * t * (1 - t) * milieu[i] + t * t * b[i]));
    const couleur = VETO.has(de.id) ? CONTROLE : PLEIN;

    const visible = Math.min(present(de), present(vers));
    ctx.globalAlpha = visible;
    ctx.beginPath();
    for (let n = 0; n <= 28; n += 1) {
      const p = sur((n / 28) * visible); // l'arc se trace pendant l'arrivée
      if (n) ctx.lineTo(p.x, p.y);
      else ctx.moveTo(p.x, p.y);
    }
    ctx.strokeStyle = teinte(couleur, 1.15, 0.5);
    ctx.lineWidth = 1.5;
    ctx.stroke();

    for (let n = 0; n < points; n += 1) {
      const t = (n / points + de.rang * 0.13 + this.horloge * 0.2) % 1;
      if (t > visible) continue;
      for (let trace = 3; trace >= 0; trace -= 1) {
        const p = sur(Math.max(0, t - trace * 0.014));
        ctx.globalAlpha = visible * Math.sin(Math.PI * t) ** 0.4 * (1 - trace * 0.24);
        ctx.fillStyle = teinte(couleur, 1.5);
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.k * 0.055 * (1 - trace * 0.16), 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  dessinerNoeud(n, y, present) {
    const { ctx } = this;
    const centre = n.id === CENTRE;
    const p = this.projeter(n.x, y, n.z);
    const r = p.k * (centre ? 0.5 : 0.34) * melanger(0.7, 1, present);
    n.ecran = { x: p.x, y: p.y, r };
    let couleur = VETO.has(n.id) ? CONTROLE : PLEIN;
    if (!n.actions) couleur = MUET;
    const k = n === this.choisi ? 1.2 : 1 + n.eclat * 0.35;
    const lumiere = ctx.createRadialGradient(p.x - r * 0.35, p.y - r * 0.42, r * 0.08, p.x, p.y, r);
    lumiere.addColorStop(0, teinte(melangerCouleurs(couleur, 0.55), k));
    lumiere.addColorStop(0.45, teinte(couleur, 1.05 * k));
    lumiere.addColorStop(1, teinte(couleur, 0.5 * k));
    ctx.globalAlpha = present;
    ctx.fillStyle = lumiere;
    ctx.beginPath();
    ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
    ctx.fill();

    // Le nom se place vers l'extérieur du cercle, juste assez loin pour ne pas toucher l'agent.
    const milieu = this.projeter(0, y, 0);
    const angle = Math.atan2(p.y - milieu.y, p.x - milieu.x);
    const [ux, uy] = [Math.cos(angle), Math.sin(angle)];
    const etroit = this.l < ETROIT;
    const taille = etroit ? 13 : 15;
    ctx.font = `600 ${taille}px ${this.police}`;
    const demi = Math.max(ctx.measureText(n.nom).width, etroit ? 0 : ctx.measureText(n.role).width * 0.9) / 2;
    const ecart = Math.min((r + demi + 8) / Math.abs(ux), (r + 24) / Math.abs(uy));
    const dessous = centre || etroit;
    const tx = borner(dessous ? p.x : p.x + ux * ecart, demi + 8, this.l - demi - 8);
    const ty = dessous ? p.y + r + (etroit ? 16 : 26) : p.y + uy * ecart;
    if (centre && !etroit) {
      ctx.fillStyle = "rgba(6,26,22,.6)";
      ctx.beginPath();
      ctx.roundRect(tx - demi - 10, ty - 20, demi * 2 + 20, 42, 8);
      ctx.fill();
    }
    // Le rôle officiel tient à côté du nom seulement sur un grand écran. L'infobulle le donne toujours.
    const actions = n.actions ? compter(n.actions, "action") : "aucune action";
    const lignes = n.role && !etroit ? [n.role, actions] : [actions];
    const haut = lignes.length > 1 && uy < 0 && !dessous ? ty - 18 : ty;
    this.ecrire(n.nom, tx, haut - 8, { couleur: ENCRE, taille, gras: 600 });
    lignes.forEach((texte, k) => this.ecrire(texte, tx, haut + 10 + 18 * k));
  }
}

// --- Géométrie à plat ---

// Contour extérieur d'un ensemble de points (parcours d'Andrew).
function enveloppe(points) {
  const tries = [...points].sort((a, b) => a.x - b.x || a.y - b.y);
  const tourne = (o, a, b) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
  const moitie = (liste) => {
    const suite = [];
    for (const p of liste) {
      while (suite.length > 1 && tourne(suite.at(-2), suite.at(-1), p) <= 0) suite.pop();
      suite.push(p);
    }
    return suite.slice(0, -1);
  };
  return [...moitie(tries), ...moitie(tries.reverse())];
}

function contient(contour, x, y) {
  let dedans = false;
  for (let i = 0, j = contour.length - 1; i < contour.length; j = i, i += 1) {
    const a = contour[i];
    const b = contour[j];
    if (a.y > y !== b.y > y && x < ((b.x - a.x) * (y - a.y)) / (b.y - a.y) + a.x) dedans = !dedans;
  }
  return dedans;
}
