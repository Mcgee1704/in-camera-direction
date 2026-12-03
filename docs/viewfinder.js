"use strict";

const radians = Math.PI / 180;
const view = document.querySelector("#view");
const map = document.querySelector("#footprint");
const panorama = document.querySelector("#panorama");
const status = document.querySelector("#status");
const camera = { yaw: 0, pitch: 0, fov: 75 };
const controls = Object.fromEntries(Object.keys(camera).map(name => [
  name, { input: document.getElementById(name), readout: document.getElementById(name + "-value") },
]));
const viewContext = view.getContext("2d", { alpha: false });
const mapContext = map.getContext("2d");
const destination = viewContext.createImageData(view.width, view.height);
const aspect = view.width / view.height;
const xs = Array.from({ length: view.width }, (_, i) => 2 * (i + 0.5) / view.width - 1);
const ys = Array.from({ length: view.height }, (_, j) => (1 - 2 * (j + 0.5) / view.height) / aspect);
let texture;
let animationFrame = 0;
let drag;

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const wrap = (value, period) => ((value % period) + period) % period;

function projection() {
  const yaw = camera.yaw * radians;
  const pitch = camera.pitch * radians;
  const cy = Math.cos(yaw);
  const sy = Math.sin(yaw);
  const cp = Math.cos(pitch);
  const sp = Math.sin(pitch);
  const scale = Math.tan(camera.fov * radians / 2);
  return (x, y) => {
    const horizontal = x * scale;
    const vertical = y * scale;
    // Forward + horizontal × right + vertical × up, using the article's axes.
    const rayX = sy * cp + horizontal * cy - vertical * sy * sp;
    const rayY = sp + vertical * cp;
    const rayZ = cy * cp - horizontal * sy - vertical * cy * sp;
    return [
      Math.atan2(rayX, rayZ) / (2 * Math.PI) + 0.5,
      0.5 - Math.atan2(rayY, Math.hypot(rayX, rayZ)) / Math.PI,
    ];
  };
}

function drawView(project) {
  const { width, height, data } = texture;
  const output = destination.data;
  let index = 0;
  for (const y of ys) {
    for (const x of xs) {
      const [u, v] = project(x, y);
      const tx = u * width - 0.5;
      const ty = clamp(v * height - 0.5, 0, height - 1);
      const baseX = Math.floor(tx);
      const baseY = Math.floor(ty);
      const left = wrap(baseX, width);
      const right = (left + 1) % width;
      const lower = Math.min(baseY + 1, height - 1);
      const fx = tx - baseX;
      const fy = ty - baseY;
      const topLeft = (baseY * width + left) * 4;
      const topRight = (baseY * width + right) * 4;
      const bottomLeft = (lower * width + left) * 4;
      const bottomRight = (lower * width + right) * 4;
      for (let channel = 0; channel < 3; channel++) {
        const topValue = data[topLeft + channel] * (1 - fx) + data[topRight + channel] * fx;
        const bottomValue = data[bottomLeft + channel] * (1 - fx) + data[bottomRight + channel] * fx;
        output[index++] = topValue * (1 - fy) + bottomValue * fy;
      }
      output[index++] = 255;
    }
  }
  viewContext.putImageData(destination, 0, 0);
}

function drawFootprint(project) {
  const { width, height } = map;
  const points = [];
  const top = 1 / aspect;
  const bottom = -top;
  const corners = [[-1, top], [1, top], [1, bottom], [-1, bottom], [-1, top]];
  for (let edge = 0; edge < 4; edge++) {
    const [x0, y0] = corners[edge];
    const [x1, y1] = corners[edge + 1];
    for (let i = 0; i <= 48; i++) {
      const t = i / 48;
      const [u, v] = project(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t);
      const previous = points.at(-1);
      // Use the nearest horizontal copy for each point to avoid a line across the seam.
      const longitude = previous ? u + Math.round(previous[0] - u) : u;
      points.push([longitude, v]);
    }
  }
  mapContext.clearRect(0, 0, width, height);
  mapContext.lineJoin = "round";
  for (const shift of [-2, -1, 0, 1, 2]) {
    mapContext.beginPath();
    for (const [u, v] of points) {
      mapContext.lineTo((u + shift) * width, v * height);
    }
    mapContext.strokeStyle = "#13232de0";
    mapContext.lineWidth = 7;
    mapContext.stroke();
    mapContext.strokeStyle = "#f5d365";
    mapContext.lineWidth = 3.5;
    mapContext.stroke();
  }
  const [u, v] = project(0, 0);
  mapContext.beginPath();
  mapContext.arc(wrap(u, 1) * width, v * height, 5, 0, 2 * Math.PI);
  mapContext.fillStyle = "#fff2ac";
  mapContext.fill();
  mapContext.strokeStyle = "#172a35";
  mapContext.lineWidth = 2;
  mapContext.stroke();
}

function render() {
  animationFrame = 0;
  const project = projection();
  drawView(project);
  drawFootprint(project);
}

function update(next) {
  Object.assign(camera, next);
  if (camera.yaw < -180 || camera.yaw > 180) camera.yaw = wrap(camera.yaw + 180, 360) - 180;
  camera.pitch = clamp(camera.pitch, -89, 89);
  camera.fov = clamp(camera.fov, 25, 115);
  for (const [name, { input, readout }] of Object.entries(controls)) {
    const value = Math.round(camera[name]);
    input.value = value;
    readout.value = value + "°";
    input.setAttribute("aria-valuetext", value + " degrees");
  }
  if (texture && !animationFrame) animationFrame = requestAnimationFrame(render);
}

for (const [name, { input }] of Object.entries(controls)) {
  input.addEventListener("input", () => update({ [name]: Number(input.value) }));
}

const showPath = () => update({ yaw: 0, pitch: 0, fov: 75 });
document.getElementById("path-preset").addEventListener("click", showPath);
document.getElementById("reset").addEventListener("click", showPath);
document.getElementById("tower-preset").addEventListener("click", () => update({ yaw: 65, pitch: 14, fov: 58 }));

view.addEventListener("pointerdown", event => {
  if (!event.isPrimary || event.button !== 0) return;
  view.focus({ preventScroll: true });
  view.setPointerCapture(event.pointerId);
  drag = { id: event.pointerId, x: event.clientX, y: event.clientY, yaw: camera.yaw, pitch: camera.pitch };
});

view.addEventListener("pointermove", event => {
  if (!drag || drag.id !== event.pointerId) return;
  const sensitivity = camera.fov / view.clientWidth;
  update({
    yaw: drag.yaw - (event.clientX - drag.x) * sensitivity,
    pitch: drag.pitch + (event.clientY - drag.y) * sensitivity,
  });
});

view.addEventListener("lostpointercapture", event => {
  if (drag?.id === event.pointerId) drag = undefined;
});

view.addEventListener("keydown", event => {
  const deltas = { ArrowLeft: ["yaw", -5], ArrowRight: ["yaw", 5], ArrowUp: ["pitch", 5], ArrowDown: ["pitch", -5] };
  const change = deltas[event.key];
  if (!change) return;
  event.preventDefault();
  const [name, delta] = change;
  update({ [name]: camera[name] + delta });
});

map.addEventListener("click", event => {
  const bounds = map.getBoundingClientRect();
  const x = (event.clientX - bounds.left) / bounds.width;
  const y = (event.clientY - bounds.top) / bounds.height;
  update({ yaw: x * 360 - 180, pitch: 90 - y * 180 });
});

async function loadPanorama() {
  try {
    await panorama.decode();
    const source = document.createElement("canvas");
    source.width = panorama.naturalWidth;
    source.height = panorama.naturalHeight;
    const context = source.getContext("2d", { willReadFrequently: true });
    context.drawImage(panorama, 0, 0);
    texture = context.getImageData(0, 0, source.width, source.height);
    status.hidden = true;
    update({});
  } catch {
    status.textContent = "The panorama could not load. Reload the page to try again.";
  }
}

loadPanorama();
