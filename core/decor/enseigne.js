// Titre de page : ses lettres animées, et à droite les agents qui travaillent sur la page.
// Collé à la suite de `monde.js` et `lettres.js` par `core/decor/__init__.py`.

const ENSEIGNES = new WeakMap();

export default function ({ data, parentElement }) {
  const cle = JSON.stringify(data);
  const arreter = () => {
    ENSEIGNES.get(parentElement)?.arreter();
    ENSEIGNES.delete(parentElement);
  };
  // La page se relance à chaque clic : son titre ne se rejoue que s'il a changé.
  if (ENSEIGNES.get(parentElement)?.cle !== cle) {
    arreter();
    ENSEIGNES.set(parentElement, { cle, ...montrer(parentElement, data) });
  }
  return arreter;
}

function montrer(parent, { titre, resume, agents }) {
  const fin = new AbortController();
  const lettres = new Titre(parent.querySelector("h1"), titre);
  parent.querySelector("p").textContent = resume;
  suivreLaSouris(() => [lettres], fin.signal);
  let billes;
  try {
    billes = new Enseigne(parent.querySelector("canvas"), agents);
  } catch (erreur) {
    console.warn("Décor 3D indisponible :", erreur.message); // le titre reste lisible
  }
  return {
    arreter() {
      fin.abort();
      billes?.arreter();
    },
  };
}

class Enseigne {
  constructor(canvas, agents) {
    this.canvas = canvas;
    this.agents = agents;
    this.debut = calme() ? -Infinity : performance.now() + 80;
    this.angle = { x: 0, y: 0, vx: 0, vy: 0 };
    this.atelier = new Atelier(canvas, (t, ecart) => this.composer(t, ecart));
    this.fin = new AbortController();
    window.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse" || calme()) return;
      const cadre = canvas.getBoundingClientRect();
      this.angle.vx = borner((e.clientX - cadre.left) / cadre.width - 0.8, -0.8, 0.4);
      this.angle.vy = borner((e.clientY - cadre.top) / innerHeight, 0, 1);
      this.atelier.demander();
    }, { signal: this.fin.signal, passive: true });
  }

  // Les billes roulent depuis la droite, puis regardent la souris.
  composer(maintenant, ecart) {
    const suivi = calme() ? 1 : 1 - Math.exp(-ecart / 160);
    const a = this.angle;
    a.x += (a.vx - a.x) * suivi;
    a.y += (a.vy - a.y) * suivi;
    const arrivee = borner((maintenant - this.debut) / 1300);
    const format = this.canvas.clientWidth / this.canvas.clientHeight;
    const billes = [];
    const tours = [];
    this.agents.forEach((_, n) => {
      const t = entrer(borner(arrivee * 1.25 - n * 0.12));
      const rayon = n ? 0.62 : 0.95;
      const x = (n ? -1.95 * n : 0) + (1 - t) * 9;
      billes.push([x, rayon, n ? 0.75 : 0, rayon]);
      const lacet = 0.25 + a.x * 0.9 + ((1 - t) * 9) / rayon;
      tours.push([Math.cos(lacet), Math.sin(lacet), 0.55 * t]);
    });
    while (billes.length < NOMBRE) {
      billes.push(NOYEES);
      tours.push([1, 0, 0]);
    }
    return {
      billes,
      tours,
      matieres: this.matieres ??= Array.from({ length: NOMBRE }, (_, n) => matiere(this.agents[n] ?? "sales")),
      message: [-1.3 * this.agents.length + 0.2 + a.x * 0.8, 0.42, 1.5],
      puissance: 1.5 * entrer(borner(arrivee * 2 - 1)),
      oeil: [0.6, 1.75, 7.2],
      cible: [0, 0.82, 0],
      focale: 5.4,
      decalage: [Math.max(0, format - 1.7), 0.05],
      anneau: 0,
      bouge: arrivee < 1 || Math.hypot(a.vx - a.x, a.vy - a.y) > 0.003,
    };
  }

  arreter() {
    this.fin.abort();
    this.atelier.arreter();
  }
}
