// Le monde 3D de l'accueil, des titres de page et des comptes : les agents sont des billes gravées, et le
// message du client est un grain de lumière. Lancer de rayons en WebGL, sans bibliothèque.
//
// Le jour, un soleil éclaire la scène. La nuit, la lumière vient du message lui-même.
// Rien n'est redessiné quand rien ne bouge.

const NOMBRE = 8;

const SOMMETS = `#version 300 es
in vec2 coin;
void main() { gl_Position = vec4(coin, 0., 1.); }`;

const PIXELS = `#version 300 es
precision highp float;
#define N ${NOMBRE}
uniform vec2 uTaille, uDecalage;
uniform vec3 uOeil, uFond, uTeinte, uSoleil, uRayons;
uniform mat3 uBase;
uniform float uFocale, uNuit, uEchantillons, uAnneau; // uAnneau : 0 sans chemins au sol
uniform vec4 uBille[N];   // centre, rayon
uniform vec4 uMatiere[N]; // couleur, motif gravé
uniform vec3 uTour[N];    // cosinus et sinus du lacet, éclat
uniform vec4 uMessage;    // centre, puissance
out vec4 sortie;

const float RIEN = 1e5;
const float GRAIN = .13; // rayon du message

float toucher(vec3 o, vec3 d, vec4 b) {
  vec3 c = o - b.xyz;
  float k = dot(c, d), h = k * k - dot(c, c) + b.w * b.w;
  if (h < 0.) return RIEN;
  float t = -k - sqrt(h);
  return t > .001 ? t : RIEN;
}

float premier(vec3 o, vec3 d, out int qui) {
  float t = RIEN;
  qui = -1;
  for (int i = 0; i < N; i++) {
    float e = toucher(o, d, uBille[i]);
    if (e < t) { t = e; qui = i; }
  }
  return t;
}

// Ombre douce d'une bille, d'après la distance entre le rayon et son bord.
float ombre(vec3 o, vec3 d, float loin, float flou, int sauf) {
  float lumiere = 1.;
  for (int i = 0; i < N; i++) {
    if (i == sauf) continue;
    vec3 c = o - uBille[i].xyz;
    float k = dot(c, d);
    if (k > 0. || -k > loin) continue;
    float ecart = sqrt(max(0., dot(c, c) - k * k)) - uBille[i].w;
    lumiere = min(lumiere, smoothstep(-.5, .5, ecart / (flou * -k + .02)));
  }
  return lumiere;
}

// Assombrit ce qui est proche d'une bille : le contact avec le sol devient visible.
float contact(vec3 p, vec3 n, int sauf) {
  float clair = 1.;
  for (int i = 0; i < N; i++) {
    if (i == sauf) continue;
    vec3 r = uBille[i].xyz - p;
    float l = length(r);
    clair *= 1. - clamp(dot(n, r) / l, 0., 1.) * uBille[i].w * uBille[i].w / (l * l);
  }
  return clair;
}

float trait(float d, float l, float f) { return 1. - smoothstep(l - f, l + f, d); }

// Dessin gravé sur chaque agent, face à la caméra. q : point de la bille, avant de face.
float motif(int m, vec3 q, float f) {
  float u = atan(q.x, q.z), v = asin(clamp(q.y, -1., 1.));
  float a = acos(clamp(q.z, -1., 1.));
  if (m == 0) return max(trait(abs(q.y), .016, f), max(trait(abs(q.x), .016, f), trait(abs(q.z), .016, f)));
  if (m == 1) { // Sales : une voix
    float ondes = min(min(abs(a - .34), abs(a - .58)), abs(a - .82));
    return max(trait(a, .13, f), trait(ondes, .032, f) * smoothstep(.1, .2, abs(q.x) - abs(q.y) * .75));
  }
  if (m == 2) { // Customer Intelligence : un nuage de points
    vec2 g = vec2(u, v) / .17, c = floor(g + .5);
    float taille = .42 * smoothstep(1.05, .1, length(c * .17));
    return trait(length(g - c), taille, f * 6.) * step(.04, taille);
  }
  if (m == 3) { // Security : une serrure
    float rond = trait(length(vec2(u, v - .14)), .21, f);
    float pied = trait(abs(u) - (.07 + (.1 - v) * .2), 0., f) * trait(abs(v + .18), .28, f);
    return max(max(rond, pied), trait(abs(a - .72), .03, f));
  }
  if (m == 4) { // Conseiller humain : une empreinte
    float l = length(vec2(u * 1.2, v - .1 + .22 * u * u)) + .035 * sin(u * 5. + v * 3.);
    return trait(abs(fract(l * 7.5) - .5), .17, f * 7.5) * smoothstep(.80, .74, l);
  }
  if (m == 5) { // Payment : la tranche d'une pièce
    float stries = trait(abs(fract(u * 9.55) - .5), .2, f * 9.) * trait(abs(v), .2, f);
    return max(stries, trait(abs(abs(v) - .29), .022, f));
  }
  if (m == 6) { // Financial Analyst : des barres
    float b = 0.;
    for (int i = 0; i < 4; i++) {
      float h = i == 0 ? .22 : i == 1 ? .4 : i == 2 ? .32 : .68;
      b = max(b, trait(abs(u - (float(i) - 1.5) * .22), .075, f) * trait(abs(v + .34 - h * .5), h * .5, f));
    }
    return max(b, trait(abs(v + .42), .022, f) * trait(abs(u), .46, f));
  }
  float tour = atan(v, u); // Business Strategy : une boucle
  float boucle = trait(abs(length(vec2(u, v)) - .5), .05, f) * step(-2.55, tour) ;
  vec2 w = vec2(u, v) - .5 * vec2(cos(-2.62), sin(-2.62));
  w = mat2(.5, .87, -.87, .5) * w;
  return max(boucle, trait(abs(w.x) + w.y * .6, .12, f) * step(-.02, w.y + .06));
}

vec3 ciel(vec3 d) {
  // Un grand panneau lumineux au-dessus de la scène : c'est lui qu'on voit dans les reflets.
  float panneau = smoothstep(.62, .8, d.y) * smoothstep(-.75, -.2, d.x) * smoothstep(.62, .2, d.x);
  float horizon = smoothstep(-.1, .55, d.y);
  vec3 jour = mix(uFond, vec3(.80, .93, .90), horizon) + panneau * 1.5;
  vec3 nuit = mix(uFond * 1.8, uFond, horizon) + panneau * vec3(.16, .27, .25);
  return mix(jour, nuit, uNuit);
}

vec3 lampe(vec3 p, vec3 n, int sauf) {
  vec3 l = uMessage.xyz - p;
  float d = length(l);
  l /= d;
  // En plein jour, une lampe se remarque à peine.
  float eclairement = max(0., dot(n, l)) * uMessage.w * mix(.05, 1., uNuit) / (.35 + d * d);
  return uTeinte * eclairement * (eclairement > .004 ? ombre(p, l, d, .10, sauf) : 1.);
}

vec3 sol(vec3 p, bool complet) {
  vec3 n = vec3(0., 1., 0.);
  float clair = contact(p, n, -1);
  float jour = complet ? ombre(p, uSoleil, RIEN, .16, -1) : 1.;
  vec3 c = uFond * mix(mix(.60, 1., jour) * mix(1., clair, .75), mix(.35, 1., clair), uNuit);
  c += (uFond * 2.2 + .035) * lampe(p, n, -1);

  // Les chemins : chaque agent parle à l'orchestrateur, jamais directement à un autre.
  if (uAnneau < .1) return c;
  float r = length(p.xz), angle = atan(p.x, p.z), pas = 6.2831853 / float(N - 1);
  float voisin = angle - round(angle / pas) * pas;
  float f = .004 + .0011 * length(p - uOeil);
  float chemins = trait(abs(sin(voisin)) * r, .012, f) * smoothstep(1.55, 1.75, r) * smoothstep(uAnneau, uAnneau - .1, r);
  chemins = max(chemins, max(trait(abs(r - 1.65), .012, f), trait(abs(r - uAnneau), .012, f)));
  chemins *= smoothstep(26., 9., length(p - uOeil));
  c = mix(c, mix(uFond * .62, uFond * 3.4 + vec3(0., .03, .025), uNuit), chemins * .75);
  return c;
}

vec3 bille(int i, vec3 p, vec3 v, float loin, bool complet) {
  vec4 b = uBille[i];
  vec3 n = (p - b.xyz) / b.w;
  vec3 t = uTour[i];
  vec3 q = vec3(n.x * t.x - n.z * t.y, n.y, n.x * t.y + n.z * t.x);
  float grave = motif(int(uMatiere[i].w + .5), q, .004 + .0012 * loin / b.w);
  vec3 couleur = uMatiere[i].rgb * mix(1., .16, grave);

  float clair = complet ? contact(p, n, i) : 1.;
  float bas = .5 - .5 * n.y; // le sol renvoie un peu de lumière
  vec3 ambiante = mix(mix(vec3(.46, .55, .53), uFond * .42, bas), mix(vec3(.075, .125, .115), uFond * 2.2, bas), uNuit);
  ambiante *= clair * mix(1., .55 + .45 * smoothstep(0., .5, p.y), .8);
  float face = max(0., dot(n, uSoleil));
  if (complet && face > 0.) face *= ombre(p, uSoleil, RIEN, .12, i);
  vec3 c = couleur * (ambiante + uRayons * face + lampe(p, n, i) * 3.2);

  vec3 r = reflect(-v, n);
  float fresnel = .045 + .75 * pow(1. - max(0., dot(n, v)), 5.);
  vec3 reflet = r.y > 0. ? ciel(r) : uFond * mix(.8, 1., uNuit);
  if (complet) {
    int autre;
    float d = premier(p + n * .002, r, autre);
    if (autre >= 0 && autre != i) {
      vec3 a = p + r * d;
      vec3 m = (a - uBille[autre].xyz) / uBille[autre].w;
      reflet = uMatiere[autre].rgb * (mix(.5, .09, uNuit) + uRayons * max(0., dot(m, uSoleil)) * .8 + lampe(a, m, autre) * 3.);
    }
    vec3 h = normalize(uMessage.xyz - p);
    c += uTeinte * pow(max(0., dot(r, h)), 60.) * uMessage.w * .5 * mix(.25, 1., uNuit);
  }
  c = mix(c, reflet, fresnel * mix(.9, .3, grave) * clair);
  // La gravure s'allume quand l'agent travaille.
  return c + grave * t.z * mix(uMatiere[i].rgb * 1.1 + .05, uMatiere[i].rgb * 2.6 + .12, uNuit);
}

vec3 regarder(vec3 o, vec3 d) {
  int qui;
  float t = premier(o, d, qui);
  float plan = d.y < -.0001 ? -o.y / d.y : RIEN;
  vec3 c = uFond;
  if (qui >= 0 && t < plan) c = bille(qui, o + d * t, -d, t, true);
  else if (plan < 60.) {
    vec3 p = o + d * plan;
    c = sol(p, true);
    vec3 r = vec3(d.x, -d.y, d.z);
    float e = premier(p, r, qui);
    float poli = .05 + .5 * pow(1. + d.y, 4.);
    if (qui >= 0) c = mix(c, bille(qui, p + r * e, -r, e + plan, false), poli * exp(-e * .5) * mix(.55, .9, uNuit));
    c = mix(c, uFond, smoothstep(20., 50., plan));
    t = plan;
  }
  // Le message : un grain de lumière et son halo.
  if (uMessage.w > 0.) {
    vec3 m = uMessage.xyz - o;
    float k = dot(m, d), ecart = length(m - d * k);
    if (k > 0. && k < t + .2) {
      float coeur = smoothstep(GRAIN, GRAIN * .82, ecart);
      float halo = exp(-ecart * ecart / mix(.03, .12, uNuit)) * mix(.35, .55, uNuit);
      float force = min(1., uMessage.w);
      c = mix(c, uTeinte, halo * force);
      float bombe = 1. - ecart / GRAIN; // de jour, une petite bille de verre
      vec3 verre = mix(vec3(.01, .42, .33), vec3(.62, 1., .9), clamp(bombe * 1.5, 0., 1.));
      c = mix(c, mix(verre, vec3(.86, 1., .97), uNuit), coeur * force);
    }
  }
  return c;
}

void main() {
  vec3 total = vec3(0.);
  int n = int(uEchantillons);
  for (int i = 0; i < n; i++) {
    // Quatre points par pixel, en rotation : les bords des billes restent nets.
    vec2 e = n == 1 ? vec2(0.) : vec2(i == 0 ? .125 : i == 1 ? .375 : i == 2 ? -.125 : -.375, i == 0 ? .375 : i == 1 ? -.125 : i == 2 ? -.375 : .125);
    vec2 s = (2. * (gl_FragCoord.xy + e) - uTaille) / uTaille.y - uDecalage;
    vec3 c = regarder(uOeil, uBase * normalize(vec3(s, uFocale)));
    total += pow(clamp(c, 0., 1.), vec3(1. / 2.2));
  }
  // Un bruit invisible évite les bandes dans les dégradés sombres.
  float bruit = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5;
  sortie = vec4(total / float(n) + bruit / 255. * uNuit, 1.);
}`;

const enLineaire = (hexa) =>
  [1, 3, 5].map((n) => (parseInt(hexa.slice(n, n + 2), 16) / 255) ** 2.2);

const VERT = "#0a8f7d";
const ORANGE = "#d9791f"; // peut bloquer un paiement, comme sur le dashboard
// [couleur, numéro du dessin gravé]
const MATIERES = {
  orchestrateur: ["#dfe9e4", 0],
  sales: [VERT, 1],
  customer_intelligence: [VERT, 2],
  security: [ORANGE, 3],
  humain: [ORANGE, 4],
  payment: [VERT, 5],
  financial_analyst: [VERT, 6],
  strategy: [VERT, 7],
};
const matiere = (agent) => [...enLineaire(MATIERES[agent][0]), MATIERES[agent][1]];
const LUMIERE = [0.35, 1, 0.82]; // couleur du message

const melanger = (a, b, t) => (Array.isArray(a) ? a.map((v, n) => v + (b[n] - v) * t) : a + (b - a) * t);
const borner = (v, min = 0, max = 1) => Math.min(max, Math.max(min, v));
const entrer = (t) => 1 - (1 - t) ** 4; // ease-out : ce qui apparaît
const deplacer = (t) => t * t * t * (t * (t * 6 - 15) + 10); // ease-in-out : ce qui se déplace

class Monde {
  // Lève une erreur si le navigateur n'a pas WebGL 2 : la page reste alors sans décor.
  constructor(canvas) {
    const gl = canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("WebGL 2 absent");
    this.canvas = canvas;
    this.gl = gl;
    const programme = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, SOMMETS], [gl.FRAGMENT_SHADER, PIXELS]]) {
      const partie = gl.createShader(type);
      gl.shaderSource(partie, source);
      gl.compileShader(partie);
      gl.attachShader(programme, partie);
      if (!gl.getShaderParameter(partie, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(partie));
    }
    gl.linkProgram(programme);
    if (!gl.getProgramParameter(programme, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(programme));
    gl.useProgram(programme);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const coin = gl.getAttribLocation(programme, "coin");
    gl.enableVertexAttribArray(coin);
    gl.vertexAttribPointer(coin, 2, gl.FLOAT, false, 0, 0);
    this.u = (nom) => (this.places[nom] ??= gl.getUniformLocation(programme, nom));
    this.places = {};
  }

  // `scene` décrit une image complète : les billes, la caméra, le message et le ciel.
  dessiner(scene, echantillons) {
    const { gl, u, canvas } = this;
    const avant = unitaire(moins(scene.cible, scene.oeil));
    const droite = unitaire(croiser(avant, [0, 1, 0]));
    const haut = croiser(droite, avant);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(u("uTaille"), canvas.width, canvas.height);
    gl.uniform2f(u("uDecalage"), ...scene.decalage);
    gl.uniform3f(u("uOeil"), ...scene.oeil);
    gl.uniformMatrix3fv(u("uBase"), false, [...droite, ...haut, ...avant]);
    gl.uniform1f(u("uFocale"), scene.focale);
    gl.uniform1f(u("uNuit"), scene.nuit);
    gl.uniform1f(u("uAnneau"), scene.anneau);
    gl.uniform1f(u("uEchantillons"), echantillons);
    gl.uniform3f(u("uFond"), ...scene.fond);
    gl.uniform3f(u("uTeinte"), ...(scene.teinte ?? LUMIERE));
    gl.uniform3f(u("uSoleil"), ...scene.soleil);
    gl.uniform3f(u("uRayons"), ...scene.rayons);
    gl.uniform4f(u("uMessage"), ...scene.message, scene.puissance);
    gl.uniform4fv(u("uBille"), scene.billes.flat());
    gl.uniform4fv(u("uMatiere"), scene.matieres.flat());
    gl.uniform3fv(u("uTour"), scene.tours.flat());
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  // Place d'un point du monde dans le canvas, de 0 à 1.
  static projeter(scene, point, format) {
    const avant = unitaire(moins(scene.cible, scene.oeil));
    const droite = unitaire(croiser(avant, [0, 1, 0]));
    const haut = croiser(droite, avant);
    const v = moins(point, scene.oeil);
    const z = produit(v, avant);
    const x = (produit(v, droite) / z) * scene.focale + scene.decalage[0];
    const y = (produit(v, haut) / z) * scene.focale + scene.decalage[1];
    return { x: 0.5 + x / format / 2, y: 0.5 - y / 2, z };
  }

  liberer() {
    this.gl.getExtension("WEBGL_lose_context")?.loseContext();
  }
}

const moins = (a, b) => a.map((v, n) => v - b[n]);
const produit = (a, b) => a.reduce((s, v, n) => s + v * b[n], 0);
const croiser = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unitaire = (a) => a.map((v) => v / Math.hypot(...a));

// --- Ciel : passage du jour à la nuit ---

const CREPUSCULE_MS = 1500; // les textes de `accueil.css` changent de couleur au milieu
const COUCHANT = enLineaire("#c07f55");
const NOYEES = [0, -50, 0, 0.01]; // une bille inutilisée, loin sous le sol

function lireCouleur(texte) {
  const parts = texte.trim().startsWith("#")
    ? [1, 3, 5].map((n) => parseInt(texte.trim().slice(n, n + 2), 16))
    : texte.match(/[\d.]+/g).slice(0, 3).map(Number);
  return parts.map((v) => (v / 255) ** 2.2);
}

class Ciel {
  constructor(hote, prevenir) {
    this.hote = hote;
    this.prevenir = prevenir;
    this.app = document.querySelector('[data-testid="stApp"]');
    this.lire();
    this.depart = this.arrivee;
    this.debut = -Infinity;
    this.veille = new MutationObserver(() => this.verifier());
    this.veille.observe(this.app, { attributes: true, attributeFilter: ["class"] });
  }

  lire() {
    this.arrivee = {
      nuit: getComputedStyle(this.app).colorScheme === "dark" ? 1 : 0,
      fond: lireCouleur(getComputedStyle(this.app).backgroundColor),
    };
  }

  verifier() {
    const avant = this.arrivee;
    this.lire();
    if (avant.nuit === this.arrivee.nuit) return;
    this.depart = avant;
    // La vague de `barre.js` montre déjà le passage : la scène change alors d'un coup.
    const vague = document.documentElement.classList.contains("vague");
    this.debut = vague || calme() ? -Infinity : performance.now();
    this.prevenir();
  }

  // Le soleil descend, rougit, puis disparaît. À l'aube, c'est l'inverse.
  peindre(maintenant) {
    const t = borner((maintenant - this.debut) / CREPUSCULE_MS);
    const p = t * t * (3 - 2 * t);
    const nuit = melanger(this.depart.nuit, this.arrivee.nuit, p);
    const [de, vers] = p < 0.5 ? [this.depart.fond, COUCHANT] : [COUCHANT, this.arrivee.fond];
    const part = p < 0.5 ? p * 2 : p * 2 - 1;
    return {
      nuit,
      fond: de.map((v, n) => melanger(v ** (1 / 2.2), vers[n] ** (1 / 2.2), part) ** 2.2),
      soleil: melanger([-0.58, 0.74, 0.36], [-0.93, 0.07, 0.2], nuit), // droite, haut, vers nous
      rayons: melanger([1.45, 1.36, 1.22], [1.7, 0.7, 0.25], borner(nuit * 1.6)).map((v) => v * borner((1 - nuit) * 2.2)),
      bouge: t < 1,
    };
  }

  arreter() {
    this.veille.disconnect();
  }
}

const calme = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// --- Atelier : dessine une scène seulement quand il le faut ---

class Atelier {
  // composer(maintenant, ecart) renvoie la scène du moment, avec `bouge` si une suite est prévue.
  constructor(canvas, composer) {
    this.canvas = canvas;
    this.monde = new Monde(canvas);
    this.composer = composer;
    this.ciel = new Ciel(canvas, () => this.demander());
    this.visible = true;
    this.echelle = 1; // baisse sur une machine lente
    this.lenteur = [];
    this.observateurs = [
      new ResizeObserver(() => this.demander()),
      new IntersectionObserver(([vu]) => {
        this.visible = vu.isIntersecting;
        this.demander();
      }),
    ];
    this.observateurs.forEach((o) => o.observe(canvas));
  }

  demander() {
    clearTimeout(this.repos);
    if (!this.image && this.visible) this.image = requestAnimationFrame((t) => this.tour(t));
  }

  tour(maintenant) {
    this.image = 0;
    const ecart = Math.min(60, maintenant - (this.avant ?? maintenant));
    const ciel = this.ciel.peindre(maintenant);
    const scene = this.composer(maintenant, ecart);
    // Le soleil suit la caméra : l'agent regardé est toujours bien éclairé.
    const [x, , z] = unitaire(moins([scene.cible[0], 0, scene.cible[2]], [scene.oeil[0], 0, scene.oeil[2]]));
    const [d, h, v] = ciel.soleil;
    const soleil = unitaire([-z * d - x * v, h, x * d - z * v]);
    this.derniere = { ...scene, ...ciel, soleil, bouge: scene.bouge || ciel.bouge };
    if (this.derniere.bouge) {
      this.surveiller(ecart);
      this.dessiner(1, Math.min(devicePixelRatio, 1) * this.echelle);
      this.avant = maintenant;
      this.demander();
    } else {
      this.avant = undefined;
      this.dessiner(1, Math.min(devicePixelRatio, 1) * this.echelle);
      // Une image fine, une fois le mouvement fini : quatre rayons par point.
      this.repos = setTimeout(() => this.dessiner(4, Math.min(devicePixelRatio, 1.5)), 90);
    }
  }

  dessiner(rayons, finesse) {
    const { canvas } = this;
    const [l, h] = [canvas.clientWidth, canvas.clientHeight].map((v) => Math.round(v * finesse));
    if (!l || !h || !this.derniere) return;
    if (canvas.width !== l || canvas.height !== h) Object.assign(canvas, { width: l, height: h });
    this.monde.dessiner(this.derniere, rayons);
  }

  // Sur une machine lente, l'image devient moins fine au lieu de saccader.
  surveiller(ecart) {
    if (!ecart) return;
    this.lenteur.push(ecart);
    if (this.lenteur.length < 20) return;
    const milieu = this.lenteur.sort((a, b) => a - b)[10];
    if (milieu > 26 && this.echelle > 0.5) this.echelle -= 0.2;
    this.lenteur = [];
  }

  arreter() {
    clearTimeout(this.repos);
    cancelAnimationFrame(this.image);
    this.visible = false;
    this.observateurs.forEach((o) => o.disconnect());
    this.ciel.arreter();
    this.monde.liberer();
  }
}
