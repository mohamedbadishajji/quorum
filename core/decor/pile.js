// Cartes qui s'empilent en 3D : chacune se redresse, puis recule quand la suivante la couvre.
// Le mouvement est dans `pile.css`. Collé à la suite de `monde.js` et `lettres.js`.

const PILES = new WeakMap();

const creer = (nom, classe, ...contenu) => {
  const element = document.createElement(nom);
  if (classe) element.className = classe;
  element.append(...contenu);
  return element;
};

export default function ({ data, parentElement }) {
  const cle = JSON.stringify(data);
  if (PILES.get(parentElement)?.cle !== cle) {
    PILES.get(parentElement)?.fin.abort();
    PILES.set(parentElement, { cle, fin: empiler(parentElement, data) });
  }
  return () => {
    PILES.get(parentElement)?.fin.abort();
    PILES.delete(parentElement);
  };
}

function empiler(parent, { titre, intro, cartes, retour, ton }) {
  const fin = new AbortController();
  const lettres = new Titre(parent.querySelector("h2"), titre);
  parent.querySelector(".intro p").textContent = intro;
  suivreLaSouris(() => [lettres], fin.signal);

  const bouton = creer("button", "retour", retour);
  bouton.type = "button";
  bouton.addEventListener("click", revenirAuFormulaire, { signal: fin.signal });
  const liste = parent.querySelector("ol");
  liste.style.setProperty("--n", cartes.length);
  liste.className = ton;
  liste.replaceChildren(...cartes.map(({ agent, nom, texte, lignes }, k) => {
    const [avant, apres] = lignes.map(([mot, valeur], n) => creer("div", n ? "apres" : "avant", creer("dt", "", mot), creer("dd", "", valeur)));
    const carte = creer("article", `carte ${agent}`, creer("h3", "", nom), creer("p", "", texte), creer("dl", "", avant, apres));
    if (k === cartes.length - 1) carte.append(bouton);
    const place = creer("li", "", carte);
    place.style.setProperty("--k", k);
    return place;
  }));
  return fin;
}

function revenirAuFormulaire() {
  const defileur = document.querySelector('[data-testid="stMain"]');
  defileur.scrollTo({ top: 0, behavior: calme() ? "auto" : "smooth" });
  document.querySelector(".st-key-ecran_compte input")?.focus({ preventScroll: true });
}
