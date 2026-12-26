// Pages de compte : la scène réagit au formulaire, puis le défilement déplace la caméra.
// Collé à la suite de `monde.js`, `lettres.js` et `cercle.js` par `core/decor/__init__.py`.
//
// Ce script voit les champs du formulaire. Il n'envoie rien, ne garde rien, et il compte
// seulement les caractères du mot de passe et du code de secours.

const PORTAILS = new WeakMap();
const ARRIVEE_MS = 1700;
const REFUS_MS = 1100;
const ENVOI_MS = 380;
const GARDE = ORDRE.indexOf("security");
const REFUS = [1, 0.36, 0.06]; // couleur de la lumière quand Aegis dit non

export default function ({ data, parentElement }) {
  let portail = PORTAILS.get(parentElement);
  if (portail?.scene !== data.scene) {
    portail?.arreter();
    portail = new { porte: Porte, quorum: Quorum, coffre: Coffre }[data.scene](parentElement, data);
    PORTAILS.set(parentElement, portail);
  }
  portail.actualiser(data);
  return () => {
    portail.arreter();
    PORTAILS.delete(parentElement);
  };
}

class Portail extends Voyage {
  constructor(parent, { scene, titre, resume, visites, refus }) {
    super(parent.querySelector("canvas"));
    this.scene = scene;
    this.visites = visites;
    this.refus = refus;
    this.racine = parent.querySelector(".portail");
    this.etat = this.racine.querySelector(".etat");
    this.saisie = { champ: null, nom: 0, nomJuste: false, secret: 0, code: 0 };
    this.suivis = {}; // valeurs qui rejoignent leur but en douceur
    this.debut = calme() ? -Infinity : performance.now() + 100;
    this.racine.querySelector(".resume").textContent = resume;
    const lettres = new Titre(this.racine.querySelector("h1"), titre);
    suivreLaSouris(() => [lettres], this.fin.signal);
    this.ecouter();
    try {
      this.partir(document);
    } catch (erreur) {
      console.warn("Décor 3D indisponible :", erreur.message); // le formulaire reste utilisable
      this.racine.classList.add("sans-decor");
      return;
    }
    this.taille.observe(this.canvas);
    this.taille.observe(document.querySelector('[data-testid="stMainBlockContainer"]'));
  }

  // --- Formulaire ---

  ecouter() {
    const options = { signal: this.fin.signal, passive: true };
    const estUnChamp = (e) => e.target.matches?.(".st-key-ecran_compte input");
    document.addEventListener("focusin", (e) => estUnChamp(e) && this.lire(e.target), options);
    document.addEventListener("focusout", (e) => estUnChamp(e) && this.lire(null), options);
    document.addEventListener("input", (e) => {
      if (!estUnChamp(e)) return;
      this.lire(e.target);
      this.saut = performance.now();
    }, options);
    document.addEventListener("click", (e) => {
      if (e.target.closest?.('.st-key-ecran_compte [data-testid="stFormSubmitButton"] button')) this.envoyer();
    }, options);
    document.addEventListener("keydown", (e) => e.key === "Enter" && estUnChamp(e) && this.envoyer(), options);
  }

  lire(actif) {
    const champ = (type) => document.querySelector(`.st-key-ecran_compte input[autocomplete$="${type}"]`);
    const [nom, secret, code] = [champ("username"), champ("password"), champ("off")];
    if (!nom || !secret) return;
    const pseudonyme = nom.value.normalize("NFC").trim();
    this.saisie = {
      champ: { username: "nom", off: "code" }[actif?.autocomplete] ?? (actif === secret ? "secret" : null),
      nom: pseudonyme.length,
      nomJuste: Boolean(this.motif?.test(pseudonyme)),
      secret: secret.value.length,
      code: code ? code.value.replace(/[^0-9a-z]/gi, "").length : 0,
    };
    this.envoi = undefined;
    this.noter();
    this.atelier?.demander();
  }

  noter() {}

  envoyer() {
    this.envoi = performance.now();
    this.atelier?.demander();
  }

  actualiser({ refus, regles, ouvert }) {
    this.ouvert = ouvert;
    this.crans = regles?.code;
    if (regles?.pseudonyme) {
      this.motif = new RegExp(`^(?:${regles.pseudonyme})$`);
      this.minimum = regles.minimum;
    }
    if (refus > this.refus) {
      this.non = performance.now();
      this.envoi = undefined;
    }
    this.refus = refus;
    this.lire(document.activeElement); // le navigateur a pu remplir les champs seul
    this.mesurer();
  }

  // --- Voyage : le formulaire, les clients fictifs, puis un agent par carte ---

  trouver() {
    const h = this.canvas.clientHeight;
    this.arrets = [{ type: "formulaire" }];
    const centres = [h / 2];
    const demo = document.querySelector(".st-key-ecran_demo");
    if (demo) {
      this.arrets.push({ type: "demo" });
      // Son enveloppe : la section elle-même reste fixe pendant une partie du défilement.
      centres.push(Math.max(h / 2 + 1, this.hauteur(demo.parentElement)));
    }
    const pile = document.querySelector(".st-key-pile");
    if (pile?.offsetHeight > this.visites.length * h) {
      // Chaque carte de `pile.css` occupe exactement un écran, sous le titre de la pile.
      const bas = this.hauteur(pile) + pile.offsetHeight / 2;
      const titre = pile.offsetHeight - this.visites.length * h;
      this.arrets.push({ type: "titre" });
      centres.push(bas - pile.offsetHeight + titre / 2);
      this.visites.forEach((agent, k) => {
        this.arrets.push({ type: "agent", k: ORDRE.indexOf(agent) });
        centres.push(bas - (this.visites.length - k - 0.5) * h);
      });
    }
    return centres;
  }

  vue(n) {
    const { etroit, format } = this;
    const { type, k } = this.arrets[n];
    if (type === "agent") return devantAgent(k, this);
    if (type === "formulaire") return this.accueillir();
    if (type === "demo") {
      return {
        oeil: [2.4, 8.2, 13], cible: [0, 0.2, 0], focale: etroit ? 1.3 : 1.75,
        decalage: etroit ? [0, -0.25] : [0.42 * format, 0.46], message: [0, 3.2, 0], puissance: 4,
      };
    }
    return {
      oeil: [0.6, 15.5, 7.5], cible: [0, 0, 0], focale: etroit ? 1.2 : 2.3,
      decalage: etroit ? [0, 0.45] : [0.34 * format, 0], message: [0, 3.6, 0], puissance: 4.5,
    };
  }

  // Rapproche une valeur de son but. Renvoie la valeur du moment.
  suivre(nom, but, ecart, lenteur = 140) {
    const avant = this.suivis[nom] ?? but;
    let v = calme() ? but : melanger(avant, but, 1 - Math.exp(-ecart / lenteur));
    const reste = Array.isArray(but) ? Math.hypot(...moins(but, v)) : Math.abs(but - v);
    if (reste < 0.002) v = but;
    else this.remue = true;
    this.suivis[nom] = v;
    return v;
  }

  // Part de 1 et retombe à 0 en `duree` ms après `instant`.
  impulsion(instant, duree, maintenant) {
    if (instant === undefined || calme()) return 0;
    const t = (maintenant - instant) / duree;
    if (t >= 1) return 0;
    this.remue = true;
    return 1 - Math.max(0, t);
  }

  composer(maintenant, ecart) {
    this.remue = false;
    const v = this.avancer(ecart);
    const arrivee = borner((maintenant - this.debut) / ARRIVEE_MS);
    const pres = deplacer(borner(1 - this.ici * 1.7)); // 1 devant le formulaire, 0 plus bas
    const visite = this.arrets[Math.round(this.ici)];
    const vu = borner(1.25 - Math.abs(this.ici - Math.round(this.ici)) * 2.6);
    const scene = {
      billes: [[0, 1.05, 0, 1.05], ...ORDRE.map((_, k) => [...place(k), TAILLE])],
      matieres: this.matieres ??= [matiere("orchestrateur"), ...ORDRE.map(matiere)],
      eclats: [0, ...ORDRE.map((_, k) => (visite.type === "agent" && visite.k === k ? vu : 0))],
      lacets: v.lacets,
      message: v.mix("message"),
      puissance: v.mix("puissance"),
      oeil: v.oeil,
      cible: v.mix("cible"),
      focale: v.mix("focale") * (0.86 + 0.14 * entrer(arrivee)),
      decalage: v.mix("decalage"),
      anneau: RAYON,
    };
    this.jouer(scene, { maintenant, ecart, arrivee, pres, cote: v.cote });
    scene.tours = scene.lacets.map((l, k) => [Math.cos(l), Math.sin(l), scene.eclats[k]]);
    scene.bouge = v.bouge || arrivee < 1 || this.remue;
    this.annoncer(scene, pres * borner(arrivee * 4 - 3));
    return scene;
  }

  // Une courte phrase posée dans la scène.
  annoncer(scene, force) {
    const { texte, point } = this.legende(scene);
    if (this.etat.textContent !== texte) this.etat.textContent = texte;
    this.etat.style.opacity = force;
    if (!force) return;
    const p = Monde.projeter(scene, point, this.format);
    const x = borner(p.x * this.canvas.clientWidth - this.etat.offsetWidth / 2, 12, this.canvas.clientWidth - this.etat.offsetWidth - 12);
    this.etat.style.transform = `translate(${x.toFixed(1)}px, ${(p.y * this.canvas.clientHeight).toFixed(1)}px)`;
  }
}

// --- Connexion : Aegis garde l'entrée ---

class Porte extends Portail {
  accueillir() {
    const { etroit, format } = this;
    const [x, , z] = place(GARDE);
    const camera = GARDE * PAS + 0.34;
    return {
      oeil: [x + Math.sin(camera) * 5, 1.75, z + Math.cos(camera) * 5], cible: [x, 0.95, z], focale: etroit ? 1.02 : 2.5,
      decalage: etroit ? [0, 0.61] : [0.36 * format, -0.06], message: [x, 0.4, z], puissance: 1.5,
    };
  }

  jouer(scene, { maintenant, ecart, arrivee, pres, cote }) {
    const { champ, nom, secret } = this.saisie;
    const non = this.impulsion(this.non, REFUS_MS, maintenant);
    const attend = this.envoi !== undefined && maintenant - this.envoi < 4000;

    // Aegis ne regarde pas le mot de passe. Il se retourne quand la personne envoie sa demande.
    const dos = this.suivre("dos", champ === "secret" && !attend && !non ? 1 : 0, ecart, 170);
    // La lumière est la personne : elle avance à chaque caractère, puis entre dans la serrure.
    const ecrit = champ === "secret" ? secret : nom;
    const pas = this.suivre("pas", champ ? -0.85 + Math.min(1, ecrit / 14) * 1.7 : -1.05, ecart, 110);
    const cle = this.suivre("cle", attend ? 1 : 0, ecart, ENVOI_MS / 3);
    const saut = Math.sin(Math.PI * this.impulsion(this.saut, 260, maintenant)) * 0.16;

    const [x, , z] = place(GARDE);
    const taille = melanger(TAILLE, 1, pres);
    const face = unitaire([scene.oeil[0] - x, 0, scene.oeil[2] - z]);
    const devant = (loin, lateral, y) => [x + face[0] * loin + cote[0] * lateral, y, z + face[2] * loin + cote[2] * lateral];
    const lueur = melanger(devant(1.75, pas, 0.42 + saut), devant(taille * 0.99, 0, taille * 1.1), cle);
    const venue = entrer(borner(arrivee * 2 - 1));

    scene.billes[GARDE + 1] = [x, taille + (1 - entrer(arrivee)) * 6 * pres, z, taille];
    scene.lacets[GARDE + 1] += pres * (Math.PI * dos + (champ === "nom" ? pas : 0) * 0.32 + Math.sin((1 - non) * 26) * 0.42 * non * non);
    scene.eclats[GARDE + 1] = Math.max(scene.eclats[GARDE + 1], pres * (0.45 * (1 - dos) + cle * 0.9 + non * 1.4));
    scene.message = melanger(scene.message, lueur, pres);
    scene.puissance *= melanger(1, venue * (1 + cle * 0.5), pres);
    scene.teinte = melanger(LUMIERE, REFUS, borner(non * 2) * pres);
    if (attend) this.remue = true;
  }

  legende(scene) {
    const { champ } = this.saisie;
    const [x, y, z, r] = scene.billes[GARDE + 1];
    const refuse = this.non !== undefined && performance.now() - this.non < 4000 && champ !== "nom";
    const texte = this.envoi !== undefined ? "Aegis vérifie" : refuse ? "Aegis a dit non" : champ === "secret" ? "Aegis ne regarde pas" : "Aegis garde l'entrée";
    return { texte, point: [x, y - r * (this.etroit ? 1.14 : 1.42), z] };
  }
}

// --- Inscription : chaque champ rempli fait grandir des agents, jusqu'au quorum ---

const GRAINE = 0.17; // rayon d'un agent qui n'est pas encore entré

class Quorum extends Portail {
  accueillir() {
    const { etroit, format } = this;
    return {
      oeil: etroit ? [6.2, 6.4, 10.4] : [5.2, 4.8, 10.6], cible: [0, 0.6, 0], focale: etroit ? 1.05 : 2.05 * Math.min(1, format / 1.6),
      decalage: etroit ? [0, 0.62] : [0.36 * format, -0.1], message: [0.6, 0.5, 2.5], puissance: 2.2,
    };
  }

  // Trois agents pour le pseudonyme, quatre pour le mot de passe.
  compter() {
    const { nom, nomJuste, secret } = this.saisie;
    const debut = nomJuste ? 3 : Math.min(2, nom);
    return debut + Math.floor(4 * Math.min(1, secret / this.minimum));
  }

  noter() {
    const { nomJuste, secret } = this.saisie;
    const cocher = (cle, tenue) => document.querySelector(`.st-key-${cle}`)?.toggleAttribute("data-tenue", tenue);
    cocher("regle_nom", nomJuste);
    cocher("regle_secret", secret >= this.minimum);
  }

  jouer(scene, { ecart, arrivee, pres }) {
    const entres = this.compter();
    const complet = entres === ORDRE.length;
    const tout = 1 - pres; // plus bas dans la page, l'équipe est toujours au complet
    ORDRE.forEach((_, k) => {
      const dedans = this.suivre(`agent${k}`, k < entres ? 1 : 0, ecart, 210);
      const present = Math.max(dedans, tout);
      // Un léger dépassement : la bille gonfle, puis se pose.
      const r = melanger(GRAINE, TAILLE, present + Math.sin(present * Math.PI) * 0.16);
      const [x, , z] = place(k);
      const chute = (1 - entrer(borner(arrivee * 1.7 - 0.08 * k))) * 7;
      scene.billes[k + 1] = [x, r + chute, z, r];
      scene.lacets[k + 1] += (1 - present) * 7;
      scene.eclats[k + 1] = Math.max(scene.eclats[k + 1], pres * dedans * (complet ? 0.9 : 0.35));
    });
    scene.billes[0][1] += (1 - entrer(arrivee)) * 7;
    // La lumière va chercher l'agent suivant. À sept, elle monte et éclaire tout le monde.
    const suivant = complet ? [0, 3.3, 0] : autour(entres * PAS, 3.1, 0.42);
    const lueur = this.suivre("lueur", suivant, ecart, 190);
    scene.message = melanger(scene.message, lueur, pres);
    scene.puissance = melanger(scene.puissance, this.suivre("force", complet ? 5 : 1.9, ecart, 260), pres);
    scene.anneau = melanger(RAYON, 1.75 + (RAYON - 1.75) * this.suivre("chemin", entres / ORDRE.length, ecart, 210), pres);
  }

  legende(scene) {
    const entres = this.compter();
    const texte = entres === ORDRE.length ? "Quorum réuni" : `${entres} agent${entres > 1 ? "s" : ""} sur ${ORDRE.length}`;
    const [x, , z] = unitaire([scene.oeil[0], 0, scene.oeil[2]]);
    return { texte, point: [x * 1.55, 0, z * 1.55] };
  }
}

// --- Mot de passe oublié : le cercle des agents est le cadran d'un coffre ---

const CRAN = PAS / 2;

class Coffre extends Portail {
  accueillir() {
    const { etroit, format } = this;
    return {
      oeil: etroit ? [0, 7.6, 12.4] : [0, 6.9, 11.2], cible: [0, 0.2, 0], focale: etroit ? 0.98 : 1.95 * Math.min(1, format / 1.6),
      decalage: etroit ? [0, 0.68] : [0.36 * format, -0.06], message: [0, 0.5, 2.6], puissance: 2,
    };
  }

  // Quatre crans à droite, quatre à gauche. Après 16 crans, chacun est revenu à sa place.
  cadran() {
    const crans = this.ouvert ? this.crans : Math.min(this.crans, this.saisie.code);
    let angle = 0;
    for (let n = 0; n < crans; n++) angle += Math.floor(n / 4) % 2 ? -CRAN : CRAN;
    return { crans, angle, complet: crans === this.crans };
  }

  jouer(scene, { maintenant, ecart, arrivee, pres }) {
    const { angle, complet } = this.cadran();
    const non = this.ouvert ? 0 : this.impulsion(this.non, REFUS_MS, maintenant);
    const attend = !this.ouvert && this.envoi !== undefined && maintenant - this.envoi < 4000;
    const tour = this.suivre("tour", angle, ecart, 120) + Math.sin((1 - non) * 26) * 0.2 * non * non;
    const dos = this.suivre("dos", this.saisie.champ === "secret" && !attend && !non && !this.ouvert ? 1 : 0, ecart, 190);
    const pret = this.suivre("pret", complet ? 1 : 0, ecart, 260);
    const ouvre = this.suivre("ouvre", this.ouvert ? 1 : 0, ecart, 420);
    const saut = Math.sin(Math.PI * this.impulsion(this.saut, 240, maintenant));

    ORDRE.forEach((_, k) => {
      const [x, , z] = autour(k * PAS + tour * pres, RAYON, 0);
      const chute = (1 - entrer(borner(arrivee * 1.7 - 0.08 * k))) * 7 * pres;
      scene.billes[k + 1] = [x, TAILLE + chute, z, TAILLE];
      // Chacun suit la caméra pendant que le cadran tourne, et se retourne pour le mot de passe.
      const regard = Math.atan2(scene.oeil[0] - x, scene.oeil[2] - z) - scene.lacets[k + 1];
      scene.lacets[k + 1] += (Math.atan2(Math.sin(regard), Math.cos(regard)) + Math.PI * dos) * pres;
      scene.eclats[k + 1] = Math.max(scene.eclats[k + 1], pres * (0.55 * pret * (1 - dos) + 0.4 * ouvre + non * 0.8));
    });
    // La lumière est le repère du cadran. Quand le code est juste, elle sort du centre.
    const centre = 1.05 + (1 - entrer(arrivee)) * 7 * pres;
    scene.billes[0] = [0, centre, 0, 1.05];
    scene.eclats[0] = pres * ouvre * 0.9;
    const repere = melanger([0, 0.5 + saut * 0.25, 2.75], [0, 3.4, 0.4], ouvre);
    scene.message = melanger(scene.message, repere, pres);
    scene.puissance = melanger(scene.puissance, 1.7 + saut * 0.9 + pret * 1.1 + ouvre * 2.4, pres);
    scene.teinte = melanger(LUMIERE, REFUS, borner(non * 2) * pres);
    if (attend) this.remue = true;
  }

  legende(scene) {
    const { crans, complet } = this.cadran();
    const refuse = this.non !== undefined && performance.now() - this.non < 4000 && this.saisie.champ !== "code";
    const texte = this.ouvert ? "Compte rouvert" : this.envoi !== undefined ? "Aegis vérifie" : refuse ? "Aegis a dit non"
      : this.saisie.champ === "secret" ? "Personne ne regarde" : complet ? "Combinaison complète" : `Cran ${crans} sur ${this.crans}`;
    const [x, , z] = unitaire([scene.oeil[0], 0, scene.oeil[2]]);
    const loin = this.etroit ? RAYON : 6; // sur un téléphone, le titre commence juste dessous
    return { texte, point: [x * loin, 0, z * loin] };
  }
}
