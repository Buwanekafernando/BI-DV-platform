const nextFrame = () => new Promise(resolve => requestAnimationFrame(() => resolve()));

export function synchronizePresentationMode(currentState, fullscreenElement, dashboardElement) {
  if (fullscreenElement === dashboardElement) return true;
  if (fullscreenElement == null) return false;
  return currentState;
}

export async function waitForDashboardCharts(container, { timeoutMs = 30000, pollMs = 100, expectedComponentIds } = {}) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const components = [...container.querySelectorAll('[data-component-kind="chart"]')];
    const componentIds = [...container.querySelectorAll("[data-component-id]")].map(component => component.dataset.componentId);
    const presentIds = new Set(componentIds);
    const duplicateId = componentIds.find((id, index) => componentIds.indexOf(id) !== index);
    if (duplicateId) throw new Error(`Dashboard component ID ${duplicateId} is duplicated. Correct the dashboard component identity and retry the export.`);
    const missingIds = (expectedComponentIds || []).filter(id => !presentIds.has(String(id)));
    if (missingIds.length) throw new Error(`Dashboard component ${missingIds[0]} is missing from the current dashboard draft. Retry after the editor has closed.`);
    const textComponent = [...container.querySelectorAll('[data-component-kind="text"]')].find(component => !component.querySelector(".dashboard-text-component"));
    if (textComponent) throw new Error(`${textComponent.dataset.componentTitle || textComponent.dataset.componentId || "A text component"} is not ready for export.`);
    const charts = components.map(component => component.querySelector("[data-export-state]"));
    const missing = charts.findIndex(chart => !chart);
    if (missing >= 0 && !components[missing].querySelector(".dashboard-component-state")) {
      throw new Error(`${components[missing].dataset.componentTitle || "A chart"} is not mounted. Close its editor and wait for the dashboard view to return before exporting.`);
    }
    const pending = charts.some(chart => {
      if (!chart || chart.dataset.exportState === "loading") return true;
      if (!["ready", "empty-data"].includes(chart.dataset.exportState)) return false;
      const card = chart.closest('[data-component-kind="chart"]');
      if (!card || card.getBoundingClientRect().width <= 0 || card.getBoundingClientRect().height <= 0) return true;
      if (chart.dataset.exportState === "empty-data") return !chart.querySelector(".viz-state")?.textContent?.trim();
      const rendered = chart.querySelector(".viz-renderer");
      if (!rendered || !rendered.querySelector("svg, .viz-heatmap, .viz-kpi, .viz-table-wrap, table")) return true;
      const svg = rendered.querySelector("svg");
      return Boolean(svg && (svg.getBoundingClientRect().width <= 0 || svg.getBoundingClientRect().height <= 0));
    });
    if (pending) {
      await new Promise(resolve => setTimeout(resolve, pollMs));
      continue;
    }
    const failed = charts.find(chart => !["ready", "empty-data"].includes(chart.dataset.exportState));
    if (failed) {
      const component = failed.closest("[data-component-title]");
      const title = component?.dataset.componentTitle || "Untitled chart";
      const detail = failed.dataset.exportError || "No chart data is available for the current configuration.";
      throw new Error(`${title}: ${detail}`);
    }
    return components.length;
  }
  throw new Error("Some dashboard chart data is still loading. Wait for the dashboard to finish rendering and try again.");
}

export function getDashboardExportScale(width, height, { targetScale = 2, maxPixels = 32000000, maxDimension = 16384 } = {}) {
  if (!(width > 0) || !(height > 0)) throw new Error("The dashboard has no measurable export dimensions.");
  const scale = Math.min(targetScale, Math.sqrt(maxPixels / (width * height)), maxDimension / width, maxDimension / height);
  if (!Number.isFinite(scale) || scale <= 0) throw new Error("The dashboard is too large to export safely.");
  return scale;
}

export async function waitForDashboardAssets(container) {
  if (document.fonts?.ready) await document.fonts.ready;
  const images = [...container.querySelectorAll("img")];
  await Promise.all(images.map(image => {
    const source = image.currentSrc || image.src;
    if (source && !source.startsWith("data:")) {
      const url = new URL(source, document.baseURI);
      if (url.origin !== window.location.origin) {
        return new Promise((resolve, reject) => {
          const probe = new Image();
          probe.crossOrigin = "anonymous";
          probe.onload = resolve;
          probe.onerror = () => reject(new Error(`Company logo could not be included because its host does not permit browser CORS access: ${image.alt || url.hostname}`));
          probe.src = source;
        });
      }
    }
    if (image.complete) {
      if (image.naturalWidth === 0) return Promise.reject(new Error(`Dashboard image could not be loaded: ${image.alt || image.src}`));
      return image.decode ? image.decode() : Promise.resolve();
    }
    return new Promise((resolve, reject) => {
      image.addEventListener("load", resolve, { once: true });
      image.addEventListener("error", () => reject(new Error(`Dashboard image could not be loaded: ${image.alt || image.src}`)), { once: true });
    });
  }));
  await nextFrame();
  await nextFrame();
}
