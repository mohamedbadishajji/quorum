// Badge d'accès suspendu : il se balance en arrivant, puis s'incline vers la souris.
// Son hologramme est la signature du compte : des anneaux tirés du pseudonyme, toujours les mêmes.

const BADGES = new WeakMap();

export default function ({ data, parentElement }) {
  BADGES.get(parentElement)?.abort();
  const fin = new AbortController();
  BADGES.set(parentElement, fin);
  const un = (selecteur) => parentElement.querySelector(selecteur);
  un(".nom").textContent = data.nom;
  un(".role").textContent = data.role;
  un(".depuis").textContent = `Compte ouvert le ${data.depuis}`;
  un(".badge").dataset.role = data.role;
  graver(un("canvas"), data.nom);

  const crochet = un(".crochet");
  const mouvement = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!mouvement && window.matchMedia("(hover: hover) and (pointer: fine)").matches) {
    window.addEventListener("pointermove", (e) => {
      const cadre = crochet.getBoundingClientRect();
      const x = Math.max(-1, Math.min(1, (e.clientX - cadre.left - cadre.width / 2) / innerWidth * 2));
      const y = Math.max(-1, Math.min(1, (e.clientY - cadre.top - cadre.height / 2) / innerHeight * 2));
      crochet.style.setProperty("--x", x.toFixed(3));
      crochet.style.setProperty("--y", y.toFixed(3));
    }, { signal: fin.signal, passive: true });
  }
  return () => {
    fin.abort();
    BADGES.delete(parentElement);
  };
}

// Sept anneaux, un par agent. Leurs ouvertures dépendent du pseudonyme.
function graver(toile, nom) {
  let graine = [...nom].reduce((s, c) => (s * 31 + c.codePointAt(0)) >>> 0, 7);
  const tirer = () => {
    graine = (graine * 1664525 + 1013904223) >>> 0;
    return graine / 2 ** 32;
  };
  const g = toile.getContext("2d");
  g.clearRect(0, 0, 320, 320);
  g.lineCap = "round";
  g.strokeStyle = "#eaf6f2";
  for (let n = 0; n < 7; n++) {
    const depart = tirer() * Math.PI * 2;
    g.globalAlpha = 0.45 + tirer() * 0.55;
    g.lineWidth = 5 + tirer() * 7;
    g.beginPath();
    g.arc(160, 160, 28 + n * 19, depart, depart + Math.PI * (0.7 + tirer() * 1.1));
    g.stroke();
  }
}
