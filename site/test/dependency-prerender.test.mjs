// Rehearse the framework's prerender configuration without using application data.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, readFile, readdir, rm, symlink, writeFile, copyFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';

const run = promisify(execFile);
const site = fileURLToPath(new URL('../', import.meta.url));

test('static build explicitly disables native image optimization', async () => {
  const { default: config } = await import('../astro.config.mjs');
  assert.equal(config.output, 'static');
  assert.equal(config.image.service.entrypoint, 'astro/assets/services/noop');
});

test('Astro prerenders a generic Preact compatibility fixture with no image optimization', async () => {
  const root = await mkdtemp(join(tmpdir(), 'museum-dependency-smoke-'));
  try {
    // Share installed packages, not the writable node_modules cache directories.
    const installed = join(site, 'node_modules');
    const fixtureModules = join(root, 'node_modules');
    await mkdir(fixtureModules);
    for (const entry of await readdir(installed, { withFileTypes: true })) {
      if (entry.name.startsWith('.') || (!entry.isDirectory() && !entry.isSymbolicLink())) continue;
      await symlink(join(installed, entry.name), join(fixtureModules, entry.name), 'junction');
    }
    await copyFile(join(site, 'astro.config.mjs'), join(root, 'astro.config.mjs'));
    await writeFile(join(root, 'package.json'), '{"type":"module"}\n');
    await mkdir(join(root, 'src', 'pages'), { recursive: true });
    await writeFile(join(root, 'src', 'ArchiveDemo.jsx'), `
import { ParentSize } from '@visx/responsive';
import { useState } from 'preact/hooks';
export default function ArchiveDemo() {
  const [label] = useState('Historical archive sample');
  return <ParentSize>{({width}) => <p>{label} — {width}</p>}</ParentSize>;
}
`);
    await writeFile(join(root, 'src', 'pages', 'index.astro'), `---
import ArchiveDemo from '../ArchiveDemo.jsx';
---
<html lang="en"><head><title>Archive sample</title></head><body><h1>Historical archive</h1><ArchiveDemo client:load /></body></html>
`);
    const astroManifest = JSON.parse(await readFile(join(site, 'node_modules', 'astro', 'package.json'), 'utf8'));
    const bin = typeof astroManifest.bin === 'string' ? astroManifest.bin : astroManifest.bin.astro;
    await run(process.execPath, [join(root, 'node_modules', 'astro', bin), 'build'], {
      cwd: root,
      env: { ...process.env, ASTRO_TELEMETRY_DISABLED: '1' },
      timeout: 60_000,
      maxBuffer: 1_000_000,
    });
    const html = await readFile(join(root, 'dist', 'index.html'), 'utf8');
    assert.match(html, /Historical archive sample/);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
