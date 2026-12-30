// Build actual historical page templates with fictional records only.
// This is an isolated historical target, not a production site build.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { copyFile, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { createServer } from 'node:http';

const run = promisify(execFile);
const site = fileURLToPath(new URL('../', import.meta.url));
const base = '/raccoon-museum/';
const pages = ['src/pages/champions.astro', 'src/pages/archives/index.astro', 'src/pages/archives/[season].astro'];
const components = ['Avatar', 'Chip', 'ShareButton', 'SegmentLabel', 'InfoTip', 'PlayoffBracket'];

function fixture() {
  const managers = [
    { id: 'one', name: 'Sample Manager One', color: '#556677', initials: 'SO' },
    { id: 'two', name: 'Sample Manager Two', color: '#667755', initials: 'ST' },
  ];
  const seasons = [2025, 2024].map((season) => ({
    season, finished: true, caption: `Fictional finalized ${season} season`,
    standings: managers.map((m, i) => ({ manager: m.id, team: `Sample Team ${i + 1}`,
      rank: i + 1, finalRank: i + 1, seed: i + 1, wins: i ? 4 : 8, losses: i ? 8 : 4,
      ties: 0, pointsFor: 800 - i * 100, pointsAgainst: 700 + i * 100 })),
    bracket: [{ name: 'Final', week: 17, games: [{ label: 'Championship', a: 'one', b: 'two',
      aSeed: 1, bSeed: 2, aPoints: 90, bPoints: 80 }] }],
    draftBoard: [], draftGrades: [], draftOrder: [], trades: [],
    weeks: [{ week: 17, games: [{ a: 'one', b: 'two', aPoints: 90, bPoints: 80, type: 'playoff' }] }],
  }));
  return {
    meta: { leagueName: 'Sample Museum', isSample: true, managers, latest: { week: 17, season: 2025 },
      latestFinished: true, leagueUrl: 'https://example.test/', generatedAt: '2026-01-01T00:00:00Z' },
    champions: { banners: seasons.map((s) => ({ season: s.season, caption: s.caption,
      podium: s.standings.map((t) => ({ manager: t.manager, team: t.team, record: `${t.wins}-${t.losses}`,
        pointsFor: t.pointsFor, seed: t.seed })) })),
      trophyCase: [{ manager: 'one', titles: [2025, 2024], runnerUps: [], thirds: [] },
        { manager: 'two', titles: [], runnerUps: [2025, 2024], thirds: [] }] },
    archives: seasons,
    // The shared data module imports these; no unrelated page or data is provided.
    lobby: {}, records: [], shame: [], managers: [], rivalries: {}, season: {}, fun: {},
  };
}

test('historical frontend renders champions, archive index and finalized season pages', async () => {
  const root = await mkdtemp(join(tmpdir(), 'museum-historical-frontend-'));
  let server;
  try {
    await symlink(join(site, 'node_modules'), join(root, 'node_modules'), 'junction');
    const files = ['astro.config.mjs', 'package.json', ...pages,
      ...components.map((name) => `src/components/${name}.astro`),
      'src/styles/global.css', 'src/lib/data.ts', 'src/lib/visitor-preference.mjs', 'public/favicon.svg'];
    for (const path of files) {
      await mkdir(dirname(join(root, path)), { recursive: true });
      await copyFile(join(site, path), join(root, path));
    }
    // Retain the real shared layout, excluding its live component and unrelated navigation
    // in the temporary historical build only. No production source is rewritten.
    const layout = await readFile(join(site, 'src/layouts/Base.astro'), 'utf8');
    assert.match(layout, /import Scoreboard from/);
    const historicalLayout = layout
      .replace(/^import Scoreboard from .*;\r?\n/m, '')
      .replace(/<Scoreboard\s*\/>/, '')
      .replace(/const nav = \[[\s\S]*?\];/, "const nav = [['champions', 'Champions', 'champions'], ['archives', 'Archives', 'archives']];");
    assert.doesNotMatch(historicalLayout, /<Scoreboard/);
    await mkdir(join(root, 'src/layouts'), { recursive: true });
    await writeFile(join(root, 'src/layouts/Base.astro'), historicalLayout);
    await mkdir(join(root, 'src/data'), { recursive: true });
    for (const [name, data] of Object.entries(fixture())) {
      await writeFile(join(root, `src/data/${name}.json`), JSON.stringify(data));
    }
    const manifest = JSON.parse(await readFile(join(site, 'node_modules/astro/package.json'), 'utf8'));
    const bin = typeof manifest.bin === 'string' ? manifest.bin : manifest.bin.astro;
    await run(process.execPath, [join(root, 'node_modules/astro', bin), 'build'], {
      cwd: root, timeout: 60_000, maxBuffer: 1_000_000,
      env: { ...process.env, ASTRO_TELEMETRY_DISABLED: '1', BASE_PATH: base, SITE_URL: 'https://example.test' },
    });
    // Exercise the built HTML through a tiny local-only static server. The path allowlist
    // ensures it cannot serve any files outside the four historical smoke routes.
    const routes = new Map([
      ['champions/', 'champions/index.html'], ['archives/', 'archives/index.html'],
      ['archives/2025/', 'archives/2025/index.html'], ['archives/2024/', 'archives/2024/index.html'],
    ]);
    server = createServer(async (req, res) => {
      const path = routes.get(req.url?.startsWith(base) ? req.url.slice(base.length) : '');
      if (!path) { res.writeHead(404); res.end(); return; }
      try {
        const html = await readFile(join(root, 'dist', path));
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
        res.end(html);
      } catch { res.writeHead(500); res.end(); }
    });
    await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
    const origin = `http://127.0.0.1:${server.address().port}${base}`;
    const rendered = new Map();
    for (const route of routes.keys()) {
      const response = await fetch(origin + route);
      assert.equal(response.status, 200, route);
      const html = await response.text();
      assert.match(html, /Sample Museum/);
      assert.match(html, /Visiting as/);
      assert.match(html, /sample data/);
      assert.match(html, /rel="canonical"/);
      assert.doesNotMatch(html, /class="ss-odds"|Museum Line/);
      rendered.set(route, html);
    }
    assert.match(rendered.get('champions/'), /Hall of Champions/);
    assert.match(rendered.get('champions/'), /Sample Team 1/);
    assert.match(rendered.get('archives/'), /\/raccoon-museum\/archives\/2025\//);
    assert.match(rendered.get('archives/2025/'), /Regular-season standings/);
    assert.match(rendered.get('archives/2025/'), /Sample Team 2/);
    assert.match(rendered.get('archives/2025/'), /Fictional finalized 2025 season/);
    assert.match(rendered.get('archives/2024/'), /Fictional finalized 2024 season/);
    assert.equal((await fetch(origin + 'missing/')).status, 404);
  } finally {
    if (server?.listening) await new Promise((resolve) => server.close(resolve));
    await rm(root, { recursive: true, force: true });
  }
});
