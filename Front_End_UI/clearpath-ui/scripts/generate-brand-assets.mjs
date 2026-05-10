/**
 * Generate raster brand assets from the SVG mark.
 *
 * Inputs:  public/brand/clarion-mark.svg
 *          public/brand/clarion-mark-light.svg
 *          public/brand/clarion-lockup-dark.svg
 * Outputs: public/brand/favicon-32.png (32x32 — fallback for <link rel="alternate icon">)
 *          public/brand/apple-touch-icon.png (180x180, white mark for dark surfaces)
 *          public/brand/clarion-mark-light-180.png (180x180, dark mark for light surfaces — used in transactional emails)
 *          public/brand/og-image.png (1200x630, navy canvas + centered lockup)
 *
 * Run:  node scripts/generate-brand-assets.mjs
 */
import sharp from 'sharp';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import { readFileSync } from 'node:fs';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const root = resolve(__dirname, '..');
const brand = resolve(root, 'public', 'brand');

const markSvg = readFileSync(resolve(brand, 'clarion-mark.svg'));
const markLightSvg = readFileSync(resolve(brand, 'clarion-mark-light.svg'));
const lockupSvg = readFileSync(resolve(brand, 'clarion-lockup-dark.svg'));

// 1. favicon-32.png
await sharp(markSvg, { density: 384 })
  .resize(32, 32)
  .png()
  .toFile(resolve(brand, 'favicon-32.png'));
console.log('✓ favicon-32.png');

// 2. apple-touch-icon.png
await sharp(markSvg, { density: 384 })
  .resize(180, 180)
  .png()
  .toFile(resolve(brand, 'apple-touch-icon.png'));
console.log('✓ apple-touch-icon.png');

// 3. clarion-mark-light-180.png — dark-ink mark for light surfaces (transactional emails)
await sharp(markLightSvg, { density: 384 })
  .resize(180, 180)
  .png()
  .toFile(resolve(brand, 'clarion-mark-light-180.png'));
console.log('✓ clarion-mark-light-180.png');

// 4. og-image.png — 1200x630 with the lockup centered on canvas (#0a1628)
const lockupBuffer = await sharp(lockupSvg, { density: 200 })
  .resize({ width: 720, fit: 'inside' })
  .png()
  .toBuffer();

await sharp({
  create: {
    width: 1200,
    height: 630,
    channels: 4,
    background: { r: 10, g: 22, b: 40, alpha: 1 }, // #0a1628
  },
})
  .composite([{ input: lockupBuffer, gravity: 'center' }])
  .png()
  .toFile(resolve(brand, 'og-image.png'));
console.log('✓ og-image.png');

console.log('\nAll brand assets generated.');
