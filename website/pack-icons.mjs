// Refresh the binary exports after editing icons/favicon.svg or icons/og-card.svg. Requires librsvg.
import {execFileSync} from 'node:child_process';
import {readFileSync, writeFileSync} from 'node:fs';

const path = name => new URL('./icons/' + name, import.meta.url);
const svg = readFileSync(path('favicon.svg'), 'utf8');
function render(size, source = svg) {
  return execFileSync('rsvg-convert', ['--width', String(size), '--height', String(size)],
                      {input: source});
}

// The device supplies its own corner mask.
writeFileSync(path('apple-touch-icon.png'), render(180, svg.replace(/ rx="[^"]+"/, '')));
writeFileSync(path('favicon-192.png'), render(192));

// The picture that messengers and social sites show for a shared link.
writeFileSync(path('og-card.png'), execFileSync('rsvg-convert', ['--width', '1200', '--height', '630'],
                                                {input: readFileSync(path('og-card.svg'))}));

// Store each independently rendered PNG at native resolution in the ICO.
const sizes = [16, 32, 48];
const directory = Buffer.alloc(6 + sizes.length * 16);
directory.writeUInt16LE(1, 2);
directory.writeUInt16LE(sizes.length, 4);
let offset = directory.length;
const frames = sizes.map((size, i) => {
  const png = render(size);
  const entry = 6 + i * 16;
  directory[entry] = directory[entry + 1] = size;
  directory.writeUInt16LE(1, entry + 4);
  directory.writeUInt16LE(32, entry + 6);
  directory.writeUInt32LE(png.length, entry + 8);
  directory.writeUInt32LE(offset, entry + 12);
  offset += png.length;
  return png;
});
writeFileSync(path('favicon.ico'), Buffer.concat([directory, ...frames]));
