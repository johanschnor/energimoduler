// En lille efterligning af appen Scriptable, så widgetterne kan køres og ses uden en iPhone.
import { readFileSync } from "node:fs";

const AsyncFunction = (async () => {}).constructor;
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);

/** Kører et script. svar(url) giver { status, tekst }. Returnerer widgetten, beskeden og de kald, der blev lavet. */
export async function koer(fil, { familie = "small", app = false, parameter = null, sprog = "da-DK", skaerm = [393, 852], moerk = false, nu = null, lager = new Map(), svar, valg = -1, ring = new Map(), felter = [] } = {}) {
  const kald = [];
  const ud = { kald, lager, widget: null, besked: null, beskeder: [], kaldt: [], vist: null };
  class Color {
    constructor(hex, alfa = 1) { if (!/^#[0-9a-f]{6}$/i.test(hex)) throw new Error(`farve ${hex}`); this.css = hex + Math.round(alfa * 255).toString(16).padStart(2, "0"); }
    static dynamic(l, m) { return moerk ? m : l; }
    static white() { return new Color("#ffffff"); }
  }
  class Size { constructor(width, height) { Object.assign(this, { width, height }); } }
  class Point { constructor(x, y) { Object.assign(this, { x, y }); } }
  class Rect { constructor(x, y, width, height) { if (![x, y, width, height].every(Number.isFinite)) throw new Error("rect"); Object.assign(this, { x, y, width, height }); } }
  class Path {
    d = "";
    addRoundedRect(r, k) { this.d += `M${r.x + k},${r.y}h${r.width - 2 * k}q${k},0 ${k},${k}v${r.height - 2 * k}q0,${k} ${-k},${k}h${-(r.width - 2 * k)}q${-k},0 ${-k},${-k}v${-(r.height - 2 * k)}q0,${-k} ${k},${-k}z`; }
    addLines(p) { this.d += `M${p.map((q) => `${q.x},${q.y}`).join("L")}`; }
    closeSubpath() { this.d += "z"; }
  }
  const font = (vaegt) => (str) => ({ str, vaegt });
  const Font = { systemFont: font(400), boldSystemFont: font(700) };
  class DrawContext {
    svg = ""; #sti; #streg; #bredde = 1; #fyld; #font; #farve; #midt = false;
    setFont(f) { this.#font = f; } setTextColor(c) { this.#farve = c; } setFillColor(c) { this.#fyld = c; } setStrokeColor(c) { this.#streg = c; } setLineWidth(b) { this.#bredde = b; }
    strokePath() { this.svg += `<path d="${this.#sti.d}" fill="none" stroke="${this.#streg.css}" stroke-width="${this.#bredde}"/>`; }
    setTextAlignedCenter() { this.#midt = true; } setTextAlignedLeft() { this.#midt = false; }
    addPath(p) { this.#sti = p; } fillPath() { this.svg += `<path d="${this.#sti.d}" fill="${this.#fyld.css}"/>`; }
    drawTextInRect(t, r) { this.svg += `<text x="${this.#midt ? r.x + r.width / 2 : r.x}" y="${r.y + this.#font.str * 0.95}" font-size="${this.#font.str}" fill="${this.#farve.css}"${this.#midt ? ' text-anchor="middle"' : ""}>${esc(t)}</text>`; }
    getImage() { return { size: this.size, html: `<svg xmlns="http://www.w3.org/2000/svg" width="${this.size.width}" height="${this.size.height}" style="display:block">${this.svg}</svg>` }; }
  }
  class Stak {
    boern = []; lodret = false; justering = "flex-start"; spacing = 0;
    addText(text) { const t = { type: "tekst", text: String(text), centerAlignText() { this.midt = true; } }; this.boern.push(t); return t; }
    addImage(image) { const i = { type: "billede", image }; this.boern.push(i); return i; }
    addSpacer(n = null) { this.boern.push({ type: "luft", n }); }
    addStack() { const s = new Stak(); this.boern.push(s); return s; }
    layoutVertically() { this.lodret = true; } layoutHorizontally() { this.lodret = false; }
    centerAlignContent() { this.justering = "center"; } bottomAlignContent() { this.justering = "flex-end"; }
  }
  class ListWidget extends Stak {
    lodret = true;
    setPadding(...p) { this.kant = p; }
    async presentMedium() { ud.vist = this; }
  }
  class Alert { knapper = []; felter = []; addTextField(p, t = "") { this.felter.push(t); } addSecureTextField(p, t = "") { this.felter.push(t); } textFieldValue(i) { return felter[i] ?? this.felter[i]; } addAction(t) { this.knapper.push(t); } addCancelAction(t) { this.luk = t; } async presentAlert() { ud.beskeder.push(this); ud.besked = this; return Array.isArray(valg) ? valg.shift() ?? -1 : valg; } }
  class Request {
    constructor(url) { this.url = url; }
    async loadString() { kald.push(this.url); ud.kaldt.push(this); const s = await svar(this.url, this); this.response = { statusCode: s.status }; return s.tekst; }
  }
  const fm = { cacheDirectory: () => "", joinPath: (a, b) => `${a}/${b}`, readString: (p) => { if (!lager.has(p)) throw new Error("findes ikke"); return lager.get(p); }, writeString: (p, t) => void lager.set(p, t) };
  class Dato extends Date { constructor(...a) { super(...(a.length || nu == null ? a : [nu])); } static now() { return nu ?? Date.now(); } }
  const globale = {
    Color, Size, Point, Rect, Path, Font, DrawContext, ListWidget, Alert, Request, Date: Dato,
    Keychain: { contains: (k) => ring.has(k), get: (k) => ring.get(k), set: (k, v) => void ring.set(k, v) },
    FileManager: { local: () => fm }, console: { warn() {}, log() {} },
    Device: { preferredLanguages: () => [sprog], isPad: () => false, screenSize: () => new Size(...skaerm) },
    config: { runsInApp: app, runsInWidget: !app, widgetFamily: app ? null : familie }, args: { widgetParameter: parameter },
    Script: { setWidget: (w) => { ud.widget = w; }, complete() { ud.faerdig = true; } },
  };
  await new AsyncFunction(...Object.keys(globale), readFileSync(fil, "utf8"))(...Object.values(globale));
  return ud;
}

/** Al tekst i widgetten. */
export const tekst = (n) => (n.type === "tekst" ? n.text : (n.boern || []).map(tekst).filter(Boolean).join(" "));
export const billeder = (n) => (n.type === "billede" ? [n.image.html] : [...(n.backgroundImage ? [n.backgroundImage.html] : []), ...(n.boern || []).flatMap(billeder)]);

/** Widgetten som HTML, omtrent som iOS stiller den op. */
export function html(w, b, h) {
  const tegn = (n, lodret) => {
    if (n.type === "tekst") return `<div class="t" style="font-size:${n.font?.str ?? 13}px;font-weight:${n.font?.vaegt ?? 400};color:${n.textColor?.css ?? "#fff"};${n.lineLimit === 1 ? "white-space:nowrap" : ""};${n.midt ? "text-align:center" : ""}">${esc(n.text)}</div>`;
    if (n.type === "billede") return `<div style="flex:none;width:${n.imageSize.width}px">${n.image.html}</div>`;
    if (n.type === "luft") return `<div style="${n.n == null ? "flex:1 1 0" : `flex:none;${lodret ? "height" : "width"}:${n.n}px`}"></div>`;
    const s = n.size;
    return `<div style="display:flex;position:relative;flex-direction:${n.lodret ? "column" : "row"};align-items:${n.lodret ? "stretch" : n.justering};gap:${n.spacing}px;${s?.width ? `width:${s.width}px;flex:none;` : lodret ? "" : n.lodret ? "flex:1;" : ""}${s?.height ? `height:${s.height}px;` : ""}">${n.backgroundImage ? `<div style="position:absolute;inset:0">${n.backgroundImage.html}</div>` : ""}${n.boern.map((x) => tegn(x, n.lodret)).join("")}</div>`;
  };
  return `<div class="w" style="box-sizing:border-box;width:${b}px;height:${h}px;padding:${(w.kant || [0, 0, 0, 0]).join("px ")}px;background:${w.backgroundColor?.css ?? "#333"};display:flex;flex-direction:column;overflow:hidden;border-radius:22px;line-height:1.2;font-family:Inter,system-ui,sans-serif">${w.boern.map((x) => tegn(x, true)).join("")}</div>`;
}
