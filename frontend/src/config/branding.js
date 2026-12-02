const env = import.meta.env;

const rawLogo = env.VITE_COMPANY_LOGO_URL || "";
const rasterDataUrl = /^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/i.test(rawLogo) && rawLogo.length <= 2_000_000;
const rasterWebUrl = /^https:\/\/.+\.(png|jpe?g|webp)(\?.*)?$/i.test(rawLogo);

export const BRANDING = {
  applicationName: env.VITE_APP_NAME || "Enterprise BI Analytics",
  companyName: env.VITE_COMPANY_NAME || "Enterprise Analytics",
  primaryColor: env.VITE_BRAND_PRIMARY || "#1E3A8A",
  accentColor: env.VITE_BRAND_ACCENT || "#0D9488",
  // Logo is deliberately deployment-provided as a raster image URL; user SVG uploads are not accepted here.
  logoUrl: rasterDataUrl || rasterWebUrl ? rawLogo : "",
};
