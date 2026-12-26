// Barre du haut : bouton jour et nuit, lien de la page ouverte, passage d'une page à
// l'autre et cartes en relief. Présente sur toutes les pages.

const SORTIE_MS = 140;

const app = () => document.querySelector('[data-testid="stApp"]');
const estNuit = () => getComputedStyle(app()).colorScheme === "dark";
const calme = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const liens = () => [...document.querySelectorAll('.st-key-menu [data-testid="stPageLink-NavLink"]')];

const BARRES = new WeakMap();

// Permet d'animer le rayon de la vague. Déclaré ici, car Streamlit refuse « < » dans le CSS.
try {
  CSS.registerProperty({ name: "--vague-r", syntax: "<length>", inherits: true, initialValue: "0px" });
} catch {
  // Déjà déclaré par une autre page.
}

export default function ({ parentElement }) {
  BARRES.get(parentElement)?.();
  const bouton = parentElement.querySelector("button");
  const fin = new AbortController();
  const options = { signal: fin.signal };

  const afficherTheme = () => {
    bouton.setAttribute("aria-checked", estNuit());
    document.documentElement.classList.toggle("nuit", estNuit()); // lu par `page.css`
  };
  const veille = new MutationObserver(afficherTheme);
  veille.observe(app(), { attributes: true, attributeFilter: ["class"] });
  afficherTheme();
  bouton.addEventListener("click", () => basculer(bouton), options);

  marquerLaPage();
  // Une connexion change les liens sans toujours changer de page.
  const veilleDuMenu = new MutationObserver(marquerLaPage);
  veilleDuMenu.observe(document.querySelector(".st-key-menu"), { childList: true, subtree: true });
  document.addEventListener("click", quitterLaPage, { ...options, capture: true });
  if (window.matchMedia("(hover: hover) and (pointer: fine)").matches && !calme()) {
    document.addEventListener("pointermove", incliner, { ...options, passive: true });
  }

  const arreter = () => {
    fin.abort();
    veille.disconnect();
    veilleDuMenu.disconnect();
    BARRES.delete(parentElement);
  };
  BARRES.set(parentElement, arreter);
  return arreter;
}

// --- Jour et nuit ---

async function attendre(condition, delai = 1500) {
  const limite = performance.now() + delai;
  while (!condition()) {
    if (performance.now() > limite) return false;
    await new Promise((suite) => setTimeout(suite, 8));
  }
  return true;
}

// Streamlit n'a pas de commande pour changer de thème : on utilise son propre menu, caché
// par `page.css`. Il garde le choix pour la prochaine visite, sans recharger la page.
async function changerDeTheme(nuit) {
  const racine = document.documentElement;
  const menu = document.querySelector('[data-testid="stMainMenu"] button, button[data-testid="stMainMenuButton"]');
  if (!menu) return;
  racine.classList.add("bascule");
  menu.click();
  const choix = () => document.querySelectorAll('[data-testid="stThemeSwitcher"] [role^="menuitemradio"], [data-testid="stThemeSwitcher"] [role="radio"]');
  if (await attendre(() => choix().length === 3)) {
    choix()[nuit ? 2 : 1].click(); // système, clair, sombre
    await attendre(() => estNuit() === nuit);
  }
  if (document.querySelector('[data-testid="stMainMenuPopover"]')) menu.click();
  await attendre(() => !document.querySelector('[data-testid="stMainMenuPopover"]'), 400);
  racine.classList.remove("bascule");
}

let enCours = false;

async function basculer(bouton) {
  if (enCours) return;
  enCours = true;
  const nuit = !estNuit();
  bouton.setAttribute("aria-checked", nuit); // réponse immédiate au clic
  try {
    // Sur l'accueil, le soleil de la scène 3D se couche : la vague cacherait ce mouvement.
    const accueil = document.querySelector(".st-key-accueil");
    const vague = document.startViewTransition && !calme() && !accueil;
    document.documentElement.classList.toggle("crepuscule", Boolean(accueil) && !calme());
    if (!vague) {
      await changerDeTheme(nuit);
      setTimeout(() => document.documentElement.classList.remove("crepuscule"), 1000);
    }
    else {
      const cadre = bouton.getBoundingClientRect();
      const x = cadre.left + cadre.width / 2;
      const y = cadre.top + cadre.height / 2;
      const style = document.documentElement.style;
      style.setProperty("--vague-x", `${x}px`);
      style.setProperty("--vague-y", `${y}px`);
      style.setProperty("--vague-fin", `${Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)) + 220}px`);
      document.documentElement.classList.add("vague");
      await document.startViewTransition(() => changerDeTheme(nuit)).finished;
    }
  } finally {
    document.documentElement.classList.remove("vague", "bascule");
    bouton.setAttribute("aria-checked", estNuit());
    bouton.focus({ preventScroll: true });
    enCours = false;
  }
}

// --- Pages ---

function marquerLaPage() {
  const ici = decodeURI(location.pathname).split("/").pop();
  liens().forEach((lien) => {
    const page = (lien.getAttribute("href") ?? "").split("/").pop();
    if (page === ici) lien.setAttribute("aria-current", "page");
    else lien.removeAttribute("aria-current");
  });
}

// La page quittée recule pendant que la suivante se charge.
function quitterLaPage(e) {
  const lien = e.composedPath().find((n) => n.matches?.('[data-testid="stPageLink-NavLink"]'));
  if (!lien || lien.hasAttribute("aria-current") || e.ctrlKey || e.metaKey || calme()) return;
  const contenu = document.querySelector('[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"]');
  for (const bloc of contenu?.children ?? []) {
    if (bloc.querySelector(".st-key-barre") || bloc.matches(".st-key-barre")) continue;
    const scene = bloc.querySelector(".st-key-portail"); // un `transform` la décrocherait de la fenêtre
    bloc.animate(
      [{ opacity: 1, transform: "none" }, { opacity: 0, transform: scene ? "none" : "perspective(1200px) translateZ(-90px)" }],
      { duration: SORTIE_MS, easing: "cubic-bezier(0.215, 0.61, 0.355, 1)" },
    );
  }
}

// --- Relief ---

// Les cartes `relief_…` s'inclinent vers la souris. Le CSS fait le mouvement.
let penchee = null;

function incliner(e) {
  const carte = e.target.closest?.('[class*="st-key-relief_"]') ?? null;
  if (penchee && penchee !== carte) {
    penchee.style.removeProperty("--penche-x");
    penchee.style.removeProperty("--penche-y");
  }
  penchee = carte;
  if (!carte) return;
  const cadre = carte.getBoundingClientRect();
  carte.style.setProperty("--penche-x", ((e.clientX - cadre.left) / cadre.width - 0.5).toFixed(3));
  carte.style.setProperty("--penche-y", ((e.clientY - cadre.top) / cadre.height - 0.5).toFixed(3));
}
