import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const folder = "SYNARA_Dataset";
const oldFolder = "Aiorbust_ImagePool";
const videoFile = /\.(mp4|mov|webm|mkv|avi|m4v|mpg|mpeg|wmv|flv)$/i;
const mediaFile = /\.(png|jpe?g|webp|gif|bmp|tiff?|avif|mp4|mov|webm|mkv|avi|m4v|mpg|mpeg|wmv|flv)$/i;
const widgets = new WeakMap();

function parseQueue(value) {
  try {
    const { images, order } = JSON.parse(value);
    if (Array.isArray(images) && Array.isArray(order)) return { images, order };
  } catch {
    // A new node starts with an empty queue.
  }
  return { images: [], order: [] };
}

function fileUrl(item) {
  const params = new URLSearchParams({
    filename: item.thumbnail || item.filename,
    subfolder: item.subfolder || oldFolder,
    type: "input",
  });
  return api.apiURL("/view?" + params);
}

async function upload(file) {
  const form = new FormData();
  form.set("image", file);
  form.set("type", "input");
  form.set("subfolder", folder);
  const response = await api.fetchApi("/upload/image", { method: "POST", body: form });
  if (!response.ok) throw new Error(`Could not upload ${file.name} (HTTP ${response.status}).`);
  const saved = await response.json();
  return {
    id: Array.from(crypto.getRandomValues(new Uint32Array(4)), value => value.toString(16)).join("-"),
    filename: saved.name, subfolder: saved.subfolder, original_name: file.name,
    is_video: videoFile.test(saved.name),
  };
}

async function drainQueue(isActive) {
  while (isActive()) {
    const response = await api.fetchApi("/queue");
    if (!response.ok) throw new Error("Could not read the ComfyUI queue.");
    const queue = await response.json();
    if (!queue.queue_running.length && !queue.queue_pending.length) return;
    await new Promise(resolve => setTimeout(resolve, 750));
  }
  throw new Error("The active workflow changed.");
}

function button(label, action) {
  const element = document.createElement("button");
  element.type = "button";
  element.textContent = label;
  element.addEventListener("click", action);
  return element;
}

function setup(node) {
  if (widgets.has(node)) return;
  const get = name => node.widgets?.find(widget => widget.name === name);
  const storage = get("batch_data");
  if (!storage) return;
  // Keep the ordinary STRING widget serializable for workflow and API exports.
  storage.computeSize = () => [0, -4];
  storage.draw = () => {};
  if (storage.element) storage.element.style.display = "none";
  storage.hidden = true;

  const root = document.createElement("div");
  root.className = "synara-dataset";
  const toolbar = document.createElement("div");
  toolbar.className = "synara-dataset-toolbar";
  const input = document.createElement("input");
  input.type = "file";
  input.multiple = true;
  input.accept = "image/*,video/*," + [".mkv", ".avi", ".wmv", ".flv", ".m4v"].join(",");
  input.hidden = true;
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  const rows = document.createElement("ol");
  root.append(toolbar, input, status, rows);

  let busy = false;
  let currentId;
  let message = "";
  const isActive = () => node.graph && (app.canvas?.graph === node.graph || app.graph === node.graph);
  const queue = () => parseQueue(storage.value);

  function write(data) {
    storage.value = JSON.stringify(data);
    storage.callback?.(storage.value);
    node.setDirtyCanvas?.(true, true);
    render();
  }

  function remove(data, index) {
    const [id] = data.order.splice(index, 1);
    if (!data.order.includes(id)) data.images = data.images.filter(item => item.id !== id);
    write(data);
  }

  async function run(action) {
    if (busy) return;
    busy = true;
    message = "";
    render();
    try {
      await action();
    } catch (error) {
      message = error.message;
    } finally {
      busy = false;
      render();
    }
  }

  function addFiles(files) {
    return run(async () => {
      for (const file of files) {
        if (!mediaFile.test(file.name)) throw new Error(`Unsupported media: ${file.name}`);
        const data = queue();
        const matching = data.images.filter(item => !item.subfolder || item.subfolder === oldFolder)
          .filter(item => item.filename === file.name || item.original_name === file.name);
        const saved = await upload(file);
        if (matching.length === 1) {
          const [entry] = matching;
          Object.assign(entry, saved, { id: entry.id, original_name: entry.original_name || file.name, thumbnail: "" });
        } else {
          data.images.push(saved);
          data.order.push(saved.id);
        }
        write(data);
      }
    });
  }

  const add = button("Add files", () => input.click());
  const queueAll = button("Queue All", () => run(async () => {
    const consume = Boolean(get("consume_on_load")?.value);
    const chunk = Number(get("queue_batch_size")?.value || 50);
    let remaining = queue().order.length;
    while (remaining > 0) {
      if (!isActive()) throw new Error("The active workflow changed.");
      const count = Math.min(chunk, remaining);
      if (!await app.queuePrompt(0, count)) throw new Error("ComfyUI could not queue the workflow. Check its errors.");
      if (consume || remaining > count) await drainQueue(isActive);
      const next = consume ? queue().order.length : remaining - count;
      if (next >= remaining) throw new Error("No references loaded. Check the failed run in ComfyUI.");
      remaining = next;
    }
    message = "Queue submitted.";
  }));
  const clear = button("Clear", () => {
    if (window.confirm("Remove all references from this queue?")) write({ images: [], order: [] });
  });
  toolbar.append(add, queueAll, clear);

  input.addEventListener("change", () => {
    const files = Array.from(input.files);
    input.value = "";
    void addFiles(files);
  });
  root.addEventListener("dragover", event => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    event.stopPropagation();
  });
  root.addEventListener("drop", event => {
    if (!event.dataTransfer.files.length) return;
    event.preventDefault();
    event.stopPropagation();
    void addFiles(Array.from(event.dataTransfer.files));
  });

  function render() {
    const data = queue();
    const byId = new Map(data.images.map(item => [item.id, item]));
    add.disabled = busy;
    queueAll.disabled = busy || !data.order.length;
    clear.disabled = busy || !data.order.length;
    status.textContent = message || (data.order.length
      ? `${data.order.length} reference${data.order.length === 1 ? "" : "s"}`
      : "Drop images or videos here.");
    rows.replaceChildren();
    data.order.forEach((id, index) => {
      const item = byId.get(id);
      if (!item) return;
      const row = document.createElement("li");
      if (id === currentId) row.classList.add("current");
      const name = document.createElement("span");
      name.textContent = item.original_name || item.filename;
      name.title = name.textContent;
      if (!item.is_video) {
        const preview = document.createElement("img");
        preview.loading = "lazy";
        preview.alt = "";
        preview.addEventListener("error", () => {
          preview.hidden = true;
          name.title = name.textContent + " (upload the source file to relink it)";
        });
        preview.src = fileUrl(item);
        row.append(preview);
      }
      const move = (offset) => {
        const destination = index + offset;
        [data.order[index], data.order[destination]] = [data.order[destination], data.order[index]];
        write(data);
      };
      const up = button("↑", () => move(-1));
      up.setAttribute("aria-label", "Move up");
      up.disabled = busy || index === 0;
      const down = button("↓", () => move(1));
      down.setAttribute("aria-label", "Move down");
      down.disabled = busy || index === data.order.length - 1;
      const removeButton = button("×", () => remove(data, index));
      removeButton.setAttribute("aria-label", "Remove reference");
      removeButton.disabled = busy;
      row.append(name, up, down, removeButton);
      rows.append(row);
    });
  }

  node.addDOMWidget("reference_queue", "synara-dataset", root, {
    serialize: false,
    getMinHeight: () => 108,
  });
  const configure = node.onConfigure;
  node.onConfigure = function (...args) {
    const result = configure?.apply(this, args);
    render();
    return result;
  };
  widgets.set(node, {
    loaded(detail) {
      currentId = detail.id;
      const data = queue();
      if (detail.consume) {
        const index = data.order.indexOf(detail.id);
        if (index >= 0) {
          remove(data, index);
          return;
        }
      }
      render();
    },
  });
  render();
}

app.registerExtension({
  name: "synara.DatasetInput",
  setup() {
    const style = document.createElement("style");
    style.textContent = `
      .synara-dataset {color:#f1ece7;background:#222129;border:1px solid #514b59;border-radius:8px;padding:7px;
        width:100%;height:100%;box-sizing:border-box;overflow:auto;font:12px system-ui,sans-serif;}
      .synara-dataset-toolbar,.synara-dataset li {display:flex;align-items:center;gap:5px;}
      .synara-dataset-toolbar {margin-bottom:5px;flex-wrap:wrap;}
      .synara-dataset button {color:inherit;background:#393641;border:1px solid #514b59;border-radius:4px;padding:2px 6px;cursor:pointer;}
      .synara-dataset button:disabled {opacity:.5;cursor:default;}
      .synara-dataset ol {padding:0;margin:4px 0 0;list-style:none;max-height:175px;overflow:auto;}
      .synara-dataset li {min-height:26px;padding:2px 0;}
      .synara-dataset li.current {background:#494551;}
      .synara-dataset li span {flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
      .synara-dataset img {width:26px;height:26px;object-fit:cover;border-radius:3px;}
    `;
    document.head.append(style);
    api.addEventListener("synara.dataset.loaded", ({ detail }) => {
      const graph = app.canvas?.graph ?? app.graph;
      const node = graph?.getNodeById(detail.node);
      if (node) widgets.get(node)?.loaded(detail);
    });
  },
  nodeCreated(node) {
    if (node.comfyClass === "SYNARA_DatasetInput") setup(node);
  },
});
