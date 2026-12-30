/** Names, order and colors. Colors belong to the entity, never to its position in a response. */
export type Entity = { id: string; label: string; color: string };

export const COLORS = {
  demand: "#3498F5", inflow: "#19D3C2", historical: "#A3B5C8", reservoir: "#38A0EB",
  spot: "#FFC42B", hydro: "#258BF0", thermal: "#F49A25",
} as const;

export const REGIONS: (Entity & { rivers: string[] })[] = [
  { id: "ANTIOQUIA", label: "Antioquia", color: "#3498F5", rivers: ["Ituango", "Nare"] },
  { id: "CENTRO", label: "Centro", color: "#19D3C2", rivers: ["El Quimbo", "Bogotá N.R."] },
  { id: "ORIENTE", label: "Oriente", color: "#F5A623", rivers: ["Total Guavio", "Batá"] },
  { id: "VALLE", label: "Valle", color: "#A378F5", rivers: [] },
  { id: "CARIBE", label: "Caribe", color: "#FF7284", rivers: [] },
  { id: "CALDAS", label: "Caldas", color: "#61D65B", rivers: [] },
];

/** GUAVIO, DESV. BATATAS and DESV. CHIVOR are left out: TOTAL GUAVIO already contains them. */
export const RIVERS: (Entity & { region: string })[] = [
  { id: "ITUANGO", label: "Ituango", color: "#3498F5", region: "Antioquia" },
  { id: "NARE CP", label: "Nare", color: "#F5A623", region: "Antioquia" },
  { id: "EL QUIMBO", label: "El Quimbo", color: "#19D3C2", region: "Centro" },
  { id: "BOGOTA N.R.", label: "Bogotá N.R.", color: "#FF7284", region: "Centro" },
  { id: "TOTAL GUAVIO", label: "Total Guavio", color: "#A378F5", region: "Oriente" },
  { id: "BATA", label: "Batá", color: "#61D65B", region: "Oriente" },
];

export const RESERVOIRS: Entity[] = [
  { id: "EL QUIMBO", label: "El Quimbo", color: "#3498F5" },
  { id: "GUAVIO", label: "Guavio", color: "#19D3C2" },
  { id: "PENOL", label: "Guatapé", color: "#F5A623" }, // XM's name for the Guatapé reservoir.
  { id: "ESMERALDA", label: "Esmeralda", color: "#A378F5" },
  { id: "TOPOCORO", label: "Topocoro", color: "#61D65B" },
];

/** Stacking order, bottom to top. */
export const TECHNOLOGIES: Entity[] = [
  { id: "hydro", label: "Hidráulica", color: COLORS.hydro },
  { id: "thermal", label: "Térmica", color: COLORS.thermal },
  { id: "solar", label: "Solar", color: "#F4DC51" },
  { id: "wind", label: "Eólica", color: "#24C5AE" },
  { id: "other", label: "Otras", color: "#9CA8C8" },
];

const TECHNOLOGY_IDS: Record<string, string> = {
  HIDRAULICA: "hydro", TERMICA: "thermal", SOLAR: "solar", EOLICA: "wind",
};

/** Cogeneration, UNKNOWN and any future category go to "other", so no energy is lost. */
export const technologyId = (technology: string) => TECHNOLOGY_IDS[technology.trim().toUpperCase()] ?? "other";
