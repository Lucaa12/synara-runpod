import { app } from "../../scripts/app.js";

const marked = (node) => node?.properties?.synara_haloform === true;

const WIRES = {
  IMAGE: "#4af162", MASK: "#9cb5a2", LATENT: "#8df29e", MODEL: "#8a9a8f",
  CLIP: "#b0c6b5", VAE: "#7fd992", CONDITIONING: "#cfe2d3", VIDEO: "#8a9a8f",
  AUDIO: "#b0c6b5", STRING: "#9cb5a2", INT: "#b0c6b5", FLOAT: "#b0c6b5",
  BOOLEAN: "#cfe2d3",
};
const BACKGROUND = "#0a0f0b";
const GRID = "#233328";
const LINK = "#8a9a8f";

let observer;
let flags = new Map();
let backup;

function loadStyles() {
  if (document.getElementById("synara-haloform-css")) return;
  const link = document.createElement("link");
  link.id = "synara-haloform-css";
  link.rel = "stylesheet";
  link.href = new URL("./haloform.css", import.meta.url).href;
  document.head.appendChild(link);
}

function restoreCanvas() {
  if (!backup) return;
  const { canvas, ctor, colors, props } = backup;
  Object.assign(canvas, props);
  if (colors) ctor.link_type_colors = colors;
  canvas._pattern = undefined;
  canvas.setDirty(true, true);
  app.canvasContainer?.classList.remove("synara-haloform-canvas");
  backup = undefined;
}

function applyCanvas(on) {
  const canvas = app.canvas;
  if (backup && (!on || backup.canvas !== canvas)) restoreCanvas();
  if (!on || !canvas || backup) return;
  const ctor = canvas.constructor;
  const colors = ctor.link_type_colors;
  backup = {
    canvas, ctor, colors,
    props: {
      background_image: canvas.background_image,
      clear_background_color: canvas.clear_background_color,
      default_link_color: canvas.default_link_color,
      default_connection_color_byType: canvas.default_connection_color_byType,
    },
  };
  canvas.background_image = "data:image/svg+xml," + encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24"><rect x="11" y="11" width="2" height="2" fill="${GRID}"/></svg>`,
  );
  canvas.clear_background_color = BACKGROUND;
  canvas.default_link_color = LINK;
  canvas.default_connection_color_byType = { ...canvas.default_connection_color_byType, ...WIRES };
  if (colors) ctor.link_type_colors = { ...colors, ...WIRES };
  canvas._pattern = undefined;
  app.canvasContainer?.classList.add("synara-haloform-canvas");
  canvas.setDirty(true, true);
}

function tagElements() {
  for (const element of app.canvasContainer?.querySelectorAll(".lg-node") ?? []) {
    const info = flags.get(element.dataset.nodeId);
    element.classList.toggle("hf-node", !!info);
    element.classList.toggle("hf-hero", !!info?.hero);
    element.classList.toggle("hf-guide", !!info?.guide);
    const header = element.querySelector(".lg-node-header");
    if (!header) continue;
    if (info?.hint) {
      header.title = info.hint;
      header.dataset.synaraHint = "";
    } else if ("synaraHint" in header.dataset) {
      header.removeAttribute("title");
      delete header.dataset.synaraHint;
    }
  }
}

function refresh() {
  const nodes = (app.canvas?.graph?.nodes ?? app.graph?.nodes ?? []).filter(marked);
  flags = new Map(nodes.map((node) => [String(node.id), {
    hero: node.properties.synara_haloform_hero === true,
    guide: node.properties.synara_haloform_guide === true,
    hint: node.properties.synara_hint,
  }]));
  applyCanvas(nodes.length > 0);
  observer?.disconnect();
  if (nodes.length && app.canvasContainer) {
    loadStyles();
    observer ??= new MutationObserver(tagElements);
    observer.observe(app.canvasContainer, { childList: true, subtree: true });
  }
  tagElements();
}

app.registerExtension({
  name: "synara.Haloform",
  setup() {
    app.canvas?.canvas?.addEventListener("litegraph:set-graph", () => requestAnimationFrame(refresh));
  },
  loadedGraphNode(node) {
    if (!marked(node)) return;
    node.title_color = "#f2faf4";
    node.boxcolor = node.properties.synara_haloform_hero ? "#4af162" : "#35503b";
  },
  beforeLoadGraph() {
    observer?.disconnect();
    flags.clear();
    tagElements();
  },
  getNodeMenuItems(node) {
    const hint = marked(node) && node.properties.synara_hint;
    if (!hint) return [];
    return [{ content: "Synara · Node Tip", callback: () => window.alert(hint) }];
  },
  afterLoadGraph: refresh,
});
