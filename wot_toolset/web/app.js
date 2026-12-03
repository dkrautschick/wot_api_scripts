"use strict";

/* All game data is put into the page with textContent, never as HTML:
   names come from files and from the API and must not be able to inject markup. */

const NATIONEN = {
  ussr: "UdSSR", germany: "Deutschland", usa: "USA", china: "China", france: "Frankreich",
  uk: "Großbritannien", japan: "Japan", czech: "Tschechoslowakei", sweden: "Schweden",
  poland: "Polen", italy: "Italien",
};
const TYPEN = {
  lightTank: "Leichter Panzer", mediumTank: "Mittlerer Panzer", heavyTank: "Schwerer Panzer",
  "AT-SPG": "Jagdpanzer", SPG: "Selbstfahrlafette",
};
const ROLLEN = {
  commander: "Kommandant", gunner: "Richtschütze", driver: "Fahrer",
  radioman: "Funker", loader: "Ladeschütze",
};
const MEISTER = { 1: "3. Klasse", 2: "2. Klasse", 3: "1. Klasse", 4: "Panzerass" };
const KATEGORIEN = {
  firepower: "Feuerkraft", survivability: "Überlebensfähigkeit",
  mobility: "Beweglichkeit", scouting: "Aufklärung",
};
const GERAETEART = { deluxe: "verbessert", trophy: "Beute", modernized: "experimentell" };
const ROEMISCH = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"];

const zustand = {
  state: null,
  garage: null,
  sortierung: { feld: "tier", absteigend: true },
  gewaehlt: null,
};

const $ = (id) => document.getElementById(id);

function el(tag, attrs, ...kinder) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const kind of kinder) {
    if (kind === null || kind === undefined) continue;
    node.append(kind);
  }
  return node;
}

function leeren(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

/* ---- Server ---------------------------------------------------------- */

async function hole(pfad) {
  const antwort = await fetch(pfad, { cache: "no-store" });
  const daten = await antwort.json();
  if (!antwort.ok) throw new Error(daten.error || "Anfrage fehlgeschlagen");
  return daten;
}

async function sende(pfad, inhalt) {
  const antwort = await fetch(pfad, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-WoT-Toolset": "1" },
    body: JSON.stringify(inhalt || {}),
  });
  const daten = await antwort.json();
  if (!antwort.ok) throw new Error(daten.error || "Anfrage fehlgeschlagen");
  return daten;
}

function melde(text, fehler) {
  const feld = $("meldung");
  feld.hidden = !text;
  feld.textContent = text || "";
  feld.classList.toggle("fehler", Boolean(fehler));
}

/* ---- Formatierung ---------------------------------------------------- */

function zahl(wert, stellen) {
  if (wert === null || wert === undefined) return "–";
  return Number(wert).toLocaleString("de-DE", {
    minimumFractionDigits: stellen || 0, maximumFractionDigits: stellen || 0,
  });
}

function zeitpunkt(sekunden) {
  if (!sekunden) return "";
  return new Date(sekunden * 1000).toLocaleString("de-DE", {
    day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

function stufe(wert) {
  return ROEMISCH[wert] || (wert ? String(wert) : "–");
}

function rollen(liste) {
  return (liste || []).map((r) => ROLLEN[r] || r).join(" / ");
}

function eingebaut(belegung) {
  return ((belegung || {}).installed || []);
}

function alleVorteile(mann) {
  const liste = (mann.skills || []).filter(Boolean).map((v) => ({ vorteil: v, rolle: null }));
  for (const [rolle, vorteile] of Object.entries(mann.bonusSkills || {})) {
    for (const v of vorteile || []) if (v) liste.push({ vorteil: v, rolle });
  }
  return liste;
}

function besatzungKurz(panzer) {
  const plaetze = panzer.crew || [];
  const besetzt = plaetze.filter((p) => p.tankman);
  const vorteile = besetzt.reduce((summe, p) => summe + alleVorteile(p.tankman).length, 0);
  return { plaetze: plaetze.length, besetzt: besetzt.length, vorteile };
}

/* ---- Panzerliste ----------------------------------------------------- */

function suchtext(panzer) {
  const teile = [panzer.name, panzer.shortName, panzer.tag];
  for (const schluessel of ["equipment", "consumables", "directives"]) {
    for (const teil of eingebaut(panzer[schluessel])) if (teil) teile.push(teil.name);
  }
  for (const platz of panzer.crew || []) {
    if (!platz.tankman) continue;
    teile.push(platz.tankman.name);
    for (const { vorteil } of alleVorteile(platz.tankman)) teile.push(vorteil.name);
  }
  return teile.filter(Boolean).join(" ").toLowerCase();
}

function gefiltert() {
  const suche = $("f-suche").value.trim().toLowerCase();
  const nation = $("f-nation").value;
  const stufeWert = $("f-stufe").value;
  const typ = $("f-typ").value;
  const premium = $("f-premium").checked;
  return (zustand.garage ? zustand.garage.vehicles : []).filter((p) => {
    if (nation && p.nation !== nation) return false;
    if (stufeWert && String(p.tier) !== stufeWert) return false;
    if (typ && p.type !== typ) return false;
    if (premium && !p.isPremium) return false;
    if (suche && !suchtext(p).includes(suche)) return false;
    return true;
  });
}

function sortierwert(panzer, feld) {
  switch (feld) {
    case "battles": return (panzer.stats || {}).battles;
    case "winRate": return (panzer.stats || {}).winRate;
    case "nation": return NATIONEN[panzer.nation] || panzer.nation || "";
    case "type": return TYPEN[panzer.type] || panzer.type || "";
    case "perks": return panzer.inClient ? besatzungKurz(panzer).vorteile : null;
    case "name": return (panzer.name || "").toLowerCase();
    default: return panzer[feld];
  }
}

function sortiert(liste) {
  const { feld, absteigend } = zustand.sortierung;
  const richtung = absteigend ? -1 : 1;
  return liste.slice().sort((a, b) => {
    const x = sortierwert(a, feld);
    const y = sortierwert(b, feld);
    // Missing values always go to the end, whatever the direction.
    const xFehlt = x === null || x === undefined;
    const yFehlt = y === null || y === undefined;
    if (xFehlt || yFehlt) return xFehlt === yFehlt ? 0 : (xFehlt ? 1 : -1);
    if (x < y) return -richtung;
    if (x > y) return richtung;
    return (a.name || "").localeCompare(b.name || "", "de");
  });
}

function zeichnePanzer() {
  const liste = sortiert(gefiltert());
  const koerper = document.querySelector("#panzertabelle tbody");
  leeren(koerper);
  for (const panzer of liste) {
    const stats = panzer.stats || {};
    const nameZelle = el("td", { class: "name" + (panzer.isPremium ? " premium" : "") }, panzer.name || "?");
    if (panzer.isPremium) nameZelle.append(el("span", { class: "marke", text: "Premium" }));
    if (!panzer.inApi && zustand.garage.sources.api) nameZelle.append(el("span", { class: "marke warn", text: "nur im Client" }));

    let ausruestung;
    let besatzung;
    if (panzer.inClient) {
      ausruestung = el("ul", { class: "zeilen" });
      const teile = eingebaut(panzer.equipment);
      if (!teile.length) ausruestung.append(el("li", { class: "frei", text: "–" }));
      for (const teil of teile) {
        ausruestung.append(el("li", { class: teil ? null : "frei", text: teil ? teil.name : "frei" }));
      }
      const kurz = besatzungKurz(panzer);
      besatzung = el("ul", { class: "zeilen" },
        el("li", { class: kurz.besetzt < kurz.plaetze ? "warn" : null, text: kurz.besetzt + " von " + kurz.plaetze + " besetzt" }),
        el("li", { text: kurz.vorteile === 1 ? "1 Vorteil" : kurz.vorteile + " Vorteile" }));
    } else {
      ausruestung = el("span", { class: "frei", text: "nur mit Client-Mod" });
      besatzung = el("span", { class: "frei", text: "–" });
    }

    const zeile = el("tr", { tabindex: "0", "aria-selected": String(panzer.id === zustand.gewaehlt) },
      el("td", { class: "zahl stufe", text: stufe(panzer.tier) }),
      el("td", { text: NATIONEN[panzer.nation] || panzer.nation || "–" }),
      nameZelle,
      el("td", { text: TYPEN[panzer.type] || panzer.type || "–" }),
      el("td", { class: "zahl", text: zahl(stats.battles) }),
      el("td", { class: "zahl", text: stats.winRate === null || stats.winRate === undefined ? "–" : zahl(stats.winRate, 1) + " %" }),
      el("td", {}, ausruestung),
      el("td", {}, besatzung));
    const waehle = () => { zustand.gewaehlt = panzer.id; zeichnePanzer(); zeichneDetail(); };
    zeile.addEventListener("click", waehle);
    zeile.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); waehle(); } });
    koerper.append(zeile);
  }

  for (const kopf of document.querySelectorAll("#panzertabelle th[data-sort]")) {
    const aktiv = kopf.dataset.sort === zustand.sortierung.feld;
    if (aktiv) kopf.setAttribute("aria-sort", zustand.sortierung.absteigend ? "descending" : "ascending");
    else kopf.removeAttribute("aria-sort");
  }

  const gesamt = zustand.garage ? zustand.garage.vehicles.length : 0;
  $("anzahl").textContent = gesamt ? liste.length + " von " + gesamt + " Panzern" : "";
  zeichneLeer(gesamt, liste.length);
}

function zeichneLeer(gesamt, sichtbar) {
  const feld = $("leer");
  leeren(feld);
  feld.hidden = sichtbar > 0;
  if (sichtbar > 0) return;
  if (gesamt > 0) {
    feld.append(el("p", { text: "Kein Panzer passt zu diesem Filter." }));
    return;
  }
  const angemeldet = zustand.state && zustand.state.auth.loggedIn;
  const hatId = zustand.state && zustand.state.settings.application_id;
  feld.append(
    el("h2", { text: "Noch keine Garagendaten" }),
    el("p", { text: "Es gibt zwei Quellen. Jede funktioniert für sich; zusammen ergeben sie das ganze Bild." }),
    el("ol", {},
      el("li", { text: hatId
        ? "Application ID ist eingetragen."
        : "Trage unter „Einstellungen“ deine Application ID ein." }),
      el("li", { text: angemeldet
        ? "Du bist angemeldet. Wähle „Aus API laden“ für Panzerliste und Statistik."
        : "Melde dich unter „Einstellungen“ bei Wargaming an und wähle dann „Aus API laden“." }),
      el("li", { text: "Für Ausrüstung, Verbrauchsmaterial und Besatzung: Installiere den Client-Mod und öffne im Spiel einmal die Garage. Danach „Export neu einlesen“." })));
}

/* ---- Detail ---------------------------------------------------------- */

function platzliste(teile, slots) {
  const liste = el("ul", { class: "plaetze" });
  teile.forEach((teil, index) => {
    const slot = (slots || [])[index];
    const kategorien = slot ? (slot.categories || []).map((k) => KATEGORIEN[k] || k).join(", ") : "";
    let art = kategorien ? "Platz: " + kategorien : "";
    if (teil && teil.kind && GERAETEART[teil.kind]) art = GERAETEART[teil.kind] + (art ? ", " + art : "");
    if (teil && teil.count !== undefined && teil.count !== null) art = zahl(teil.count) + " Stück";
    liste.append(el("li", {},
      el("span", { class: teil ? null : "frei", text: teil ? (teil.name || teil.tag || "?") : "frei" }),
      art ? el("span", { class: "art", text: art }) : null));
  });
  if (!teile.length) liste.append(el("li", { class: "frei", text: "nichts eingebaut" }));
  return liste;
}

function abschnitt(detail, titel, belegung, slots) {
  detail.append(el("h3", { text: titel }), platzliste(eingebaut(belegung), slots));
  const saetze = (belegung || {}).setups || [];
  if (saetze.length < 2) return;
  saetze.forEach((satz, index) => {
    if (index === (belegung.active || 0)) return;
    detail.append(el("div", { class: "satz" },
      el("span", { text: "Belegung " + (index + 1) + " (nicht aktiv)" }), platzliste(satz, slots)));
  });
}

function mannBlock(platz) {
  const block = el("div", { class: "mann" });
  const mann = platz.tankman;
  block.append(el("div", { class: "rolle", text: rollen(platz.roles) || (mann ? ROLLEN[mann.role] || mann.role : "") }));
  if (!mann) {
    block.append(el("div", { class: "warn", text: "Platz unbesetzt" }));
    return block;
  }
  block.append(el("strong", { text: mann.name || "?" }));
  let wirkung = mann.currentVehicleSkillsEfficiency;
  if (wirkung === null || wirkung === undefined) wirkung = mann.skillsEfficiency;
  const zusatz = [];
  if (wirkung !== null && wirkung !== undefined) zusatz.push("Wirkung der Vorteile " + zahl(wirkung * 100) + " %");
  if (mann.nativeVehicle && mann.nativeVehicle.name) zusatz.push("ausgebildet für " + mann.nativeVehicle.name);
  if (mann.newSkillsCount) zusatz.push(mann.newSkillsCount + " Vorteil(e) noch nicht gewählt");
  if (zusatz.length) block.append(el("div", { class: "klein", text: zusatz.join(", ") }));

  const liste = el("ul", { class: "vorteile" });
  for (const { vorteil, rolle } of alleVorteile(mann)) {
    const stand = Math.max(0, Math.min(100, vorteil.level === null || vorteil.level === undefined ? 100 : vorteil.level));
    const balken = el("span", { class: "balken" + (stand >= 100 ? " voll" : ""), title: stand + " %" }, el("i"));
    balken.firstChild.style.width = stand + "%";
    let name = vorteil.name || vorteil.tag || "?";
    if (rolle) name += " (als " + (ROLLEN[rolle] || rolle) + ")";
    if (vorteil.isFree) name += ", gratis";
    if (stand < 100) name += ", " + stand + " %";
    liste.append(el("li", {}, el("span", { text: name }), balken));
  }
  if (!liste.children.length) liste.append(el("li", { class: "frei", text: "keine Vorteile gelernt" }));
  block.append(liste);
  return block;
}

function zeichneDetail() {
  const detail = $("detail");
  leeren(detail);
  const panzer = zustand.garage && zustand.garage.vehicles.find((p) => p.id === zustand.gewaehlt);
  detail.hidden = !panzer;
  if (!panzer) return;

  const zu = el("button", { type: "button", class: "schliessen", "aria-label": "Detail schließen", text: "×" });
  zu.addEventListener("click", () => { zustand.gewaehlt = null; zeichnePanzer(); zeichneDetail(); });
  const stats = panzer.stats || {};
  detail.append(zu,
    el("h2", { text: panzer.name || "?" }),
    el("p", { class: "klein", text: ["Stufe " + stufe(panzer.tier), NATIONEN[panzer.nation] || panzer.nation,
      TYPEN[panzer.type] || panzer.type, panzer.isPremium ? "Premium" : null].filter(Boolean).join(", ") }),
    el("div", { class: "kennwerte" },
      el("div", {}, el("b", { text: zahl(stats.battles) }), el("span", { text: "Gefechte" })),
      el("div", {}, el("b", { text: stats.winRate === null || stats.winRate === undefined ? "–" : zahl(stats.winRate, 1) + " %" }), el("span", { text: "Siegrate" })),
      el("div", {}, el("b", { text: zahl(stats.avgDamage) }), el("span", { text: "Ø Schaden" })),
      el("div", {}, el("b", { text: zahl(stats.avgXP) }), el("span", { text: "Ø Erfahrung" })),
      el("div", {}, el("b", { text: MEISTER[stats.markOfMastery] || "–" }), el("span", { text: "Meisterabzeichen" })),
      el("div", {}, el("b", { text: stats.marksOnGun === null || stats.marksOnGun === undefined ? "–" : String(stats.marksOnGun) }), el("span", { text: "Auszeichnungsmarken" }))));

  if (!panzer.inClient) {
    detail.append(el("h3", { text: "Ausrüstung und Besatzung" }),
      el("p", { class: "klein", text: "Diese Angaben liefert nur der Client-Mod. Die Wargaming-API gibt sie nicht heraus. Installiere den Mod und öffne im Spiel die Garage." }));
    return;
  }

  abschnitt(detail, "Ausrüstung", panzer.equipment, panzer.equipmentSlots);
  abschnitt(detail, "Verbrauchsmaterial", panzer.consumables);
  abschnitt(detail, "Direktive", panzer.directives);
  abschnitt(detail, "Munition", panzer.shells);

  detail.append(el("h3", { text: "Besatzung" }));
  const plaetze = panzer.crew || [];
  if (!plaetze.length) detail.append(el("p", { class: "frei", text: "Keine Besatzungsdaten." }));
  for (const platz of plaetze) detail.append(mannBlock(platz));

  const module = panzer.modules || {};
  const namen = [["Kanone", module.gun], ["Turm", module.turret], ["Motor", module.engine],
    ["Fahrwerk", module.chassis], ["Funkgerät", module.radio]].filter((m) => m[1]);
  if (namen.length) {
    detail.append(el("h3", { text: "Module" }));
    const liste = el("ul", { class: "plaetze" });
    for (const [art, modul] of namen) {
      liste.append(el("li", {}, el("span", { text: modul.name || modul.tag || "?" }), el("span", { class: "art", text: art })));
    }
    detail.append(liste);
  }
}

/* ---- Besatzung ------------------------------------------------------- */

function alleBesatzung() {
  const liste = [];
  if (!zustand.garage) return liste;
  for (const panzer of zustand.garage.vehicles) {
    for (const platz of panzer.crew || []) {
      if (platz.tankman) liste.push({ mann: platz.tankman, panzer, rollen: platz.roles });
    }
  }
  for (const mann of zustand.garage.barracks || []) liste.push({ mann, panzer: null, rollen: [mann.role] });
  return liste;
}

function zeichneBesatzung() {
  const suche = $("b-suche").value.trim().toLowerCase();
  const nurKaserne = $("b-kaserne").checked;
  const alle = alleBesatzung();
  const liste = alle.filter((eintrag) => {
    if (nurKaserne && eintrag.panzer) return false;
    if (!suche) return true;
    const text = [eintrag.mann.name, eintrag.panzer ? eintrag.panzer.name : "Kaserne",
      (eintrag.mann.nativeVehicle || {}).name]
      .concat(alleVorteile(eintrag.mann).map((v) => v.vorteil.name)).filter(Boolean).join(" ").toLowerCase();
    return text.includes(suche);
  });
  const koerper = document.querySelector("#besatzungstabelle tbody");
  leeren(koerper);
  for (const { mann, panzer, rollen: plaetze } of liste) {
    const vorteile = el("ul", { class: "zeilen" });
    for (const { vorteil, rolle } of alleVorteile(mann)) {
      let text = vorteil.name || vorteil.tag || "?";
      if (rolle) text += " (als " + (ROLLEN[rolle] || rolle) + ")";
      if (vorteil.level !== null && vorteil.level !== undefined && vorteil.level < 100) text += ", " + vorteil.level + " %";
      vorteile.append(el("li", { text }));
    }
    if (!vorteile.children.length) vorteile.append(el("li", { class: "frei", text: "keine" }));
    let wirkung = mann.currentVehicleSkillsEfficiency;
    if (wirkung === null || wirkung === undefined) wirkung = mann.skillsEfficiency;
    koerper.append(el("tr", {},
      el("td", { class: panzer ? null : "frei" }, panzer ? (panzer.name || "?") : "Kaserne",
        !panzer && mann.nativeVehicle && mann.nativeVehicle.name
          ? el("div", { class: "klein", text: "ausgebildet für " + mann.nativeVehicle.name }) : null),
      el("td", { text: rollen(plaetze) }),
      el("td", { class: "name", text: mann.name || "?" }),
      el("td", { class: "zahl", text: wirkung === null || wirkung === undefined ? "–" : zahl(wirkung * 100) + " %" }),
      el("td", {}, vorteile)));
  }
  $("b-anzahl").textContent = alle.length ? liste.length + " von " + alle.length + " Besatzungsmitgliedern" : "";
  const leer = $("b-leer");
  leeren(leer);
  leer.hidden = liste.length > 0;
  if (!liste.length) {
    leer.append(el("p", { text: alle.length
      ? "Kein Besatzungsmitglied passt zu diesem Filter."
      : "Besatzungsdaten liefert nur der Client-Mod. Installiere ihn und öffne im Spiel die Garage." }));
  }
}

/* ---- Depot ----------------------------------------------------------- */

function zeichneDepot() {
  const feld = $("depot");
  leeren(feld);
  const depot = (zustand.garage && zustand.garage.depot) || {};
  const gruppen = [["Ausrüstung", depot.equipment], ["Verbrauchsmaterial", depot.consumables], ["Direktiven", depot.directives]];
  if (!gruppen.some((g) => g[1])) {
    feld.append(el("section", {}, el("p", { text: "Den Depotbestand liefert nur der Client-Mod. Installiere ihn und öffne im Spiel die Garage." })));
    return;
  }
  for (const [titel, teile] of gruppen) {
    feld.append(el("section", {}, el("h2", { text: titel }), platzliste(teile || [])));
  }
}

/* ---- Daten ----------------------------------------------------------- */

const ZEILEN_GRENZE = 300;
const daten = { liste: [], id: null, tabelle: null, sichtbar: null, sortierung: null };

function zellentext(wert, typ, schluessel) {
  if (wert === null || wert === undefined || wert === "") return "";
  if (/(^id|Id)$/.test(schluessel || "")) return String(wert);   // identifiers get no thousands separator
  if (typ === "bool" || typeof wert === "boolean") return wert ? "ja" : "nein";
  if (typ === "date" && typeof wert === "number") return zeitpunkt(wert);
  if (typeof wert === "number") {
    return wert.toLocaleString("de-DE", { maximumFractionDigits: 2 });
  }
  return String(wert);
}

function zellentyp(zeile, spalte) {
  return spalte.key === "value" && zeile._type ? zeile._type : spalte.type;
}

function datenZeilen() {
  const tabelle = daten.tabelle;
  const suche = $("d-suche").value.trim().toLowerCase();
  let zeilen = tabelle.rows;
  if (suche) {
    zeilen = zeilen.filter((zeile) => tabelle.columns
      .map((spalte) => zeile[spalte.key]).filter((w) => w !== null && w !== undefined)
      .join(" ").toLowerCase().includes(suche));
  }
  if (daten.sortierung) {
    const { key, absteigend } = daten.sortierung;
    const richtung = absteigend ? -1 : 1;
    zeilen = zeilen.slice().sort((a, b) => {
      const x = a[key];
      const y = b[key];
      const xFehlt = x === null || x === undefined || x === "";
      const yFehlt = y === null || y === undefined || y === "";
      if (xFehlt || yFehlt) return xFehlt === yFehlt ? 0 : (xFehlt ? 1 : -1);
      if (typeof x === "number" && typeof y === "number") return (x - y) * richtung;
      return String(x).localeCompare(String(y), "de", { numeric: true }) * richtung;
    });
  }
  return zeilen;
}

function zeichneDatentabelle() {
  const tabelle = daten.tabelle;
  if (!tabelle) return;
  const spalten = tabelle.columns.filter((spalte) => daten.sichtbar.has(spalte.key));
  const zeilen = datenZeilen();

  const kopf = document.querySelector("#datentabelle thead tr");
  leeren(kopf);
  for (const spalte of spalten) {
    const zelle = el("th", { scope: "col", class: spalte.type === "number" ? "zahl" : null, text: spalte.label });
    if (daten.sortierung && daten.sortierung.key === spalte.key) {
      zelle.setAttribute("aria-sort", daten.sortierung.absteigend ? "descending" : "ascending");
    }
    zelle.addEventListener("click", () => {
      const gleiche = daten.sortierung && daten.sortierung.key === spalte.key;
      daten.sortierung = { key: spalte.key, absteigend: gleiche ? !daten.sortierung.absteigend : spalte.type === "number" };
      zeichneDatentabelle();
    });
    kopf.append(zelle);
  }

  const koerper = document.querySelector("#datentabelle tbody");
  leeren(koerper);
  for (const zeile of zeilen.slice(0, ZEILEN_GRENZE)) {
    const tr = el("tr");
    for (const spalte of spalten) {
      const typ = zellentyp(zeile, spalte);
      const text = zellentext(zeile[spalte.key], typ, spalte.key);
      tr.append(el("td", { class: typ === "number" && typeof zeile[spalte.key] === "number" ? "zahl" : null, text, title: text.length > 40 ? text : null }));
    }
    koerper.append(tr);
  }

  let anzahl = zeilen.length + " von " + tabelle.rows.length + " Zeilen";
  if (zeilen.length > ZEILEN_GRENZE) anzahl += ", angezeigt werden die ersten " + ZEILEN_GRENZE + ". Der Export enthält alle.";
  $("d-anzahl").textContent = anzahl;

  const parameter = new URLSearchParams();
  const suche = $("d-suche").value.trim();
  if (suche) parameter.set("q", suche);
  if (spalten.length !== tabelle.columns.length) parameter.set("cols", spalten.map((s) => s.key).join(","));
  const anhang = parameter.toString();
  $("d-csv").href = "/export/daten/" + encodeURIComponent(tabelle.id) + ".csv" + (anhang ? "?" + anhang : "");
  $("d-csv").setAttribute("download", tabelle.id + ".csv");
}

function zeichneSpaltenwahl() {
  const feld = $("d-spalten");
  leeren(feld);
  const setze = (alle) => {
    daten.sichtbar = new Set(alle ? daten.tabelle.columns.map((s) => s.key) : []);
    zeichneSpaltenwahl();
    zeichneDatentabelle();
  };
  const alle = el("button", { type: "button", text: "Alle" });
  alle.addEventListener("click", () => setze(true));
  const keine = el("button", { type: "button", text: "Keine" });
  keine.addEventListener("click", () => setze(false));
  feld.append(el("div", { class: "alle" }, alle, keine));
  for (const spalte of daten.tabelle.columns) {
    const haken = el("input", { type: "checkbox", checked: daten.sichtbar.has(spalte.key) });
    haken.addEventListener("change", () => {
      if (haken.checked) daten.sichtbar.add(spalte.key); else daten.sichtbar.delete(spalte.key);
      zeichneDatentabelle();
    });
    feld.append(el("label", {}, haken, spalte.label));
  }
}

async function waehleTabelle(id) {
  daten.id = id;
  for (const knopf of document.querySelectorAll("#tabellenliste button")) {
    knopf.setAttribute("aria-current", String(knopf.dataset.id === id));
  }
  const tabelle = await hole("/api/datasets/" + encodeURIComponent(id));
  if (daten.id !== id) return;                       // another table was chosen meanwhile
  daten.tabelle = tabelle;
  daten.sichtbar = new Set(tabelle.columns.map((s) => s.key));
  daten.sortierung = null;
  $("d-suche").value = "";
  $("d-titel").textContent = tabelle.title;
  $("d-beschreibung").textContent = tabelle.description + " Quelle: " + tabelle.source + ".";
  $("d-inhalt").hidden = false;
  zeichneSpaltenwahl();
  zeichneDatentabelle();
}

async function ladeDaten() {
  daten.liste = await hole("/api/datasets");
  const liste = $("tabellenliste");
  leeren(liste);
  for (const tabelle of daten.liste) {
    const knopf = el("button", { type: "button", "data-id": tabelle.id },
      el("span", { text: tabelle.title }), el("span", { text: zahl(tabelle.rowCount) }));
    knopf.addEventListener("click", () => waehleTabelle(tabelle.id).catch((fehler) => melde(fehler.message, true)));
    liste.append(el("li", {}, knopf));
  }
  const leer = $("d-leer");
  leeren(leer);
  leer.hidden = daten.liste.length > 0;
  document.querySelector(".tabellenliste").hidden = daten.liste.length === 0;
  if (!daten.liste.length) {
    $("d-inhalt").hidden = true;
    leer.append(el("h2", { text: "Noch keine Daten" }),
      el("p", { text: "Lade die Garage aus der API oder lies den Export des Client-Mods ein. Danach stehen hier alle Angaben als Tabellen bereit." }));
    return;
  }
  const noch = daten.liste.some((t) => t.id === daten.id) ? daten.id : daten.liste[0].id;
  await waehleTabelle(noch);
}

/* ---- Kopf, Quellen, Einstellungen ------------------------------------ */

function fuelleAuswahl(select, werte, beschriftung, behalteErste) {
  const gewaehlt = select.value;
  while (select.options.length > (behalteErste ? 1 : 0)) select.remove(select.options.length - 1);
  for (const wert of werte) select.append(el("option", { value: wert, text: beschriftung(wert) }));
  select.value = gewaehlt;
}

function zeichneRahmen() {
  const state = zustand.state;
  const garage = zustand.garage;
  if (!state || !garage) return;

  $("konto").textContent = garage.account.name || (state.auth.loggedIn ? state.auth.nickname : "") || "";

  const api = garage.sources.api;
  $("quelle-api").classList.toggle("an", Boolean(api));
  $("api-stand").textContent = api
    ? api.vehicles + " Panzer, Stand " + zeitpunkt(api.fetchedAt)
    : (state.auth.loggedIn ? "angemeldet, noch nicht geladen" : "nicht angemeldet");

  const client = garage.sources.client;
  $("quelle-client").classList.toggle("an", Boolean(client));
  $("quelle-client").classList.toggle("fehler", Boolean(state.clientExport.error));
  $("client-stand").textContent = client
    ? client.vehicles + " Panzer, Stand " + zeitpunkt(client.exportedAt) + (client.version ? ", Client " + client.version.trim() : "")
    : (state.clientExport.error || "kein Export gefunden");

  const hinweise = [];
  if (state.auth.lastError) hinweise.push(state.auth.lastError);
  if (api && api.truncated) hinweise.push("Die API hat die Garagenliste nicht geliefert; die Panzerliste aus der API kann bei 100 abgeschnitten sein.");
  if (api && api.errors && api.errors.length) hinweise.push("Einige Zusatzdaten konnte die API nicht liefern: " + api.errors.join("; ") + ".");
  if (garage.accountMismatch) hinweise.push("API und Client-Export gehören zu verschiedenen Konten.");
  if (garage.onlyInApi.length) {
    const n = garage.onlyInApi.length;
    hinweise.push((n === 1 ? "1 Panzer steht in der API, fehlt" : n + " Panzer stehen in der API, fehlen")
      + " aber im Client-Export. Öffne im Spiel die Garage, damit der Export aktuell ist.");
  }
  if (client && client.errors.length) {
    const n = client.errors.length;
    hinweise.push("Der Mod konnte " + (n === 1 ? "einen Eintrag" : n + " Einträge")
      + " nicht vollständig lesen. Nach einem Spiel-Update kann eine neue Mod-Version nötig sein.");
  }
  melde(hinweise.join(" "), Boolean(state.auth.lastError || garage.accountMismatch));

  const panzer = garage.vehicles;
  fuelleAuswahl($("f-nation"), [...new Set(panzer.map((p) => p.nation).filter(Boolean))].sort(), (n) => NATIONEN[n] || n, true);
  fuelleAuswahl($("f-stufe"), [...new Set(panzer.map((p) => p.tier).filter(Boolean))].sort((a, b) => b - a).map(String), (s) => stufe(Number(s)), true);
  fuelleAuswahl($("f-typ"), [...new Set(panzer.map((p) => p.type).filter(Boolean))].sort(), (t) => TYPEN[t] || t, true);

  // Settings form: only fill it while the user is not typing in it.
  if (!$("einstellungen-form").contains(document.activeElement)) {
    $("e-appid").value = state.settings.application_id;
    fuelleAuswahl($("e-region"), state.realms, (r) => r.toUpperCase());
    $("e-region").value = state.settings.realm;
    fuelleAuswahl($("e-sprache"), state.languages, (s) => s);
    $("e-sprache").value = state.settings.language;
    $("e-export").value = state.settings.client_export_path;
    $("e-spiel").value = state.settings.game_dir;
  }
  $("e-suchorte").textContent = state.clientExport.found
    ? "Verwendet wird: " + state.clientExport.path
    : "Automatisch gesucht wird in: " + state.clientExport.searched.join(" und ");
  $("anmeldestatus").textContent = state.auth.loggedIn
    ? "Angemeldet als " + (state.auth.nickname || state.auth.accountId) + ", gültig bis " + zeitpunkt(state.auth.expiresAt) + "."
    : "Nicht angemeldet.";
  $("abmelden").hidden = !state.auth.loggedIn;
  $("anmelden").textContent = state.auth.loggedIn ? "Neu anmelden" : "Bei Wargaming anmelden";
}

function zeichneAlles() {
  zeichneRahmen();
  zeichnePanzer();
  zeichneDetail();
  zeichneBesatzung();
  zeichneDepot();
}

async function ladeAlles() {
  const [state, garage] = await Promise.all([hole("/api/state"), hole("/api/garage")]);
  zustand.state = state;
  zustand.garage = garage;
  zeichneAlles();
  await ladeDaten();
}

async function mitSperre(knopf, arbeit) {
  knopf.disabled = true;
  try {
    await arbeit();
  } catch (fehler) {
    melde(fehler.message, true);
  } finally {
    knopf.disabled = false;
  }
}

function zeigeAnsicht(name) {
  for (const knopf of document.querySelectorAll(".reiter button")) {
    knopf.setAttribute("aria-pressed", String(knopf.dataset.ansicht === name));
  }
  for (const ansicht of document.querySelectorAll(".ansicht")) {
    ansicht.hidden = ansicht.id !== "ansicht-" + name;
  }
}

function starte() {
  for (const knopf of document.querySelectorAll(".reiter button")) {
    knopf.addEventListener("click", () => zeigeAnsicht(knopf.dataset.ansicht));
  }
  for (const id of ["f-suche", "f-nation", "f-stufe", "f-typ", "f-premium"]) {
    $(id).addEventListener("input", zeichnePanzer);
  }
  $("filter").addEventListener("submit", (e) => e.preventDefault());
  for (const id of ["b-suche", "b-kaserne"]) $(id).addEventListener("input", zeichneBesatzung);
  $("d-suche").addEventListener("input", zeichneDatentabelle);
  $("d-filter").addEventListener("submit", (e) => e.preventDefault());

  for (const kopf of document.querySelectorAll("#panzertabelle th[data-sort]")) {
    kopf.addEventListener("click", () => {
      const feld = kopf.dataset.sort;
      if (zustand.sortierung.feld === feld) zustand.sortierung.absteigend = !zustand.sortierung.absteigend;
      else zustand.sortierung = { feld, absteigend: feld !== "name" && feld !== "nation" && feld !== "type" };
      zeichnePanzer();
    });
  }

  $("api-laden").addEventListener("click", (e) => mitSperre(e.currentTarget, async () => {
    zustand.garage = await sende("/api/refresh");
    zustand.state = await hole("/api/state");
    zeichneAlles();
    await ladeDaten();
  }));
  $("client-laden").addEventListener("click", (e) => mitSperre(e.currentTarget, ladeAlles));

  $("einstellungen-form").addEventListener("submit", (e) => {
    e.preventDefault();
    mitSperre(e.submitter || e.currentTarget.querySelector("button"), async () => {
      await sende("/api/settings", {
        application_id: $("e-appid").value,
        realm: $("e-region").value,
        language: $("e-sprache").value,
        client_export_path: $("e-export").value,
        game_dir: $("e-spiel").value,
      });
      document.activeElement.blur();
      await ladeAlles();
      melde("Einstellungen gespeichert.");
    });
  });
  $("token-form").addEventListener("submit", (e) => {
    e.preventDefault();
    mitSperre(e.submitter || e.currentTarget.querySelector("button"), async () => {
      await sende("/api/token", { access_token: $("e-token").value });
      $("e-token").value = "";
      await ladeAlles();
      melde("Zugangsschlüssel gespeichert.");
    });
  });
  $("abmelden").addEventListener("click", (e) => mitSperre(e.currentTarget, async () => {
    await sende("/api/logout");
    await ladeAlles();
    melde("Abgemeldet.");
  }));

  ladeAlles().catch((fehler) => melde(fehler.message, true));
}

starte();
