// Titres vivants : la police Anybody change de largeur et d'épaisseur, lettre par lettre.
// Collé entre `monde.js` et le script d'un composant par `core/decor/__init__.py`.

const REPOS = 680; // épaisseur au repos, comme `--gras` dans `page.css`
const PORTEE = 170; // en pixels : la souris fait gonfler les lettres plus proches

async function chargerPolice() {
  const limite = performance.now() + 2000;
  while (performance.now() < limite) {
    // Vide tant que Streamlit n'a pas encore déclaré la police.
    if ((await document.fonts.load(`${REPOS} 100px Anybody`)).length) return;
    await new Promise((suite) => setTimeout(suite, 25));
  }
}

const boite = (classe, contenu) => {
  const element = document.createElement("span");
  element.className = classe;
  element.append(...contenu);
  return element;
};

class Titre {
  // `texte` peut contenir des retours à la ligne.
  constructor(element, texte) {
    this.element = element;
    this.lettres = [];
    // Un lecteur d'écran lit le titre entier, pas une suite de lettres.
    element.setAttribute("aria-label", texte.replaceAll("\n", " "));
    element.classList.remove("pret");
    element.classList.add("titre");
    element.replaceChildren(...texte.split("\n").map((ligne) => {
      const mots = ligne.split(" ").map((mot) => boite("mot", [...mot].map((signe) => {
        const lettre = boite("lettre", [signe]);
        lettre.style.setProperty("--i", this.lettres.length);
        this.lettres.push(lettre);
        return lettre;
      })));
      const contenu = boite("ligne", mots.flatMap((mot, n) => (n ? [" ", mot] : [mot])));
      contenu.setAttribute("aria-hidden", "true");
      return contenu;
    }));
    chargerPolice().then(() => {
      this.reserver();
      element.classList.add("pret");
    });
  }

  // Chaque lettre garde sa place finale : rien ne bouge autour du titre pendant l'animation.
  reserver() {
    const toile = document.createElement("canvas").getContext("2d");
    toile.font = `${REPOS} 100px Anybody`;
    this.element.querySelectorAll(".mot").forEach((mot) => {
      let avant = 0;
      let texte = "";
      for (const lettre of mot.children) {
        texte += lettre.textContent;
        const fin = toile.measureText(texte).width;
        lettre.style.width = `${((fin - avant) / 100).toFixed(4)}em`;
        avant = fin;
      }
    });
  }

  approcher(x, y) {
    const cadre = this.element.getBoundingClientRect();
    const loin = x < cadre.left - PORTEE || x > cadre.right + PORTEE || y < cadre.top - PORTEE || y > cadre.bottom + PORTEE;
    if (loin && !this.gonfle) return;
    this.gonfle = !loin;
    const places = this.lettres.map((lettre) => lettre.getBoundingClientRect());
    this.lettres.forEach((lettre, n) => {
      const p = places[n];
      const ecart = Math.hypot(p.left + p.width / 2 - x, p.top + p.height / 2 - y);
      lettre.style.setProperty("--pres", loin ? 0 : (Math.max(0, 1 - ecart / PORTEE) ** 1.5).toFixed(2));
    });
  }
}

// Les titres réagissent à la souris. `titres` est une fonction : la liste peut changer.
function suivreLaSouris(titres, signal) {
  if (calme() || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
  let image = 0;
  let ici = null;
  window.addEventListener("pointermove", (e) => {
    ici = [e.clientX, e.clientY];
    image ||= requestAnimationFrame(() => {
      image = 0;
      titres().forEach((titre) => titre.approcher(...ici));
    });
  }, { signal, passive: true });
}
