export const DASHBOARD_THEMES = {
  "Corporate Light": { background: "#F3F6FA", surface: "#FFFFFF", text: "#172033", muted: "#64748B", border: "#DCE3EC", accent: "#2563EB", palette: "Corporate Blue", appearance: "light" },
  "Executive Dark": { background: "#0B1220", surface: "#111C2E", text: "#E6EDF7", muted: "#A8B5C8", border: "#26364D", accent: "#22D3EE", palette: "Executive Purple", appearance: "dark" },
  "BOC Banking": { background: "#F7F5EF", surface: "#FFFFFF", text: "#171717", muted: "#64748B", border: "#E6DDBA", accent: "#CA8A04", palette: "BOC Banking", appearance: "light" },
  "Modern Analytics": { background: "#F1F7F5", surface: "#FFFFFF", text: "#12312A", muted: "#58736B", border: "#D5E6DF", accent: "#10B981", palette: "Modern Analytics", appearance: "light" },
  "Minimal Professional": { background: "#F7F8FA", surface: "#FFFFFF", text: "#202833", muted: "#6B7280", border: "#E5E7EB", accent: "#475569", palette: "Corporate Blue", appearance: "light" },
  "High Contrast": { background: "#FFFFFF", surface: "#FFFFFF", text: "#111111", muted: "#333333", border: "#111111", accent: "#0072B2", palette: "High Contrast", appearance: "light" },
  "Custom Company Theme": { background: "#F4F6F8", surface: "#FFFFFF", text: "#18212F", muted: "#64748B", border: "#D7DEE8", accent: "#2563EB", palette: "Corporate Blue", appearance: "light" },
};

export const THEME_NAMES = Object.keys(DASHBOARD_THEMES);

export function resolveDashboardTheme(config = {}) {
  const base = DASHBOARD_THEMES[config.name] || DASHBOARD_THEMES["Corporate Light"];
  return { ...base, ...(config.custom || {}), palette: config.palette || base.palette };
}
