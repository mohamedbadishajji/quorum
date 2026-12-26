// Le cercle des agents et la caméra que le défilement déplace. Commun à l'accueil et aux
// pages de compte. Collé après `monde.js` et `lettres.js` par `core/decor/__init__.py`.

const RAYON = 4.6; // distance entre un agent et l'orchestrateur
const TAILLE = 0.72;
const ORDRE = [
  "sales", "customer_intelligence", "security", "humain", "payment", "financial_analyst", "strategy",
];
const PAS = (Math.PI * 2) / ORDRE.length;
const ETROIT = 900; // comme dans `accueil.css` et `portail.css`

const autour = (angle, rayon, y) => [Math.sin(angle) * rayon, y, Math.cos(angle) * rayon];
const place = (n) => autour(n * PAS, RAYON, TAILLE);

// Vue rapprochée de l'agent `k`, posé à droite de l'écran, ou en haut sur un téléphone.
function devantAgent(k, { etroit, format }) {
  const [x, , z] = place(k);
  const camera = k * PAS + 0.75;
  const vers = (a, d, y) => [x + Math.sin(a) * d, y, z + Math.cos(a) * d];
  return {
    oeil: vers(camera, 3.7, 1.42), cible: [x, 0.74, z], focale: etroit ? 1.35 : 2.35,
    decalage: etroit ? [0, 0.4] : [0.34 * format, 0.02], message: vers(camera - 0.62, 1.5, 0.2), puissance: 1.25,
  };
}

// Chaque bille tourne sa gravure vers la caméra. La première est l'orchestrateur.
const regards = (oeil) => [Math.atan2(oeil[0], oeil[2]) + 0.35, ...ORDRE.map((_, k) => {
  const [x, , z] = place(k);
  return Math.atan2(oeil[0] - x, oeil[2] - z);
})];

class Voyage {
  // Une classe fille donne `trouver()`, les hauteurs où la caméra s'arrête, `vue(n)`, ce
  // qu'elle y regarde, et `composer(maintenant, ecart)`, la scène du moment.
  constructor(canvas) {
    this.canvas = canvas;
    this.defileur = document.querySelector('[data-testid="stMain"]');
    this.fin = new AbortController();
    this.but = 0; // place dans le voyage, de 0 au nombre d'arrêts
    this.ici = 0;
    this.souris = { x: 0, y: 0, vx: 0, vy: 0 };
  }

  partir(zone) {
    this.atelier = new Atelier(this.canvas, (t, ecart) => this.composer(t, ecart));
    const options = { signal: this.fin.signal, passive: true };
    this.defileur.addEventListener("scroll", () => this.situer(), options);
    zone.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse" || calme()) return;
      const cadre = this.canvas.getBoundingClientRect();
      this.souris.vx = ((e.clientX - cadre.left) / cadre.width - 0.5) * 2;
      this.souris.vy = ((e.clientY - cadre.top) / cadre.height - 0.5) * 2;
      this.atelier.demander();
    }, options);
    this.taille = new ResizeObserver(() => this.mesurer());
    this.mesurer();
    this.ici = this.but; // retour sur la page au milieu du voyage : pas de traversée
  }

  // Hauteur du centre d'un élément dans la page, quel que soit le défilement.
  hauteur(element) {
    const cadre = element.getBoundingClientRect();
    return cadre.top + cadre.height / 2 - this.defileur.getBoundingClientRect().top + this.defileur.scrollTop;
  }

  mesurer() {
    if (!this.atelier) return;
    this.centres = this.trouver();
    this.format = this.canvas.clientWidth / this.canvas.clientHeight;
    this.etroit = innerWidth <= ETROIT;
    this.vues = this.centres.map((_, n) => {
      const vue = this.vue(n);
      return { ...vue, lacets: regards(vue.oeil) };
    });
    this.situer();
  }

  situer() {
    const milieu = this.defileur.scrollTop + this.canvas.clientHeight / 2;
    const suivant = this.centres.findIndex((c) => c > milieu);
    if (suivant === -1) this.but = this.centres.length - 1;
    else if (suivant === 0) this.but = 0;
    else this.but = suivant - 1 + (milieu - this.centres[suivant - 1]) / (this.centres[suivant] - this.centres[suivant - 1]);
    this.atelier.demander();
  }

  // Fait avancer la caméra et la souris vers leur but, puis mélange les deux vues voisines.
  avancer(ecart) {
    const suivi = calme() ? 1 : 1 - Math.exp(-ecart / 130);
    this.ici += (this.but - this.ici) * suivi;
    if (Math.abs(this.but - this.ici) < 0.0008) this.ici = this.but;
    const s = this.souris;
    s.x += (s.vx - s.x) * suivi;
    s.y += (s.vy - s.y) * suivi;

    const n = Math.max(0, Math.min(Math.floor(this.ici), this.vues.length - 2));
    const reste = this.ici - n;
    const t = deplacer(borner((reste - 0.12) / 0.76)); // la caméra s'arrête devant chaque agent
    const a = this.vues[n];
    const b = this.vues[n + 1] ?? a;
    const mix = (cle) => melanger(a[cle], b[cle], t);
    const oeil = mix("oeil");
    const cote = unitaire(croiser(moins(mix("cible"), oeil), [0, 1, 0]));
    const ampleur = this.etroit ? 0 : 0.55;
    return {
      n, reste, mix, cote, suivi,
      oeil: [oeil[0] + cote[0] * s.x * ampleur, oeil[1] - s.y * ampleur * 0.45, oeil[2] + cote[2] * s.x * ampleur],
      lacets: a.lacets.map((l, k) => l + Math.atan2(Math.sin(b.lacets[k] - l), Math.cos(b.lacets[k] - l)) * t),
      bouge: this.ici !== this.but || Math.hypot(s.vx - s.x, s.vy - s.y) > 0.002,
    };
  }

  arreter() {
    this.fin.abort();
    this.taille?.disconnect();
    this.atelier?.arreter();
  }
}
