// Bouton d'écoute d'une page. Collé à la suite de `voix.js`.

const LECTEURS = new WeakMap();

export default function ({ data, parentElement }) {
  // La page se relance souvent : le bouton reste en place et la lecture continue.
  if (!LECTEURS.has(parentElement)) {
    const fin = new AbortController();
    const lecteur = new Lecteur(fin.signal);
    LECTEURS.set(parentElement, { lecteur, fin });
    parentElement.querySelector(".place").append(lecteur.element);
  }
  const { lecteur, fin } = LECTEURS.get(parentElement);
  lecteur.preparer(data);
  return () => {
    lecteur.arreter();
    fin.abort();
    LECTEURS.delete(parentElement);
  };
}
