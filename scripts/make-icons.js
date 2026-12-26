'use strict';
/*
 * Generates the overlay's PNG icons with zero dependencies (Node's zlib only).
 *
 *   assets/icon.png     256x256  window / app icon
 *   assets/icon.ico     multi-size Windows icon (system tray + executable)
 *   assets/tray.png      32x32   PNG tray icon (reference / non-Windows use)
 *   assets/tray@2x.png   64x64   HiDPI PNG tray icon
 *
 * Run: node scripts/make-icons.js
 */
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');

const OUT_DIR = path.join(__dirname, '..', 'assets');

/* ----------------------------- PNG encoder ------------------------------ */
const CRC_TABLE = new Uint32Array(256);
for (let n = 0; n < 256; n++) {
  let c = n;
  for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
  CRC_TABLE[n] = c >>> 0;
}
function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const body = Buffer.concat([Buffer.from(type, 'ascii'), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body), 0);
  return Buffer.concat([len, body, crc]);
}
function encodePng(width, height, rgba) {
  const stride = width * 4;
  const raw = Buffer.alloc((stride + 1) * height);
  for (let y = 0; y < height; y++) {
    raw[y * (stride + 1)] = 0; // filter type 0 (None)
    Buffer.from(rgba.buffer, rgba.byteOffset + y * stride, stride).copy(raw, y * (stride + 1) + 1);
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8;  // bit depth
  ihdr[9] = 6;  // color type: RGBA
  ihdr[10] = 0; // compression
  ihdr[11] = 0; // filter
  ihdr[12] = 0; // interlace
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw, { level: 9 })),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

/* --------------------------- SDF icon drawing --------------------------- */
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

function sdRoundBox(px, py, hw, hh, r) {
  const qx = Math.abs(px) - hw + r;
  const qy = Math.abs(py) - hh + r;
  return Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0) - r;
}
function sdSegment(px, py, ax, ay, bx, by) {
  const pax = px - ax, pay = py - ay;
  const bax = bx - ax, bay = by - ay;
  const h = clamp((pax * bax + pay * bay) / (bax * bax + bay * bay), 0, 1);
  return Math.hypot(pax - bax * h, pay - bay * h);
}

// "</>" glyph as three polylines in normalised [0..1] icon space.
const GLYPH_STROKES = [
  [[0.385, 0.30], [0.225, 0.50], [0.385, 0.70]], // <
  [[0.575, 0.235], [0.435, 0.765]],               // /
  [[0.625, 0.30], [0.785, 0.50], [0.625, 0.70]], // >
];
const STROKE_RADIUS = 0.047;

function mix(a, b, t) { return a + (b - a) * t; }

function renderIcon(size) {
  const rgba = new Uint8Array(size * size * 4);
  const HALF = 0.455;       // rounded-square half extent in normalised units
  const CORNER = 0.215;     // corner radius
  const CYAN = [56, 189, 248];
  const VIOLET = [124, 58, 237];

  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = (x + 0.5) / size;
      const v = (y + 0.5) / size;
      const px = u - 0.5;
      const py = v - 0.5;

      // 1. Rounded-square plate with diagonal cyan -> violet gradient.
      const dBox = sdRoundBox(px, py, HALF, HALF, CORNER) * size;
      const aBox = clamp(0.5 - dBox, 0, 1);
      const t = clamp(u * 0.45 + v * 0.75, 0, 1);
      let cr = mix(CYAN[0], VIOLET[0], t);
      let cg = mix(CYAN[1], VIOLET[1], t);
      let cb = mix(CYAN[2], VIOLET[2], t);

      // Subtle darker rim so the plate reads on light and dark taskbars.
      const rim = clamp(1 - Math.abs(dBox + size * 0.012) / Math.max(1, size * 0.022), 0, 1);
      cr = mix(cr, 10, rim * 0.35);
      cg = mix(cg, 16, rim * 0.35);
      cb = mix(cb, 28, rim * 0.35);

      // 2. White "</>" glyph drawn as anti-aliased capsules.
      let dGlyph = Infinity;
      for (const line of GLYPH_STROKES) {
        for (let i = 0; i < line.length - 1; i++) {
          const d = sdSegment(u, v, line[i][0], line[i][1], line[i + 1][0], line[i + 1][1]);
          if (d < dGlyph) dGlyph = d;
        }
      }
      const aGlyph = clamp(0.5 - (dGlyph - STROKE_RADIUS) * size, 0, 1);

      // 3. Source-over composite: glyph over plate (straight alpha out).
      const sa = aGlyph;
      const da = aBox;
      const outA = sa + da * (1 - sa);
      let or = 0, og = 0, ob = 0;
      if (outA > 0) {
        or = (255 * sa + cr * da * (1 - sa)) / outA;
        og = (255 * sa + cg * da * (1 - sa)) / outA;
        ob = (255 * sa + cb * da * (1 - sa)) / outA;
      }
      const o = (y * size + x) * 4;
      rgba[o] = Math.round(or);
      rgba[o + 1] = Math.round(og);
      rgba[o + 2] = Math.round(ob);
      rgba[o + 3] = Math.round(outA * 255);
    }
  }
  return rgba;
}

/* ------------------------- Windows ICO container ------------------------ */
// ICO file with PNG-compressed images (supported by Windows Vista+ and by
// LoadImageW / Explorer / the taskbar). One entry per size.
function encodeIco(entries) {
  const count = entries.length;
  const header = Buffer.alloc(6);
  header.writeUInt16LE(0, 0); // reserved
  header.writeUInt16LE(1, 2); // type: icon
  header.writeUInt16LE(count, 4);
  const dir = Buffer.alloc(16 * count);
  let offset = 6 + 16 * count;
  entries.forEach((entry, i) => {
    const o = i * 16;
    dir[o] = entry.size >= 256 ? 0 : entry.size;       // width (0 means 256)
    dir[o + 1] = entry.size >= 256 ? 0 : entry.size;   // height
    dir[o + 2] = 0;                                    // palette count
    dir[o + 3] = 0;                                    // reserved
    dir.writeUInt16LE(1, o + 4);                       // planes
    dir.writeUInt16LE(32, o + 6);                      // bits per pixel
    dir.writeUInt32LE(entry.png.length, o + 8);        // bytes in image
    dir.writeUInt32LE(offset, o + 12);                 // image offset
    offset += entry.png.length;
  });
  return Buffer.concat([header, dir, ...entries.map((e) => e.png)]);
}

/* --------------------------------- main --------------------------------- */
function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const targets = [
    ['icon.png', 256],
    ['tray.png', 32],
    ['tray@2x.png', 64],
  ];
  for (const [name, size] of targets) {
    const png = encodePng(size, size, renderIcon(size));
    const out = path.join(OUT_DIR, name);
    fs.writeFileSync(out, png);
    console.log(`wrote ${path.relative(process.cwd(), out)} (${size}x${size}, ${png.length} bytes)`);
  }
  const icoSizes = [16, 24, 32, 48, 64, 256];
  const ico = encodeIco(icoSizes.map((size) => ({ size, png: encodePng(size, size, renderIcon(size)) })));
  const icoOut = path.join(OUT_DIR, 'icon.ico');
  fs.writeFileSync(icoOut, ico);
  console.log(`wrote ${path.relative(process.cwd(), icoOut)} (${icoSizes.join('/')} px, ${ico.length} bytes)`);
}

if (require.main === module) main();
module.exports = { renderIcon, encodePng };
