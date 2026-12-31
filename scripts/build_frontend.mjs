// Build committed browser assets. Python users do not need Node.js at runtime.
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const vendorDir = resolve(root, 'app/static/vendor');
const check = process.argv.includes('--check');
if (process.argv.slice(2).some(arg => arg !== '--check')) {
  throw new Error('Usage: node scripts/build_frontend.mjs [--check]');
}
const project = JSON.parse(await readFile(resolve(root, 'package.json'), 'utf8'));
const css = execFileSync(process.execPath, [
  resolve(root, 'node_modules/tailwindcss/lib/cli.js'),
  '--config', resolve(root, 'tailwind.config.cjs'),
  '--input', resolve(root, 'app/static/css/tailwind.css'),
  '--minify',
], {
  cwd: root,
  stdio: ['ignore', 'pipe', 'inherit'],
  env: { ...process.env, BROWSERSLIST_IGNORE_OLD_DATA: 'true' },
});

const specs = [
  { name: 'tailwindcss', files: [
    { path: 'tailwind.min.css', data: css },
    { path: 'tailwindcss-LICENSE', source: 'LICENSE' },
  ] },
  { name: 'chart.js', files: [
    { path: 'chart.umd.min.js', source: 'dist/chart.umd.min.js' },
    { path: 'chart.js-LICENSE.md', source: 'LICENSE.md' },
  ] },
  { name: 'lucide', files: [
    { path: 'lucide.min.js', source: 'dist/umd/lucide.min.js' },
    { path: 'lucide-LICENSE', source: 'LICENSE' },
  ] },
];
const manifest = { packages: [] };
const outputs = new Map();
for (const spec of specs) {
  const packageDir = resolve(root, 'node_modules', spec.name);
  const pkg = JSON.parse(await readFile(resolve(packageDir, 'package.json'), 'utf8'));
  if (pkg.version !== project.devDependencies[spec.name]) {
    throw new Error(`${spec.name} version mismatch; run npm ci --ignore-scripts.`);
  }
  const files = [];
  for (const file of spec.files) {
    const data = file.data ?? await readFile(resolve(packageDir, file.source));
    outputs.set(file.path, data);
    files.push({ path: file.path, sha256: createHash('sha256').update(data).digest('hex') });
  }
  manifest.packages.push({ name: spec.name, version: pkg.version, license: pkg.license, files });
}
outputs.set('manifest.json', Buffer.from(JSON.stringify(manifest, null, 2) + '\n'));

if (!check) await mkdir(vendorDir, { recursive: true });
const stale = [];
for (const [name, data] of outputs) {
  const target = resolve(vendorDir, name);
  if (check) {
    let existing;
    try { existing = await readFile(target); } catch (err) {
      if (err.code !== 'ENOENT') throw err;
    }
    if (!existing?.equals(data)) stale.push(name);
  } else {
    await writeFile(target, data);
  }
}
if (stale.length) {
  console.error(`Frontend assets need rebuilding: ${stale.join(', ')}. Run npm run build:frontend.`);
  process.exitCode = 1;
} else {
  console.log(`${check ? 'Verified' : 'Built'} ${outputs.size} frontend asset files.`);
}
