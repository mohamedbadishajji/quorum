// Les échéances d'un achat : une pièce frappée pour chaque part payée, une empreinte vide
// pour les autres. Une pièce arrive en roulant quand elle entre dans l'écran.

const COUCHES = 9; // épaisseur de la tranche
const RANGEES = new WeakMap();

const creer = (nom, classe, ...contenu) => {
  const element = document.createElement(nom);
  if (classe) element.className = classe;
  element.append(...contenu);
  return element;
};

export default function ({ data, parentElement }) {
  const cle = JSON.stringify(data);
  if (RANGEES.get(parentElement)?.cle !== cle) {
    RANGEES.get(parentElement)?.veille.disconnect();
    RANGEES.set(parentElement, { cle, veille: aligner(parentElement.querySelector("ol"), data.parts) });
  }
  return () => {
    RANGEES.get(parentElement)?.veille.disconnect();
    RANGEES.delete(parentElement);
  };
}

function aligner(liste, parts) {
  const payees = parts.filter((p) => p.payee).length;
  liste.classList.remove("vue");
  liste.style.setProperty("--n", parts.length);
  liste.style.setProperty("--payees", payees);
  liste.replaceChildren(...parts.map(({ montant, jour, payee }, k) => {
    const tranche = Array.from({ length: COUCHES }, (_, c) => {
      const couche = creer("i");
      couche.style.setProperty("--c", c);
      return couche;
    });
    const piece = creer("div", "piece", ...tranche, creer("b", "face", String(k + 1)), creer("b", "dos", "Q"));
    piece.setAttribute("aria-hidden", "true");
    const element = creer("li", payee ? "payee" : "prevue", piece, creer("strong", "", montant), creer("span", "", `${payee ? "payée" : "prévue"} le ${jour}`));
    element.style.setProperty("--k", k);
    return element;
  }));
  const veille = new IntersectionObserver(([vu]) => {
    if (vu.isIntersecting) liste.classList.add("vue");
  }, { threshold: 0.35 });
  veille.observe(liste);
  return veille;
}
