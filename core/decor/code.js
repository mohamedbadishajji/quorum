// Les volets défilent, puis s'arrêtent l'un après l'autre sur le code de secours.
// Le code reste dans cette page : il n'est ni envoyé, ni gardé par le navigateur.

const SIGNES = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
const AFFICHES = new WeakMap();

export default function ({ data, parentElement }) {
  if (AFFICHES.get(parentElement)?.code === data.code) return;
  AFFICHES.get(parentElement)?.fin.abort();
  const fin = new AbortController();
  AFFICHES.set(parentElement, { code: data.code, fin });
  const un = (selecteur) => parentElement.querySelector(selecteur);
  un(".lu").textContent = `Code de secours : ${data.code}`;
  un(".code").replaceChildren(...data.code.split("-").map(grouper));
  if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    [...parentElement.querySelectorAll(".volet")].forEach((volet, n) => tourner(volet, n, fin.signal));
  }

  // Le code remplace un formulaire : il peut naître plus haut que la partie visible.
  requestAnimationFrame(() => {
    const cadre = un(".plaque").getBoundingClientRect();
    if (cadre.top < 80 || cadre.bottom > innerHeight - 120) un(".plaque").scrollIntoView({ block: "start" });
  });

  un("button").addEventListener("click", async () => {
    const avis = un(".avis");
    try {
      await navigator.clipboard.writeText(data.code);
      avis.textContent = "Code copié. Collez-le dans un endroit sûr.";
    } catch {
      avis.textContent = "Copie impossible ici : notez le code à la main.";
    }
  }, { signal: fin.signal });
  return () => {
    fin.abort();
    AFFICHES.delete(parentElement);
  };
}

function grouper(signes) {
  const groupe = document.createElement("span");
  groupe.className = "groupe";
  groupe.append(...[...signes].map((signe) => {
    const volet = document.createElement("span");
    volet.className = "volet";
    volet.textContent = signe;
    return volet;
  }));
  return groupe;
}

// Quelques signes au hasard, puis le bon. Tout est arrêté en moins de 1,5 seconde.
async function tourner(volet, n, signal) {
  const juste = volet.textContent;
  for (let reste = 3 + Math.floor(n * 0.55); reste >= 0; reste--) {
    volet.textContent = reste ? SIGNES[Math.floor(Math.random() * SIGNES.length)] : juste;
    const demi = { duration: reste ? 95 : 240, easing: "cubic-bezier(0.23, 1, 0.32, 1)" };
    await volet.animate([{ transform: "rotateX(-88deg)" }, { transform: "none" }], demi).finished.catch(() => {});
    if (signal.aborted) return;
  }
}
