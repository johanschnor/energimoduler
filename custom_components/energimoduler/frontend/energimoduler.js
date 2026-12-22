// Kortene til Home Assistant. Tallene kommer fra integrationen (websocket.py),
// og selve tegningen ligger i visning.js.

import { CSS, MODULER, tegn } from "./visning.js";

const FASTE = "energimoduler-faste-farver";
const laesFaste = () => { try { return localStorage.getItem(FASTE) === "1"; } catch { return false; } };

const SKEMA = {
  omraade: { name: "omraade", selector: { select: { mode: "dropdown", options: [{ value: "DK1", label: "DK1" }, { value: "DK2", label: "DK2" }] } } },
  titel: { name: "titel", selector: { text: {} } },
  mix: { name: "mix", default: true, selector: { boolean: {} } },
  noegletal: { name: "noegletal", default: true, selector: { boolean: {} } },
};
const NAVNE = {
  da: { omraade: "Prisområde", titel: "Overskrift", mix: "Vis produktionsmix", noegletal: "Vis nøgletal" },
  en: { omraade: "Price area", titel: "Title", mix: "Show production mix", noegletal: "Show key figures" },
};
const sidensSprog = () => (document.querySelector("home-assistant")?.hass?.language === "da" ? "da" : "en");

function lavKort(modul) {
  return class extends HTMLElement {
    #hass; #config = {}; #data = null; #afmeld = null; #forsoeg = 0; #ur = null; #html = "";
    #valg = { dag: 0, valgt: null, mere: false };
    #igen = () => this.#tegn(); // farvevalget gælder alle kort på siden

    static getStubConfig() { return {}; }
    static getConfigForm() {
      const felter = ["omraade", "titel", ...(modul === "mix" ? ["mix", "noegletal"] : [])];
      return { schema: felter.map((f) => SKEMA[f]), computeLabel: (f) => NAVNE[sidensSprog()][f.name] };
    }
    getCardSize() { return modul === "mix" ? 5 : 4; }
    getGridOptions() { return { columns: 12, min_columns: 6 }; }

    setConfig(config) {
      if (config.omraade && !["DK1", "DK2"].includes(config.omraade)) throw new Error("omraade: DK1 / DK2");
      const nytOmraade = config.omraade !== this.#config.omraade;
      this.#config = config;
      if (nytOmraade && this.#afmeld) { this.#stop(); this.#start(); }
      this.#tegn();
    }

    set hass(hass) {
      const [gammel, sprog] = [this.#hass, this.#hass?.language];
      this.#hass = hass;
      // hass sættes ved hver ændring i hele huset; kortet skal kun reagere på sit eget.
      if (!gammel) this.#start();
      if (sprog !== hass.language) this.#tegn();
    }

    connectedCallback() {
      if (!this.shadowRoot) {
        this.attachShadow({ mode: "open" }).innerHTML = `<style>:host{display:block}ha-card{overflow:hidden}${CSS}</style><ha-card></ha-card>`;
        this.shadowRoot.addEventListener("click", (e) => this.#klik(e));
      }
      // "Nu" og "i dag" flytter sig, også når der ikke kommer nye tal.
      this.#ur = setInterval(() => this.#tegn(), 60000);
      window.addEventListener(FASTE, this.#igen);
      this.#start();
      this.#tegn();
    }
    disconnectedCallback() { clearInterval(this.#ur); window.removeEventListener(FASTE, this.#igen); this.#stop(); }

    #start() {
      if (this.#afmeld || !this.#hass || !this.isConnected) return;
      const nr = ++this.#forsoeg;
      const besked = { type: "energimoduler/abonner", ...(this.#config.omraade && { omraade: this.#config.omraade }) };
      this.#afmeld = this.#hass.connection.subscribeMessage((d) => {
        if (nr !== this.#forsoeg) return;
        this.#data = d;
        this.#tegn();
      }, besked);
      this.#afmeld.catch(() => { if (nr === this.#forsoeg) { this.#afmeld = null; this.#data = { fejl: "ikke_sat_op" }; this.#tegn(); } });
    }
    #stop() {
      this.#forsoeg++;
      this.#afmeld?.then((f) => f()).catch(() => {});
      this.#afmeld = null;
    }

    #klik(e) {
      const k = e.target.closest?.("button");
      if (!k) return;
      const d = k.dataset;
      if (d.tid) this.#valg.valgt = this.#valg.valgt === d.tid ? null : d.tid;
      else if (d.dag) this.#valg = { ...this.#valg, dag: Number(d.dag), valgt: null };
      else if (d.mere !== undefined) this.#valg.mere = d.mere === "1";
      else if (d.faste !== undefined) {
        try { localStorage.setItem(FASTE, d.faste); } catch { /* privat vindue */ }
        window.dispatchEvent(new Event(FASTE));
      }
      // Tegningen laves forfra, så fokus skal tilbage på den samme knap.
      const vej = d.tid ? `[data-tid="${d.tid}"]` : d.dag ? `[data-dag="${d.dag}"]` : d.mere !== undefined ? "[data-mere]" : "[data-faste]";
      this.#tegn();
      this.shadowRoot.querySelector(vej)?.focus({ preventScroll: true });
    }

    #tegn() {
      const kort = this.shadowRoot?.querySelector("ha-card");
      if (!kort || !this.#hass) return;
      const { titel, mix, noegletal } = this.#config;
      const html = tegn(modul, this.#data, { sprog: this.#hass.language, titel, mix, noegletal, faste: laesFaste(), ...this.#valg });
      if (html === this.#html) return;
      this.#html = html;
      kort.innerHTML = html;
    }
  };
}

const BESKRIVELSE = {
  elpris: ["Elprisen i dag og i morgen som søjler, og de billigste timer.", "Today's and tomorrow's power price as bars, and the cheapest hours."],
  co2: ["CO₂ fra strømmen i dag og i morgen, og de grønneste timer.", "CO₂ from the power grid today and tomorrow, and the greenest hours."],
  mix: ["Hvor strømmen kommer fra, og fire nøgletal.", "Where the power comes from, and four key figures."],
};

window.customCards ||= [];
for (const modul of Object.keys(MODULER)) {
  const navn = `energimoduler-${modul}`;
  if (customElements.get(navn)) continue;
  customElements.define(navn, lavKort(modul));
  const da = navigator.language?.startsWith("da");
  window.customCards.push({
    type: navn,
    name: `Energimoduler: ${MODULER[modul][da ? "da" : "en"]}`,
    description: BESKRIVELSE[modul][da ? 0 : 1],
    preview: true,
    documentationURL: "https://github.com/johanschnor/energimoduler",
  });
}
