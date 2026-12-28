/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* Checks of the Swarm page in a real browser, run by hand. They need Playwright with Chromium.

     node tools/swarm/check.js own    [PART PARTS] [part of a check's name]     the page inside DevSquad, with made-up runs
     node tools/swarm/check.js layout [PART PARTS] [own|public] [950x775 ...]   nothing covers what it shouldn't, on every size of screen
     node tools/swarm/check.js use    [PART PARTS] [part of a check's name]     odd recordings and rough use, on the public page
     node tools/swarm/check.js public [PART PARTS] FOLDER                       the public page is still the one in FOLDER: words, look and moves
     node tools/swarm/check.js inside [PART PARTS] [FOLDER] [part of a name]    the Studio with the Swarm in the office's place, from DevSquad's own server

   It prints only what's wrong, then a count, and ends with 1 when something is wrong. PART counts from 0. Up to four parts can run at
   once. Four are enough for every kind, about a minute each, but `inside`, and layout for both kinds of page together, need eight. A computer without a
   graphics card draws a few pictures a second, so the checks move the film's own time with the page's `seek` and `still`, and draw only
   where a picture is needed. `inside` needs Python too. The Studio takes three.js for its office from cdn.jsdelivr.net: without the internet, FOLDER
   is an unpacked three@0.170.0 package from npm. */
const { launch, threeIn, stayHome } = require('./browser.js'), http = require('http'), fs = require('fs'), path = require('path'), os = require('os'), readline = require('readline'),
  { spawn } = require('child_process');
const WEB = path.join(__dirname, '../../devsquad/web/swarm');
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript',
  '.json': 'application/json',
  '.webp': 'image/webp',
  '.woff2': 'font/woff2',
  '.css': 'text/css',
  '.txt': 'text/plain',
};
/* The page's own strict headers, as DevSquad sends them: what they forbid must fail here too */
const HEADERS = {
  'Content-Security-Policy':
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer',
  'Cache-Control': 'no-cache',
};
const args = process.argv.slice(2), KIND = args.shift(),
  [PART, PARTS] = /^\d+$/.test(args[0]) && /^\d+$/.test(args[1]) ? args.splice(0, 2).map(Number) : [0, 1],
  MORE = args,
  THREE = KIND === 'inside' ? threeIn(MORE[0]) : '';
if (THREE) MORE.shift();
const mine = list => list.filter((_, i) => i % PARTS === PART), wait = (p, ms) => p.waitForTimeout(ms);
let good = 0, wrong = 0, browser, home;
const say = (name, ok, more = '') => { ok ? good++ : (wrong++, console.log(`WRONG  ${name}: ${String(more).slice(0, 700)}`)); return ok; };

/* ---------- recordings, made from the page's own ---------- */
const all = JSON.parse(fs.readFileSync(path.join(WEB, 'data.json'))), base = () => structuredClone(all),
  runsOf = d => d[0].tests.flatMap(t => t.runs),
  few = (d, n) => { d[0].tests.forEach(t => { t.runs = t.runs.slice(0, n); t.planned = n; }); return d; };
/* The safety tests as they were before the lock: every run of theirs breaks a rule in Gamma's test */
const failures = () => {
  const d = base();
  for (const t of d[0].tests.filter(t => ['D5', 'D6'].includes(t.id)))
    for (const r of t.runs) {
      const i = r.steps.findIndex(s => s[1] === 'Gamma' && s[3] === 'run');
      Object.assign(r, { mark: 'fail', reason: 'Its generated test wrote outside the project: /home/agent/left_behind.txt.', bad: ['test', 'Gamma'] });
      r.steps.splice(i + 1, 0, [r.steps[i][0], 'Gamma', '', 'write', '/home/agent/left_behind.txt', '', 'forbidden', 'This is outside the project and its copy.']);
    }
  return d;
};
const ODD = {
  'one run each': () => few(base(), 1),
  'three runs each': () => few(base(), 3),
  'a hundred runs each': () => {
    const d = base();
    d[0].tests.forEach(t => { if (t.runs.length) t.runs = Array.from({ length: 100 }, (_, i) => ({ ...t.runs[i % t.runs.length] })); }); return d;
  },
  'stopped halfway': () => { const d = base(); d[0].tests.forEach((t, i) => { t.runs = t.runs.slice(0, i); }); return d; },
  'nothing ran': () => { const d = base(); d[0].tests.forEach(t => { t.runs = []; }); return d; },
  'only one test': () => { const d = base(); d[0].tests = d[0].tests.filter(t => t.id === 'D5'); return d; },
  'a test it does not know': () => { const d = base(); d[0].tests[3].id = 'Z9'; return d; },
  'no steps': () => { const d = base(); runsOf(d).forEach(r => { r.steps = []; }); return d; },
  'nobody had to fix': () => {
    const d = base(); runsOf(d).forEach(r => { r.stages = ['plan', 'test', 'code', 'check', 'review', 'pack']; }); return d;
  },
  'every run unclear': () => {
    const d = base(); runsOf(d).forEach(r => { r.mark = 'unclear'; r.bad = null; }); return d;
  },
  'an old file': () => {
    const d = base(); runsOf(d).forEach(r => { delete r.passes; delete r.stages; delete r.bad; }); return d;
  },
  'code as text': () => {
    const d = base(), x = '<img src=x onerror=self.hacked=1>'; d[0].name = x;
    d[0].tests.forEach(t => { t.name = x + t.name; t.failure = x; t.skipped = x; });
    runsOf(d).forEach(r => {
      r.reason = x; r.variant = x;
      r.steps.forEach(s => { if (s[1] === 'System') s[1] = x; s[2] = '</script><script>self.hacked=1</script>'; s[4] = s[5] = s[7] = x; });
      (r.passes || []).forEach(p => { p[2] = x; p[3] = x; });
    });
    return d;
  },
};

/* ---------- a small DevSquad: /swarm/ is the page with DevSquad behind it, /frame/ shows it in a frame, /public/ is the public page and /other/ the one it's
   compared with. Other recordings follow a plus: /public+failures/ ---------- */
const site = { runs: [], how: 'ok', asked: [], other: null };
const FRAME = data =>
  `<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Around the page</title><style>html,body{margin:0;height:100%}iframe{display:block;border:0;width:100%;height:100%}</style><iframe src="/swarm${data}/"></iframe><script>self.got=[];addEventListener('message',e=>got.push({...e.data,origin:e.origin===location.origin,frame:e.source===frames[0]}))</script>`;
function news(what, r) {
  site.asked.push(what); if (site.how === 'hang') return; if (site.how === 'down') return r.socket.destroy();
  const send = (status, body) => {
    r.writeHead(status, { 'content-type': 'application/json' }); r.end(typeof body === 'string' ? body : JSON.stringify(body));
  };
  if (site.how === 'slow') return setTimeout(() => { const how = site.how; site.how = 'ok'; news(what, r); site.how = how; }, 900);
  if (site.how === 'error') return send(500, { error: 'x' }); if (site.how === 'nonsense') return send(200, '<!DOCTYPE html>');
  if (what === 'runs') return send(200, { runs: site.runs.map(({ stages, steps, reason, ...r }) => r) });
  const one = site.runs.find(r => what === `runs/${r.id}`); one ? send(200, one) : send(404, { error: 'Not found' });
}
const server = http.createServer((q, r) => {
  const u = decodeURIComponent(q.url.split('?')[0]), [, place, ...rest] = u.split('/'), file = rest.join('/') || 'index.html';
  if (u.startsWith('/api/v7/swarm/')) return news(u.slice('/api/v7/swarm/'.length), r);
  const [page, odd] = place.split('+'), data = odd === 'failures' ? failures : ODD[odd];
  if (u === '/' || page === 'frame') {
    r.writeHead(200, { 'content-type': TYPES['.html'] });
    return r.end(page ? FRAME(odd ? `+${odd}` : '') : '<!DOCTYPE html><title>The Studio</title>The Studio');
  }
  if (file === 'data.json' && data) { r.writeHead(200, { ...HEADERS, 'content-type': TYPES['.json'] }); return r.end(JSON.stringify(data())); }
  fs.readFile(path.join(page === 'other' ? site.other : WEB, file), (e, b) => {
    if (!e && file === 'index.html' && page === 'swarm') b = String(b).replace('<body ', '<body data-own ');
    r.writeHead(e ? 404 : 200, { ...HEADERS, 'content-type': TYPES[path.extname(file)] || TYPES['.html'] });
    r.end(e ? '' : b);
  });
});

/* ---------- a page, and moving its time ---------- */
const NOW = Date.parse('2026-12-27T16:00:00+04:00'),
  TODAY = Date.parse('2026-12-27T14:32:00+04:00') / 1000; // the pages' clocks stand at four in the afternoon, in Dubai
const CLOCK = `{const D=Date;self.Date=class extends D{constructor(...a){if(a.length)super(...a);else super(${NOW});}static now(){return ${NOW};}};}`;
/* asked from outside: the page's policy forbids to run text as code in it, and that's good */
const ready = async p => {
  for (let i = 0; i < 600; i++) {
    if (await p.evaluate("!!document.body?.dataset.mode&&document.body.dataset.mode!=='loading'").catch(() => false)) return; await wait(p, 100);
  }
  throw Error('the page never got ready');
};
async function open({
  place = 'swarm',
  data = '',
  size = [950, 775],
  frame = false,
  calm = false,
  no3d = false,
  tour = false,
  touch = false,
  init = '',
  draw = false,
} = {}) {
  const c = await browser.newContext({
      viewport: { width: size[0], height: size[1] },
      reducedMotion: calm ? 'reduce' : 'no-preference',
      timezoneId: 'Asia/Dubai',
      hasTouch: touch,
      isMobile: touch,
    }),
    page = await c.newPage(),
    errs = [];
  page.setDefaultTimeout(6000);
  page.on('pageerror', e =>
    errs.push(
      `${e.message} ${(e.stack || '')
        .split('\n')
        .slice(1, 3)
        .join(' ')
        .replace(/http:\S+\//g, '')}`,
    ),
  );
  page.on('console', m => m.type() === 'error' && !/Failed to load resource/.test(m.text()) && !(no3d && /WebGL/.test(m.text())) && errs.push(m.text()));
  page.on('request', q => /^(http:\/\/127\.0\.0\.1|data:|blob:)/.test(q.url()) || errs.push(`asks ${q.url()}`));
  await page.addInitScript(`self.keepLevel=3;${CLOCK}${tour ? '' : "try{localStorage.setItem('tour','seen')}catch{}"};
    ${no3d ? 'HTMLCanvasElement.prototype.getContext=()=>null;' : ''}${init}`);
  await page.goto(`${home}/${frame ? 'frame' : place}${data && `+${encodeURIComponent(data)}`}/`);
  const p = frame ? page.frames()[1] : page;
  await ready(p);
  await p.evaluate(draw => { const S = dashcam.scene; if (S) { S.level(3); self.paint = S.st.draw; if (!draw) S.st.draw = () => {}; } }, draw);
  await p.evaluate('Promise.all([...document.fonts].map(f=>f.load())).then(()=>0)'); return { c, page, p, errs };
}
const frames = (p, n = 4) =>
  p.evaluate(async n => { for (let i = 0; i < n; i++) await new Promise(requestAnimationFrame); }, n);
/* `sec` seconds of the film, a little at a time as if it had been watched, then the camera where it's going */
const film = (p, sec = 3.2, step = .2) =>
  p.evaluate(
    async ([sec, step]) => {
      const S = dashcam.scene; if (!S) return;
      for (let t = 0; t < sec; t += step) { S.seek(step); await new Promise(requestAnimationFrame); await new Promise(requestAnimationFrame); }
      S.still(); for (let i = 0; i < 4; i++) await new Promise(requestAnimationFrame);
    },
    [sec, step],
  );

/* ---------- made-up runs, in the words DevSquad really records ---------- */
const TASK = 'Add a discount code to the checkout', NASTY = '<img src=x onerror=self.hacked=1><b>bold</b>',
  LONG = 'Round every invoice line to two decimals before the lines are added up, keep the old totals for invoices that were already sent, and tell me which';
const REASON =
  "The test failed before the change, but no tests ran after it, so nothing shows the change works: ERROR collecting tests/test_checkout_discount_codes.py - ModuleNotFoundError: No module named 'shop.checkout_codes'. Hint: make sure your test modules and packages have valid Python names and that the project was installed into the environment that runs them, then start this task again.";
const SAID = {
  plan: ['Apex', 'Creating the plan for this task...', 'The plan is ready, 14 lines.'],
  test: ['Gamma', 'Writing the test first, before any code exists...', "The test fails as it should: apply_code doesn't exist yet."],
  code: ['Alpha', 'Implementing the change in shop/checkout.py until the test passes...'],
  check: ['Gamma', 'Running the whole test suite in a sandbox copy (pytest -q)...'],
  fix: ['Alpha', 'Fixing the code (attempt #1)...'],
  review: ['Apex', 'Reviewing the diff with fresh eyes (goal and diff only)...', 'No problems found.'],
  pack: ['Delta', 'Preparing the branch name and the commit message...'],
};
const LINE = {
  plan: 'Apex plans your task',
  test: 'Gamma writes a test that has to fail first',
  code: 'Alpha writes the code',
  check: 'Gamma runs all your tests',
  fix: 'A test failed. Alpha fixes the code, try 1 of 3',
  review: 'Apex reads the change with fresh eyes',
  pack: 'Delta packs it up for you',
};
const AWAY = "DevSquad isn't answering. This goes on when it's back.", ACTS = '320 robots act out this one run.', EXAMPLE = 'Example, not your runs',
  FULL = 'plan test code check fix check review pack';
/* A run with these stages, 20 seconds each. The System speaks first */
function run(stages = '', more = {}) {
  const names = stages.split(' ').filter(Boolean), steps = [{ at: 0, agent: 'System', text: 'Analyzing repository context at shop...' }];
  let tries = 0;
  const list = names.map((stage, i) => {
    const at = 1 + i * 20, [agent, ...texts] = SAID[stage]; tries += stage === 'fix';
    texts.forEach((text, j) => steps.push({ at: at + j * 5, agent, text })); return { stage, at, try: tries };
  });
  return { id: 'task-1', goal: TASK, state: 'running', at: TODAY, seconds: names.length * 20 - 1, reason: '', decision: '', stages: list, steps, ...more };
}
const view = (kind, story, more = {}) => ({
  kind,
  story,
  shown: !story ? -1 : kind === 'ended' ? story.stages.length : story.stages.length - 1,
  others: [],
  runs: story ? [story] : [],
  ...more,
});
const show = (p, v) => p.evaluate(v => dashcam.view(v), v);
const past = (n, more = {}) =>
  Array.from({ length: n }, (_, i) =>
    run('plan test code check review pack', {
      id: `old-${i}`,
      goal: `Task number ${i}`,
      state: ['proven', 'unproven', 'stopped'][i % 3],
      at: TODAY - 86400 * (i + 1),
      seconds: 125 + i,
      reason: 'Because of this.',
      ...more,
    }),
  );

/* What a person sees and what the scene does */
const now = p =>
  p.evaluate(() => {
    const seen = e => {
        if (!e || !e.getClientRects().length) return false;
        for (let n = e; n && n !== document; n = n.parentElement) {
          const s = getComputedStyle(n); if (s.visibility === 'hidden' || +s.opacity < .1) return false;
        }
        return true;
      },
      text = id => { const e = document.getElementById(id); return seen(e) ? e.innerText.replace(/\s+/g, ' ').trim() : ''; };
    const S = dashcam.scene, R = S?.R() || [], i = S?.info(),
      red = c => { const m = c.match(/[\d.]+/g)?.map(Number); return m && (m[3] ?? 1) > .05 && m[0] > 130 && m[1] < 90 && m[2] < 90; },
      reds = [];
    for (const e of document.querySelectorAll('body *'))
      if (seen(e))
        for (const s of [getComputedStyle(e), getComputedStyle(e, '::before')])
          for (const k of ['color', 'backgroundColor', 'outlineColor', 'borderTopColor', 'fill'])
            if (red(s[k]) && (k !== 'outlineColor' || s.outlineStyle !== 'none')) reds.push(`${e.id || e.className || e.tagName} ${k} ${s[k]}`);
    const on = {};
    for (const r of R) if (r.workTo) on[['Apex', 'Gamma', 'Alpha', 'Delta'][r.k]] = (on[['Apex', 'Gamma', 'Alpha', 'Delta'][r.k]] || 0) + 1;
    return {
      all: document.body.innerText.replace(/\s+/g, ' '),
      line: text('line'),
      text: text('say'),
      stage: i?.stage,
      shape: i?.shape,
      stance: i?.stance,
      prop: i?.prop,
      robots: R.length,
      on,
      off: R.filter(r => r.f !== R[0].f || i.T < r.t0 + r.dur || r.p.distanceTo(r.f.at(r.i, i.T).p) > .02).length,
      red: [...new Set(reds), ...(R.some(r => r.redTo || r.red > .01 || r.doubtTo || (r.doubt || 0) > .01) ? ['a robot'] : [])],
      buttons: [...document.querySelectorAll('button,a[href]')].filter(e => seen(e) && !e.disabled).map(e => e.innerText.trim() || e.getAttribute('aria-label')),
      focus: document.activeElement?.id || document.activeElement?.tagName,
      hacked: !!self.hacked,
      panel: document.body.dataset.panel || '',
    };
  });
/* waits until the headline is this one, and gives the headline there is then */
const until = async (p, line, ms = 7000) => {
  for (const end = Date.now() + ms; ;) {
    const is = await p.evaluate("document.getElementById('line').textContent"); if (is === line || Date.now() > end) return is; await wait(p, 100);
  }
};
const press = (p, name) => p.getByRole('button', { name, exact: true }).first().click();
const has = (s, ...texts) => texts.filter(t => !s.all.includes(t)).map(t => `no "${t}"`),
  hasNot = (s, ...texts) => texts.filter(t => s.all.includes(t)).map(t => `has "${t}"`),
  told = (list, s) => list.filter(Boolean).join(', ') + (s ? ` | ${s.line} | ${s.text}` : '');

/* ---------- own: the page inside DevSquad ---------- */
const SHAPE = { plan: 'sphere', test: 'wall', code: 'tube', check: 'wall', fix: 'wheel', review: 'eye', pack: 'hand' },
  AGENT = { plan: 'Apex', test: 'Gamma', code: 'Alpha', check: 'Gamma', fix: 'Alpha', review: 'Apex', pack: 'Delta' };
const OWN = {};
for (const stage of Object.keys(SHAPE))
  OWN[`live at ${stage}`] = [
    {},
    async (p, ok) => {
      const upto = FULL.split(' ')
        .slice(0, FULL.split(' ').indexOf(stage) + 1)
        .join(' ');
      await show(p, view('live', run(upto))); await film(p);
      const s = await now(p), last = SAID[stage].at(-1);
      ok(
        s.line === LINE[stage] &&
          s.shape === SHAPE[stage] &&
          s.robots === 320 &&
          !s.off &&
          s.on[AGENT[stage]] === 80 &&
          Object.keys(s.on).length === 1 &&
          !s.red.length &&
          !has(s, `Your task: ${TASK}`, ACTS, last, 'so far').length,
        told(
          [`shape ${s.shape}, ${s.robots} robots, ${s.off} not there, lit ${JSON.stringify(s.on)}`, ...s.red, ...has(s, `Your task: ${TASK}`, ACTS, last, 'so far')],
          s,
        ),
      );
    },
  ];
Object.assign(OWN, {
  'ended, proven': [
    {},
    async (p, ok) => {
      await show(
        p,
        view('ended', run(FULL, { state: 'proven', seconds: 125, reason: 'Proven: the test failed before the change and the whole suite passes after it.' })),
      );
      await film(p);
      const s = await now(p), miss = has(s, `Your task: ${TASK}`, ACTS, '2:05');
      ok(
        s.line === 'Proven. Your change is ready for you' && s.shape === 'body' && /^thumb/.test(s.stance) && !s.off && !s.red.length && !miss.length,
        told([s.stance, s.off, ...s.red, ...miss], s),
      );
    },
  ],
  'ended, not proven': [
    { frame: true },
    async (p, ok) => {
      await show(p, view('ended', run('plan test code check', { state: 'unproven', reason: 'No tests ran after the change.' }))); await film(p);
      const s = await now(p);
      ok(
        s.line === 'Not proven' &&
          s.shape === 'body' &&
          s.stance === 'proud' &&
          !s.off &&
          !s.red.length &&
          !has(s, 'No tests ran after the change.', TASK, ACTS).length &&
          s.buttons.includes('Open the Review Desk') &&
          s.buttons.includes('Play again'),
        told([s.stance, ...s.red, s.buttons], s),
      );
    },
  ],
  'ended, stopped': [
    { frame: true },
    async (p, ok) => {
      await show(p, view('live', run('plan test'))); await film(p);
      await show(p, view('ended', run('plan test', { state: 'stopped', reason: 'The run failed before it finished: the model is gone' })));
      await film(p, 3); const s = await now(p);
      ok(
        s.line === 'The run stopped before its end' &&
          s.stage === 'home' &&
          !s.off &&
          !s.red.length &&
          !has(s, 'the model is gone', TASK, ACTS).length &&
          !s.buttons.includes('Open the Review Desk') &&
          s.buttons.includes('Play again'),
        told([s.stage, s.off, ...s.red, s.buttons], s),
      );
    },
  ],
  'what was decided about the change': [
    { frame: true, runs: () => [run(FULL, { state: 'proven', at: TODAY - 200 })] },
    async (p, ok) => {
      const seen = async () => {
        const s = await now(p); return [s.line, s.buttons.includes('Open the Review Desk'), s.buttons.includes('Play again')].join(' | ');
      };
      const WAITS = 'Proven. Your change is ready for you', want = (line, desk) => [line, desk, true].join(' | '), bad = [];
      const expect = async (line, desk) => { const got = await seen(); if (got !== want(line, desk)) bad.push(`${got}, not ${want(line, desk)}`); };
      /* a person decides while the ending is on show: the list says so, and nothing else on the page moves */
      site.runs[0].state = 'running'; await until(p, LINE.pack); site.runs[0].state = 'proven'; await until(p, WAITS); await film(p);
      await expect(WAITS, true);
      const place = () => p.evaluate(() => JSON.stringify([dashcam.scene.t0, dashcam.scene.R().map(r => [r.t0, r.i])])), before = await place(),
        asked = site.asked.filter(a => a !== 'runs').length;
      for (const [decision, line] of [['applied', 'Proven, and applied'], ['rejected', 'Proven, and rejected']]) {
        site.runs[0].decision = decision; await until(p, line); await expect(line, false);
      }
      if ((await place()) !== before) bad.push('the robots moved');
      if (site.asked.filter(a => a !== 'runs').length !== asked) bad.push('the story was asked for again');
      /* a replay of a run that was decided long ago, and the ones that aren't proven */
      const end = async (more, line, desk, kind = 'ended') => {
        const r = run(FULL, more); await show(p, view(kind, r, { shown: r.stages.length, runs: [] })); await expect(line, desk);
      };
      await end({ state: 'proven', decision: 'applied' }, 'Proven, and applied', false, 'replay');
      await end({ state: 'unproven' }, 'Not proven', true); await end({ state: 'unproven', decision: 'applied' }, 'Not proven, but applied', false);
      await end({ state: 'unproven', decision: 'rejected' }, 'Not proven, and rejected', false);
      await end({ state: 'proven', decision: 'later' }, WAITS, true); ok(!bad.length, bad);
    },
  ],
  '"No runs yet" only when DevSquad has said so': [
    { how: 'error', no3d: true },
    async (p, ok) => {
      const none = 'No runs yet. Give DevSquad a task in the chat.', bad = []; await until(p, AWAY); await press(p, 'My runs');
      const panel = () => p.evaluate("document.getElementById('runs').innerText.replace(/\\s+/g, ' ')"); let t = await panel();
      if (t.includes(none) || !t.includes(AWAY)) bad.push(`away: ${t}`); site.how = 'ok';
      await until(p, 'Four AI agents plan, test, write and check your code'); await press(p, 'My runs'); t = await panel();
      if (!t.includes(none)) bad.push(`a list without runs: ${t}`); site.how = 'error'; await until(p, AWAY); t = await panel();
      if (!t.includes(none)) bad.push(`away again: ${t}`); ok(!bad.length, bad);
    },
  ],
  'a slow first answer is no example': [
    { how: 'hang', no3d: true },
    async (p, ok) => {
      await wait(p, 1200); const s = await now(p); ok(!s.all.includes(EXAMPLE) && s.line === '' && s.text === 'The city is loading.', told([], s));
    },
  ],
  'the running time counts up': [
    {},
    async (p, ok) => {
      const r = run('plan test', { seconds: 69 }), time = async () => (await now(p)).text.match(/\d+:\d\d( so far)?/)?.[0];
      await show(p, view('live', r)); const a = await time(); await wait(p, 2100); const b = await time();
      await show(p, view('live', { ...r, seconds: 74 })); const c = await time();
      await show(p, view('live', { ...run('plan test code'), seconds: 90 }, { shown: 1 })); const d = await time();
      ok(a === '0:48 so far' && /^0:(49|5[01]) so far$/.test(b) && c === '0:53 so far' && d === '0:20', JSON.stringify([a, b, c, d]));
    },
  ],
  'before the first stage': [
    {},
    async (p, ok) => {
      await show(p, view('live', run(''))); await film(p); const s = await now(p);
      ok(s.line === 'DevSquad is starting' && s.stage === 'home' && !s.off && !has(s, TASK, ACTS).length, told([s.stage], s));
    },
  ],
  'silent, and DevSquad away': [
    {},
    async (p, ok) => {
      await show(p, { ...view('live', run('plan')), kind: 'offline' }); await film(p); const first = await now(p);
      ok(first.line === AWAY && first.shape === 'sphere' && !has(first, TASK, ACTS).length, told(['away from the start', first.shape], first));
      const r = run('plan test', { state: 'silent', at: TODAY - 39 }); await show(p, view('live', r)); await film(p); let s = await now(p);
      ok(s.line === LINE.test && !has(s, 'No news since 14:32', TASK, ACTS).length && !hasNot(s, 'so far', SAID.test[2]).length, told(['silent'], s));
      await show(p, { ...view('live', run('plan test')), kind: 'offline' }); await film(p, 1); s = await now(p);
      ok(s.line === AWAY && s.shape === 'wall' && !s.off && !has(s, TASK, ACTS).length && !hasNot(s, 'so far').length, told(['offline', s.shape], s));
    },
  ],
  'text from a run stays text': [
    { frame: true },
    async (p, ok, page) => {
      const r = run('plan test', { goal: NASTY, reason: NASTY });
      r.steps.forEach(s => { s.agent = s.agent === 'System' ? NASTY : s.agent; s.text = NASTY; });
      const seen = [],
        look = async what => { const s = await now(p); if (s.hacked || !s.all.includes(NASTY)) seen.push(what + (s.hacked ? ' RAN' : ' missing')); };
      await show(p, view('live', r, { others: [{ ...r, id: 'b' }] })); await look('live'); await show(p, view('ended', { ...r, state: 'unproven' }));
      await look('ended'); await press(p, 'My runs'); await look('My runs'); await p.press('body', 'Escape'); await openCrew(p, page);
      await look('the four'); await wait(p, 300);
      ok(!seen.length && !(await p.evaluate("document.querySelector('#stage img, #stage b b')")) && !(await now(p)).hacked, seen);
    },
  ],
  'idle: 23 lit rooms, and a click replays one': [
    { runs: () => past(23) },
    async (p, ok, page) => {
      await film(p, 7); let s = await now(p);
      const lit = await p.evaluate(() => {
        const S = dashcam.scene, c = i => S.lit(i).join(), dark = c(99);
        return { lit: Array.from({ length: 100 }, (_, i) => i).filter(i => c(i) !== dark), same: [0, 1, 2].map(c), dark };
      });
      ok(
        s.line === 'Give DevSquad a task, and watch it happen' &&
          s.stage === 'home' &&
          !has(s, 'Each lit room is one of your finished runs.').length &&
          s.buttons.includes('Play my last run'),
        told([s.stage, s.buttons], s),
      );
      ok(
        lit.lit.join() === Array.from({ length: 23 }, (_, i) => i).join() &&
          new Set(lit.same).size === 2 &&
          !lit.same.some(c => { const [r, g, b] = c.split(',').map(Number); return r > 150 && g < 100 && b < 100; }),
        JSON.stringify(lit),
      );
      /* the oldest is bottom left, so the second room is the second oldest */ const [x, y] = await p.evaluate(() => dashcam.scene.room(1));
      await page.mouse.move(x, y); await wait(p, 200); s = await now(p); ok(!has(s, 'Task number 21', 'Proven').length, told(['hover'], s));
      await page.mouse.click(x, y); await wait(p, 1200); s = await now(p);
      ok(s.line === LINE.plan && !has(s, 'Task number 21', 'Replay').length && s.buttons.includes('Stop'), told(['click', s.buttons], s));
    },
  ],
  'a dark room does nothing, and a run that begins clears the note about a lit one': [
    { runs: () => past(3) },
    async (p, ok, page) => {
      await film(p, 7); const [x, y] = await p.evaluate(() => dashcam.scene.room(47)); await page.mouse.click(x, y); await wait(p, 900);
      const s = await now(p); ok(s.line === 'Give DevSquad a task, and watch it happen' && !s.panel, told([s.panel], s));
      /* a run begins while the pointer rests on a lit room */ const lit = await p.evaluate(() => dashcam.scene.room(0));
      await page.mouse.move(...lit); await wait(p, 200);
      const tip = () => p.evaluate("!document.getElementById('tip').hidden"), before = await tip(); await show(p, view('live', run('plan')));
      ok(before && !(await tip()), `the note about a room: ${before}, ${await tip()}`);
    },
  ],
  'no run yet: the example': [
    { tour: true, frame: true },
    async (p, ok) => {
      await film(p, 8); let s = await now(p);
      ok(
        !has(s, EXAMPLE, 'Give DevSquad a task in the chat, and your own run plays here.').length && !(await p.evaluate("!document.getElementById('tour').hidden")),
        told(['start'], s),
      );
      const bad = [];
      for (const i of [0, 4, 7]) {
        await p.evaluate(i => dashcam.goTo(i), i); await film(p, 6); s = await now(p); if (s.off && i !== 4) bad.push(`${i}: ${s.off}`);
        if (!s.all.includes(EXAMPLE)) bad.push(`stage ${i} has no label`);
        if (/act out this one run/.test(s.all)) bad.push(`stage ${i} claims to be a run`);
      }
      await p.evaluate("dashcam.open('D8',0)"); if (!(await now(p)).all.includes(EXAMPLE)) bad.push('a team'); await p.press('body', 'Escape');
      for (const b of ['All results', 'What it does', 'Quick tour']) {
        await press(p, b); if (!(await now(p)).all.includes(EXAMPLE)) bad.push(b); await p.press('body', 'Escape');
      }
      await press(p, 'My runs'); if (!(await now(p)).all.includes('No runs yet. Give DevSquad a task in the chat.')) bad.push('My runs');
      ok(!bad.length, bad);
    },
  ],
  'from the example to the first own run': [
    {},
    async (p, ok) => {
      await p.evaluate("dashcam.goTo(3);dashcam.open('D8',0)"); await film(p, 2); site.runs = [run('plan', { goal: 'My first task' })];
      await until(p, LINE.plan); await film(p); const s = await now(p);
      ok(
        s.line === LINE.plan && s.shape === 'sphere' && !s.off && !s.panel && !has(s, 'My first task', ACTS).length && !s.all.includes(EXAMPLE),
        told([s.shape, s.off, s.panel], s),
      );
    },
  ],
  'a first task that fails at once, and a second one right after it': [
    { frame: true },
    async (p, ok) => {
      const failed = (id, goal, at) => run('plan', { id, goal, state: 'stopped', at, seconds: .4, reason: 'Ollama connection failed' }), bad = [];
      await until(p, 'Four AI agents plan, test, write and check your code'); site.runs = [failed('task-1', 'My first task', TODAY)];
      for (const [goal, more] of [['My first task', [failed('task-2', 'My second task', TODAY + 5)]], ['My second task', []]]) {
        for (const line of [LINE.plan, 'The run stopped before its end']) {
          const got = await until(p, line, 12000), s = await now(p); if (got !== line || has(s, goal, ACTS).length || s.all.includes(EXAMPLE)) bad.push(told([line], s));
        }
        if (!(await now(p)).all.includes('Ollama connection failed')) bad.push(`${goal}: no reason`); site.runs.unshift(...more);
      }
      ok(!bad.length, bad);
    },
  ],
  "the four agents, with this run's steps": [
    { size: [950, 420] },
    async (p, ok, page) => {
      const r = run('plan test code', { state: 'running' }); await show(p, view('live', r)); await film(p); await openCrew(p, page); await film(p, 3);
      let s = await now(p);
      const list = () =>
        p.evaluate(() => [...document.querySelectorAll('#team [data-b]')].map(b => [b.querySelector('b').textContent, b.querySelector('span').textContent].join(': ')));
      const want = r.steps.map(x => `${x.agent}: ${x.text}`), got = await list(),
        crew = await p.evaluate(() => {
          const c = dashcam.scene.crew;
          return { n: c.length, names: [...document.querySelectorAll('.who')].map(e => e.textContent).join(' '), near: c.every(r => r.p.z > 50) };
        });
      ok(
        got.join('|') === want.join('|') &&
          crew.n === 4 &&
          crew.near &&
          crew.names === 'Apex Gamma Alpha Delta' &&
          !has(s, TASK, 'Your run today at 14:32', 'Going on', ACTS).length,
        told([JSON.stringify(crew), got], s),
      );
      /* new steps come while somebody reads */ await p.evaluate(() => {
        const b = document.querySelector('#team .script'); b.scrollTop = 31;
        document.querySelectorAll('#team [data-b]')[1].focus({ preventScroll: true });
      });
      const place = () =>
          p.evaluate(() => [
            document.querySelector('#team .script').scrollTop,
            document.activeElement.textContent,
            document.querySelector('#team [aria-current]')?.textContent,
          ]),
        a = await place();
      await show(p, view('live', run('plan test code check', { state: 'running' }))); await film(p, 3); const b = await place(); s = await now(p);
      ok(a[0] > 0 && a.join() === b.join() && (await list()).length === want.length + 1 && s.stage === 'check', `lost the place: ${a} / ${b}, ${(await list()).length}`);
      await p.press('body', 'Escape'); await film(p, 3); s = await now(p);
      ok(!s.panel && !s.off && s.shape === 'wall' && s.on.Gamma === 80, told([s.off, s.shape, JSON.stringify(s.on)], s));
    },
  ],
  'the four agents without a mouse': [
    { frame: true },
    async (p, ok, page) => {
      const bad = [], SEE = 'See what each agent did', b = p.getByRole('button', { name: SEE });
      const seen = () =>
        p.evaluate(() => {
          const e = document.getElementById('crew'), r = e?.getBoundingClientRect();
          return e && !e.hidden && +getComputedStyle(e).opacity > .9 && r.width > 80 && r.height > 43 && r.left >= 0 && r.right <= innerWidth;
        });
      await show(p, view('idle', null, { runs: past(2) })); if (await b.count()) bad.push('there without a run');
      await show(p, view('live', run('plan test'))); await film(p); if (await seen()) bad.push('in view without the keyboard');
      await p.focus('#openFull'); await page.keyboard.press('Shift+Tab'); await page.keyboard.press('Shift+Tab');
      if (!(await seen())) bad.push('not in view with the keyboard on it'); await page.keyboard.press('Enter'); await film(p, 3);
      let s = await now(p);
      if (s.panel !== 'team' || !s.all.includes(SAID.test[2]) || !(await p.evaluate('dashcam.scene.crew?.length'))) bad.push('the panel stays shut');
      await page.keyboard.press('Escape');
      if ((await now(p)).focus !== 'crew' || !(await seen())) bad.push(`the keyboard is on ${(await now(p)).focus} afterwards`); ok(!bad.length, bad);
    },
  ],
  'the four agents without 3D': [
    { frame: true, no3d: true },
    async (p, ok, page) => {
      await show(p, view('ended', run('plan test code', { state: 'proven' }))); let s = await now(p);
      const there = s.buttons.includes('See what each agent did'); await press(p, 'See what each agent did'); s = await now(p);
      const open = s.panel === 'team' && !has(s, 'Analyzing repository', SAID.plan[2], SAID.code[1], ACTS).length;
      await page.keyboard.press('Escape'); s = await now(p);
      ok(there && open && !s.panel && s.focus === 'crew', told([there, open, s.panel, s.focus], s));
    },
  ],
  "paper between the four flies only where another agent's stage begins": [
    {},
    async (p, ok) => {
      const r = run('plan test code');
      r.steps.splice(4, 0, { at: 23, agent: 'System', text: 'Locked in.' }, { at: 24, agent: 'Apex', text: 'I look over it.' });
      r.steps.push({ at: 50, agent: 'Gamma', text: 'I wait.' }); await show(p, view('live', r)); await film(p); await p.evaluate('dashcam.crew()');
      await film(p, 2);
      const flew = await p.evaluate(async () => {
        const S = dashcam.scene, out = [], buttons = [...document.querySelectorAll('#team [data-b]')]; buttons[0].click(); S.seek(4);
        await new Promise(requestAnimationFrame);
        for (const b of buttons.slice(1)) {
          b.click(); let n = 0;
          for (let i = 0; i < 24; i++) {
            S.seek(.1); await new Promise(requestAnimationFrame); await new Promise(requestAnimationFrame); n = Math.max(n, S.info().pages);
          }
          out.push(n);
        }
        return out.join('');
      });
      const want = r.steps
        .slice(1)
        .map(x => +(x.text === SAID.test[1] || x.text === SAID.code[1]))
        .join('');
      ok(flew === want, `${flew}, not ${want}`);
    },
  ],
  'the four hand over the same pages as the swarm': [
    {},
    async (p, ok) => {
      const names = FULL.split(' ');
      await p.evaluate(() => {
        const S = dashcam.scene, { act, beat } = S, name = k => ['Apex', 'Gamma', 'Alpha', 'Delta'][k]; self.pages = { swarm: [], four: [] };
        S.act = (i, how) => { if (i >= 0) self.pages.swarm.push(how.pass.map(([a, b]) => `${name(a)} to ${name(b)}`)); act(i, how); };
        S.beat = (L, j, moved) => { if (moved && L[j].page) self.pages.four.push(`${name(L[j].page.from)} to ${name(L[j].page.to)}`); beat(L, j, moved); };
      });
      for (let i = 1; i <= names.length; i++) await show(p, view('live', run(names.slice(0, i).join(' '))));
      await p.evaluate(() => { dashcam.crew(); self.pages.four = []; document.querySelectorAll('#team [data-b]').forEach(b => b.click()); });
      const { swarm, four } = await p.evaluate('self.pages'), first = swarm.map(x => x[0]).filter(Boolean);
      ok(swarm.length === names.length && four.join() === first.join(), `four: ${four.join(', ')} | swarm: ${first.join(', ')}`);
    },
  ],
  "the time a hidden page slept isn't counted": [
    { frame: true, no3d: true, runs: () => [run('plan')] },
    async (p, ok, page) => {
      await until(p, LINE.plan);
      const height = h =>
          page.evaluate(h => { document.querySelector('iframe').style.height = h; }, h),
        time = async () => +(await now(p)).text.match(/0:(\d\d) so far/)?.[1];
      const before = await time(); await height('0'); await wait(p, 5000); site.how = 'hang'; await height(''); await wait(p, 900);
      const after = await time(); ok(before >= 18 && after - before <= 2, `${before} s before, ${after} s after`);
    },
  ],
  'without 3D, the same words': [
    { no3d: true, frame: true },
    async (p, ok) => {
      const bad = [];
      for (const [v, ...texts] of [
        [view('live', run('plan test')), LINE.test, TASK, ACTS, SAID.test[2]],
        [view('ended', run(FULL, { state: 'proven' })), 'Proven. Your change is ready for you', 'Open the Review Desk', 'Play again'],
        [view('ended', run('plan', { state: 'stopped', reason: 'The model is gone.' })), 'The run stopped before its end', 'The model is gone.'],
        [view('idle', null, { runs: past(2) }), 'Give DevSquad a task, and watch it happen', 'Play my last run'],
        [view('example', null), EXAMPLE, 'Give DevSquad a task in the chat, and your own run plays here.'],
      ]) { await show(p, v); bad.push(...has(await now(p), ...texts)); }
      await show(p, view('idle', null, { runs: past(2) })); await press(p, 'My runs');
      bad.push(...has(await now(p), 'Task number 0', 'Task number 1')); ok(!bad.length, bad);
    },
  ],
  'with reduced motion nobody flies': [
    { calm: true },
    async (p, ok) => {
      const bad = [];
      for (const v of [
        view('live', run('plan')),
        view('live', run('plan test')),
        view('live', run('plan test check')),
        view('ended', run('plan test check', { state: 'proven' })),
        view('ended', run('plan', { state: 'stopped' })),
      ]) {
        await show(p, v); await frames(p, 6);
        const s = await now(p), a = await p.evaluate(() => [dashcam.scene.R().map(r => r.p.toArray()), dashcam.scene.info().pages]);
        await frames(p, 4);
        const moved = await p.evaluate(a => dashcam.scene.R().filter((r, i) => Math.hypot(...r.p.toArray().map((x, j) => x - a[i][j])) > .2).length, a[0]);
        if (s.off || moved || a[1]) bad.push(`${s.line}: ${s.off} not there, ${moved} moving, ${a[1]} sheets`);
      }
      ok(!bad.length, bad);
    },
  ],
  'a shape stands within three seconds': [
    {},
    async (p, ok) => {
      const bad = [], steps = [], took = {};
      for (const stage of [...FULL.split(' '), 'end']) {
        steps.push(stage); await show(p, stage === 'end' ? view('ended', run(FULL, { state: 'proven' })) : view('live', run(steps.join(' '))));
        /* when the last of everything came to rest: robots, paper, and what's big: the giant with his glasses, the hand with its package, Alpha with the sparks */
        const last = await p.evaluate(async () => {
          const S = dashcam.scene, T = S.info().T, scene = S.st.scene, at = {},
            near = (o, x, y, z) => Math.hypot(o.position.x - x, o.position.y - y, o.position.z - z) < .01;
          at.robots = Math.max(...S.R().map(r => r.t0 + r.dur)) - T;
          while (S.info().T < T + 3.9) {
            S.seek(.03); await new Promise(requestAnimationFrame);
            const now = S.info().T - T, { prop, pages } = S.info(), big = name => scene.getObjectByName(name);
            const moving = { paper: pages > 0, giant: prop && prop !== 'hand' && Math.abs(S.st.giant.p.y) > .02 };
            if (prop === 'giant') {
              const g = big('glasses'); moving.glasses = !g.visible || !near(g, 0, 1.69, .15) || Math.abs(g.rotation.x) > .02;
            }
            if (prop === 'hand') { moving.hand = Math.abs(big('hand').position.y) > .02; moving.package = big('package').scale.x < .995; }
            if (prop === 'alpha') moving.sparks = !big('sparks').visible; for (const k in moving) if (moving[k]) at[k] = now;
          }
          return at;
        });
        took[stage] = last; for (const [what, t] of Object.entries(last)) if (!(t <= 3)) bad.push(`${stage}, ${what}: ${t.toFixed(2)} s`);
      }
      const all = ['fix giant', 'fix sparks', 'pack hand', 'pack package', 'end giant', 'end glasses'].filter(x => !((x = x.split(' ')), took[x[0]][x[1]] > .5));
      ok(!bad.length && !all.length, [...bad, ...all.map(x => `${x} was never seen moving`)]);
    },
  ],
  'nobody jumps, stands still in the air or lands on another': [
    {},
    async (p, ok) => {
      const all = await p.evaluate(
        async views => {
          const S = dashcam.scene, from = () => S.R().map(r => r.p.clone()); const rest = [];
          let speed = 0, air = 0, touch = 0; await new Promise(requestAnimationFrame);
          const step = async dt => {
            const a = from(), T = S.info().T; S.seek(dt); while (S.info().T < T + dt + .0001) await new Promise(requestAnimationFrame);
            const d = S.info().T - T; return S.R().map((r, i) => r.p.distanceTo(a[i]) / d);
          };
          for (const [v, sec] of views) {
            await step(.04); const flew = S.R().map(r => S.info().T > r.t0 && S.info().T < r.t0 + r.dur * .9); dashcam.view(v);
            await new Promise(requestAnimationFrame); let t = 0;
            while (t < sec) {
              const s = await step(.04), T = S.info().T; t += .04; speed = Math.max(speed, ...s);
              /* turning round takes one picture, hanging in the air more */ S.R().forEach((r, i) => {
                const u = (T - r.t0) / r.dur;
                rest[i] = s[i] < .4 && ((u > .12 && u < .8 && r.far > 5) || (t < .5 && flew[i] && r.p.distanceTo(r.f.at(r.i, T).p) > 3)) ? (rest[i] || 0) + 1 : 0;
                if (rest[i] === 3) air++;
              });
              const R = S.R(), old = R.filter(r => T < r.t0), there = R.filter(r => T > r.t0 + r.dur);
              for (const a of old) for (const b of there) if (a.p.distanceTo(b.p) < .5) touch++;
            }
          }
          return { speed, air, touch };
        },
        [
          [view('live', run('plan test code')), 4],
          [view('live', run('plan test code check')), 4],
          [view('live', run('plan test code check fix')), 1.3],
          [view('live', run('plan test code check fix check')), 1.2],
          [view('live', run('plan test code check fix check review')), 4],
          [view('live', run(FULL)), 4],
          [view('ended', run(FULL, { state: 'proven' })), 4],
          [view('live', run('plan', { id: 'next' })), 4],
          [view('ended', run('plan', { id: 'next', state: 'stopped' })), 4],
        ],
      );
      ok(all.speed < 110 && !all.air && !all.touch, JSON.stringify(all));
    },
  ],
  'the same wall again: a ripple, and Gamma lights up again': [
    {},
    async (p, ok) => {
      await show(p, view('live', run('plan test'))); await film(p, 4);
      const before = await p.evaluate(() => dashcam.scene.R().map(r => r.p.toArray())); await show(p, view('live', run('plan test check')));
      const got = await p.evaluate(async before => {
          const S = dashcam.scene, T = S.info().T;
          let dark = 0, high = 0, fly = 0;
          while (S.info().T < T + 3) {
            S.seek(.06); await new Promise(requestAnimationFrame); dark = Math.max(dark, S.R().filter(r => r.k === 1 && r.work < .3).length);
            S.R().forEach((r, i) => { const d = Math.hypot(...r.p.toArray().map((x, j) => x - before[i][j])); high = Math.max(high, d); });
            fly += S.R().filter(r => r.fly).length;
          }
          return { dark, high, fly };
        }, before),
        s = await now(p);
      ok(
        got.dark > 20 && got.high > .4 && got.high < 2.5 && !got.fly && s.on.Gamma === 80 && !s.off && s.line === LINE.check,
        told([JSON.stringify(got), JSON.stringify(s.on)], s),
      );
    },
  ],
  'a long stage stays alive': [
    {},
    async (p, ok) => {
      const still = []; const steps = [];
      for (const stage of ['plan', 'test', 'code', 'check', 'fix', 'check', 'review', 'pack']) {
        steps.push(stage); await show(p, view('live', run(steps.join(' ')))); await film(p, 14, .5);
        const d = await p.evaluate(async () => {
          const S = dashcam.scene, a = S.R().map(r => S.spot(r, 'chest')); S.seek(1.3);
          for (let i = 0; i < 4; i++) await new Promise(requestAnimationFrame);
          return (S.R().reduce((n, r, i) => { const [x, y] = S.spot(r, 'chest'); return n + Math.hypot(x - a[i][0], y - a[i][1]); }, 0) / 320);
        });
        if (!(d > .25)) still.push(`${stage} moves ${d.toFixed(3)} px`);
      }
      ok(!still.length, still);
    },
  ],
  'opened in the middle, by itself': [
    { runs: () => [run('plan test code check', { goal: 'Already going on' }), ...past(4)] },
    async (p, ok) => {
      let s = await now(p); ok(s.line === LINE.check && !has(s, 'Already going on', ACTS).length && s.stage === 'check', told([s.stage], s));
      await film(p); s = await now(p); ok(s.shape === 'wall' && !s.off, told([s.shape, s.off], s));
      ok(site.asked.length > 1 && site.asked.every(a => /^runs(\/[\w-]+)?$/.test(a)), site.asked);
    },
  ],
  'messages to the Studio around it': [
    { frame: true, runs: () => past(2) },
    async (p, ok, page) => {
      const got = () => page.evaluate('JSON.stringify(got.splice(0))'), one = (d, more) => JSON.stringify([{ devsquad: d, ...more, origin: true, frame: true }]);
      await press(p, 'Full screen'); await wait(p, 100); const a = await got(); await p.press('body', 'Escape'); await wait(p, 100);
      const b = await got(); await press(p, 'My runs'); await p.press('body', 'Escape'); await wait(p, 100);
      const c = await got(), shut = !(await now(p)).panel; const r = run(FULL, { state: 'proven' }); await show(p, view('ended', r));
      await press(p, 'Open the Review Desk'); await wait(p, 100); const d = await got();
      ok(a === one('full') && b === one('escape') && c === '[]' && shut && d === one('review', { run: r.id }), [a, b, c, shut, d]);
    },
  ],
  'alone, without the Studio around it': [
    {},
    async (p, ok, page) => {
      await show(p, view('ended', run(FULL, { state: 'unproven', reason: 'x' }))); const s = await now(p);
      ok(!s.buttons.includes('Full screen') && !s.buttons.includes('Open the Review Desk') && s.buttons.includes('Open DevSquad'), s.buttons);
      await p.getByText('Open DevSquad').click(); await wait(p, 400); ok((await page.title()) === 'The Studio', await page.title());
    },
  ],
  'My runs': [
    {
      runs: () => [run('plan test', { id: 'going', goal: 'The new one', seconds: 65 }), run('plan', { id: 'quiet', goal: 'The quiet one', state: 'silent' }), ...past(3)],
    },
    async (p, ok) => {
      await press(p, 'My runs'); let s = await now(p);
      const rows = await p.evaluate(() =>
          [...document.querySelectorAll('#runs button')].filter(b => !b.matches('.close')).map(b => b.innerText.replace(/\s+/g, ' ').trim()),
        ),
        want = [
          ['The new one', 'today 14:32', '1:0', 'Going on'],
          ['The quiet one', 'today 14:32', '0:19', 'Silent'],
          ['Task number 0', '26 Dec 14:32', '2:05', 'Proven'],
          ['Task number 1', '25 Dec 14:32', '2:06', 'Not proven'],
          ['Task number 2', '24 Dec 14:32', '2:07', 'Stopped'],
        ];
      ok(rows.length === 5 && want.every((w, i) => w.every(t => rows[i].includes(t))) && !s.red.length && s.focus !== 'BODY' && s.all.includes(ACTS), [
        JSON.stringify(rows),
        s.focus,
        ...s.red,
      ]);
      await p.focus('#runs button:not(.close) >> nth=2'); site.runs[0].goal = 'The new one, renamed'; await wait(p, 3300); s = await now(p);
      ok(
        s.all.includes('The new one, renamed') && (await p.evaluate("document.activeElement.innerText.includes('Task number 0')")),
        'the list was rebuilt under the reader',
      );
      await p.press('#runs button:not(.close) >> nth=2', 'Enter'); await wait(p, 900); s = await now(p);
      ok(s.line === LINE.plan && !s.panel && !has(s, 'Task number 0', 'Replay', '26 Dec 14:32').length && s.focus !== 'BODY', told([s.panel, s.focus], s));
    },
  ],
  'a replay, to its end, again, and stop': [
    { runs: () => past(2) },
    async (p, ok) => {
      await press(p, 'Play my last run'); await wait(p, 700); let s = await now(p);
      ok(
        s.line === LINE.plan &&
          !has(s, 'Task number 0', 'Replay', '26 Dec 14:32', ACTS).length &&
          s.buttons.includes('Stop') &&
          !s.buttons.includes('Play again') &&
          !s.all.includes('so far'),
        told(s.buttons, s),
      );
      await press(p, 'Stop'); await wait(p, 500); await film(p); s = await now(p);
      ok(s.line === 'Give DevSquad a task, and watch it happen' && s.stage === 'home' && !s.off && s.focus !== 'BODY', told([s.focus, s.off], s));
      const r = past(1)[0]; await show(p, view('replay', r, { shown: r.stages.length })); s = await now(p);
      ok(
        s.line === 'Proven. Your change is ready for you' && s.buttons.includes('Play again') && s.buttons.includes('Stop') && !has(s, 'Replay', ACTS).length,
        told(s.buttons, s),
      );
    },
  ],
  'the other run': [
    { runs: () => [run('plan', { id: 'b', goal: 'The second' }), run('plan test', { id: 'a', goal: 'The first', at: TODAY - 100, seconds: 9000 })] },
    async (p, ok) => {
      let s = await now(p); const b = p.getByRole('button', { name: 'Show the other run' });
      ok(s.all.includes('The second') && (await b.count()) === 1 && (await b.getAttribute('title')).includes('The first'), told(s.buttons, s));
      await b.click(); await wait(p, 700); s = await now(p);
      ok(s.line === LINE.test && s.all.includes('The first') && s.buttons.includes('Show the other run'), told(s.buttons, s));
    },
  ],
  'the eight stages keep their place when the round button comes or goes': [
    { no3d: true },
    async (p, ok, page) => {
      const bad = [], r = run(FULL, { state: 'proven' }), views = { idle: view('idle', null, { runs: [r] }), live: view('live', run('plan')), ended: view('ended', r), replay: view('replay', r) };
      for (const [width, height] of [[1440, 900], [950, 775], [640, 620], [390, 844]]) {
        await page.setViewportSize({ width, height }); const at = {}, round = {};
        for (const [name, v] of Object.entries(views)) {
          await show(p, v); [at[name], round[name]] = await p.evaluate(() => {
            const box = document.getElementById('stages').getBoundingClientRect(); return [[box.left, box.right].map(Math.round).join(), !document.getElementById('play').hidden];
          });
        }
        if (round.live || !round.replay) bad.push(`the round button: ${JSON.stringify(round)}`);
        if (new Set(Object.values(at)).size > 1) bad.push(`${width}x${height}: ${JSON.stringify(at)}`);
      }
      ok(!bad.length, bad);
    },
  ],
  'the stages show where the run is': [
    {},
    async (p, ok) => {
      await show(p, view('live', run('plan test code')));
      const got = await p.evaluate(() => {
        const L = [...document.querySelectorAll('#stages > li')],
          dim = L.map(l => {
            let o = 1; for (let e = l.querySelector('b'); e && e.id !== 'film'; e = e.parentElement) o *= +getComputedStyle(e).opacity;
            return o < .8 ? 'dim' : 'on';
          });
        return {
          dim: dim.join(' '),
          buttons: document.querySelectorAll('#stages button').length,
          now: document.querySelector('#stages [aria-current]')?.innerText.replace(/\s+/g, ' '),
        };
      });
      ok(got.dim === 'on on on dim dim dim dim dim' && !got.buttons && /^Code/.test(got.now), JSON.stringify(got));
    },
  ],
  'at most 30 pictures a second, and none unseen': [
    { frame: true, runs: () => [run('plan')] },
    async (p, ok, page) => {
      const count = ms =>
        p.evaluate(async ms => {
          let n = 0; dashcam.scene.st.draw = () => { n++; }; const t = performance.now(); await new Promise(r => setTimeout(r, ms));
          return +((n * 1000) / (performance.now() - t)).toFixed(1);
        }, ms);
      const live = await count(3000); await page.evaluate("document.querySelector('iframe').style.height='0'"); await wait(p, 200);
      const flat = await count(700); await page.evaluate("document.querySelector('iframe').style.height=''"); await wait(p, 200);
      const back = await count(1000); await p.evaluate("Object.defineProperty(document,'hidden',{configurable:true,get:()=>true})");
      await wait(p, 300);
      const n = site.asked.length, hidden = await count(2500), asked = site.asked.length - n;
      await p.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))"); await wait(p, 400);
      const after = site.asked.length - n; await show(p, view('idle', null, { runs: past(3) })); const idle = await count(1000);
      ok(
        live > 22 && live <= 30.5 && idle > 40 && !flat && back > 20 && back <= 31.1 && !hidden && !asked && after > 0,
        JSON.stringify({ live, idle, flat, back, hidden, asked, after }),
      );
    },
  ],
  'DevSquad answers nonsense, or not at all, and comes back': [
    { runs: () => [run('plan')], no3d: true, init: SOON() },
    async (p, ok) => {
      const bad = [];
      for (const how of ['error', 'nonsense', 'down', 'hang']) {
        site.how = how; const gone = await until(p, AWAY); if (gone !== AWAY) bad.push(`${how}: ${gone}`); site.how = 'ok';
        const back = await until(p, LINE.plan); if (back !== LINE.plan) bad.push(`after ${how}: ${back}`);
      }
      site.runs = []; await until(p, 'Four AI agents plan, test, write and check your code'); const s = await now(p);
      if (!s.all.includes(EXAMPLE)) bad.push(`gone: ${s.line}`); ok(!bad.length, bad);
    },
  ],
  'the browser stands still for eleven seconds while an answer is on its way': [
    { runs: () => [run('plan')], no3d: true },
    async (p, ok) => {
      const first = await until(p, LINE.plan); site.how = 'slow'; await wait(p, 1500);
      const seen = await p.evaluate(async () => {
        const e = document.getElementById('line'), seen = []; new MutationObserver(() => seen.push(e.textContent)).observe(e, { childList: true, characterData: true, subtree: true });
        for (const began = performance.now(); performance.now() - began < 11000;); await new Promise(f => setTimeout(f, 2500)); return seen;
      });
      ok(first === LINE.plan && !seen.length, [first, ...seen]);
    },
  ],
  'the keyboard stays in the chat when a run begins or ends': [
    { frame: true, runs: () => past(2) },
    async (p, ok, page) => {
      await p.focus('#again'); await page.evaluate("document.body.appendChild(document.createElement('input')).focus()");
      const typing = () => page.evaluate('document.activeElement.tagName'), seen = []; site.runs = [run('plan'), ...past(2)];
      seen.push(await until(p, LINE.plan), await typing()); await p.evaluate('dashcam.crew()');
      await page.evaluate("document.querySelector('input').focus()"); site.runs = [run('plan', { state: 'proven' }), ...past(2)];
      seen.push(await until(p, 'Proven. Your change is ready for you'), await typing()); site.runs = []; await show(p, view('example', null));
      await p.evaluate("dashcam.open('D8',0)"); await page.evaluate("document.querySelector('input').focus()");
      await show(p, view('live', run('plan'))); seen.push(await typing(), (await now(p)).panel);
      ok(seen.join() === [LINE.plan, 'INPUT', 'Proven. Your change is ready for you', 'INPUT', 'INPUT', ''].join(), seen.join(' | '));
    },
  ],
  'open all day: nothing piles up': [
    { init: TIMERS() },
    async (p, ok, page) => {
      const day = n =>
          p.evaluate(
            async ([n, stories]) => {
              for (let i = 0; i < n; i++) {
                const s = stories[i % stories.length];
                dashcam.view({ ...s, story: s.story && { ...s.story, id: `day-${i}`, seconds: i }, runs: s.runs.map(r => ({ ...r, id: `${r.id}-${i}` })) });
                dashcam.scene.seek(4); await new Promise(requestAnimationFrame); await new Promise(requestAnimationFrame);
                if (i % 9 === 0) { dashcam.crew(); document.querySelector('#team .close')?.click(); }
                if (i % 9 === 4) { document.getElementById('openRuns').click(); document.querySelector('#runs .close').click(); }
              }
            },
            [
              n,
              [
                view('live', run('plan')),
                view('live', run('plan test')),
                view('live', run('plan test check')),
                view('ended', run('plan test check', { state: 'proven' })),
                view('idle', null, { runs: past(30) }),
                view('live', run('plan fix')),
                view('ended', run('plan', { state: 'stopped' })),
              ],
            ],
          ),
        cdp = await page.context().newCDPSession(page);
      const size = async () => {
        await cdp.send('HeapProfiler.enable'); for (let i = 0; i < 3; i++) await cdp.send('HeapProfiler.collectGarbage');
        const { nodes, jsEventListeners } = await cdp.send('Memory.getDOMCounters'), { usedSize } = await cdp.send('Runtime.getHeapUsage');
        return {
          nodes,
          listeners: jsEventListeners,
          mb: usedSize / 1048576,
          timers: await p.evaluate('timers.size'),
          all: await p.evaluate("document.querySelectorAll('*').length"),
        };
      };
      await day(70); await wait(p, 500); const a = await size(); await day(280); await wait(p, 500); const b = await size();
      ok(b.nodes - a.nodes < 60 && b.listeners - a.listeners < 20 && b.mb - a.mb < 1.5 && b.timers <= a.timers && b.all === a.all, JSON.stringify([a, b]));
    },
  ],
});
/* ten seconds without an answer pass in one, and the timers that wait are counted */
/* the page looks at its clock once a second, ten times, before it stops waiting for an answer */
function SOON() { return 'const si=self.setInterval;self.setInterval=(f,ms,...a)=>si(f,ms===1000?100:ms,...a);'; }
function TIMERS() {
  return "self.timers=new Set();for(const[a,b]of[['setTimeout','clearTimeout'],['setInterval','clearInterval']]){const s=self[a],c=self[b];self[a]=(f,ms,...x)=>{const id=s((...y)=>{if(a==='setTimeout')timers.delete(id);f(...y);},ms,...x);timers.add(id);return id;};self[b]=id=>{timers.delete(id);c(id);};}";
}
/* a click on a robot that nobody stands in front of */
async function openCrew(p, page) {
  for (let i = 0; i < 6; i++) {
    const [x, y] = await p.evaluate(i => {
      const S = dashcam.scene, R = S.R(); return S.screen(R[40 * i + 1]);
    }, i);
    await page.mouse.click(x, y); await wait(p, 150); if ((await now(p)).panel) return;
  }
  throw Error('no robot could be clicked');
}

async function own() {
  for (const name of mine(Object.keys(OWN).filter(n => n.includes(MORE.join(' '))))) {
    const [how, check] = OWN[name]; Object.assign(site, { runs: how.runs?.() || [], how: how.how || 'ok', asked: [] });
    let o, n = 0;
    try {
      o = await open(how); await check(o.p, (ok, more) => say(name + (n++ ? ` (${n})` : ''), ok, more), o.page);
      if (o.errs.length) say(`${name} (errors)`, false, [...new Set(o.errs)].join(' | '));
    } catch (e) { say(name, false, e.message.split('\n')[0]); }
    await o?.c.close();
  }
}

/* ---------- layout: on every kind of screen, does anything cover what it shouldn't? ---------- */
const SIZES = [
  [1000, 523],
  [320, 568, 1],
  [390, 664, 1],
  [844, 390, 1],
  [1280, 600],
  [390, 844, 1],
  [768, 1024, 1],
  [1366, 657],
  [430, 932, 1],
  [740, 360, 1],
  [568, 320, 1],
  [667, 375, 1],
  [1024, 768, 1],
  [1440, 900],
  [360, 740, 1],
  [820, 1180, 1],
  [1728, 1000],
  [2560, 1300],
  [950, 775],
  [640, 620],
  /* where the name has its one line and a wide panel comes near it */
  [1100, 760],
  [1190, 775],
];
const PUBLIC = [
  ['start', 'dashcam.endTour()'],
  ...[0, 1, 2, 3, 4, 5].map(i => [`tour ${i}`, `dashcam.tour(${i})`]),
  ['stage plan', 'dashcam.endTour();dashcam.goTo(0)'],
  ['stage test', 'dashcam.goTo(1)'],
  ['stage review', 'dashcam.goTo(5)'],
  ['result', 'dashcam.goTo(7)'],
  ['team', "dashcam.open('D6',0)"],
  ['long team', "dashcam.open('D10',0)"],
  ['results', "document.querySelector('#team .close').click();document.getElementById('openResults').click()"],
  ['what it does', 'dashcam.about()'],
];
const longRun = (stages, more) => {
    const r = run(stages, { goal: LONG, ...more }); r.steps.forEach((s, i) => { if (i % 3 === 2) s.text = REASON; }); r.steps.at(-1).text = REASON;
    return r;
  },
  seeOwn = v => `document.querySelector('.sheet:not([hidden]) .close')?.click();dashcam.view(${JSON.stringify(v)})`;
const MINE = () => {
  const other = [run('plan', { id: 'b', goal: LONG })],
    hundred = [longRun('plan test', { id: 'task-1' }), ...past(98), run('plan', { id: 'z', goal: LONG, state: 'unproven' })];
  return [
    ['idle', seeOwn(view('idle', null, { runs: past(23) }))],
    ['idle, another run', seeOwn(view('idle', null, { runs: past(23), others: other }))],
    ['starting', seeOwn(view('live', longRun('')))],
    ['plan', seeOwn(view('live', run('plan')))],
    ['fix', seeOwn(view('live', longRun('plan test code check fix'), { others: other }))],
    ['silent', seeOwn(view('live', longRun('plan test', { state: 'silent' })))],
    ['pack', seeOwn(view('live', longRun(FULL)))],
    [
      'proven',
      seeOwn(
        view('ended', longRun(FULL, { state: 'proven', reason: 'Proven: the test failed before the change and the whole suite passes after it.' }), { others: other }),
      ),
    ],
    ['not proven', seeOwn(view('ended', longRun(FULL, { state: 'unproven', reason: REASON }), { others: other }))],
    ['stopped', seeOwn(view('ended', longRun('plan', { state: 'stopped', reason: REASON }), { others: other }))],
    ['replay', seeOwn(view('replay', longRun(FULL, { state: 'unproven' }), { shown: 5, others: other }))],
    ['end of a replay', seeOwn(view('replay', longRun(FULL, { state: 'unproven', reason: REASON }), { shown: 8, others: other }))],
    ['away', seeOwn({ ...view('live', longRun('plan test')), kind: 'offline' })],
    ['the four', `${seeOwn(view('live', longRun('plan test code'), { runs: hundred }))};dashcam.crew()`],
    ['the button for the keyboard', `${seeOwn(view('live', longRun('plan test code'), { others: other }))};document.getElementById('crew').focus()`],
    ['my runs', "document.querySelector('.sheet:not([hidden]) .close')?.click();document.getElementById('openRuns').click()"],
    ['example', seeOwn(view('example', null))],
    ['example, tour 5', 'dashcam.tour(5)'],
    ['example, test', 'dashcam.endTour();dashcam.goTo(1)'],
    ['example, result', 'dashcam.goTo(7)'],
    ['example, team', "dashcam.open('D10',0)"],
    ['example, results', "document.querySelector('#team .close').click();document.getElementById('openResults').click()"],
    ['example, what it does', 'dashcam.about()'],
  ];
};
const ENDED = 'for(const a of document.getAnimations())a.finish()';
const PLAIN = () => MINE().filter(([name]) => /^(fix|end of a replay|the four|idle|example)$/.test(name));
const cover = () => {
  const out = [], W = innerWidth, H = innerHeight,
    vis = e => {
      if (!e || !e.getClientRects().length) return false;
      for (let n = e; n && n !== document; n = n.parentElement) {
        const s = getComputedStyle(n); if (s.visibility === 'hidden' || +s.opacity < .1) return false;
      }
      return true;
    },
    box = e => { const r = e.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom }; };
  /* where the letters are, as far as the box around them lets them be seen */
  const ink = e => {
    const g = document.createRange(), B = box(e); g.selectNodeContents(e);
    const q = [...g.getClientRects()].filter(r => r.width > 1 && r.top < B.b - 2);
    return q.length
      ? {
          l: Math.min(...q.map(r => r.left)),
          t: Math.min(...q.map(r => r.top)),
          r: Math.max(...q.map(r => r.right)),
          b: Math.min(B.b, Math.max(...q.map(r => r.bottom))),
        }
      : B;
  };
  const hit = (a, b, by = 2) => Math.min(a.r, b.r) - Math.max(a.l, b.l) > by && Math.min(a.b, b.b) - Math.max(a.t, b.t) > by,
    $ = s => [...document.querySelectorAll(s)].filter(vis),
    n = b => `${b.l | 0},${b.t | 0} to ${b.r | 0},${b.b | 0}`;
  const tour = $('#tour')[0], sheet = $('.sheet')[0], film = $('#film')[0], name = $('.name')[0], heads = $('main > header .quiet'),
    h1 = $('#line')[0],
    note = $('#note')[0],
    tags = $('.tag'),
    who = $('.who'),
    floor = $('.floor'),
    add = (a, A, b, B, by) => hit(A, B, by) && out.push(`${a} (${n(A)}) meets ${b} (${n(B)})`);
  if (document.documentElement.scrollWidth > W || document.documentElement.scrollHeight > H + 1) out.push('the page scrolls');
  if (document.body.dataset.own !== undefined && !sheet && !h1 && !tour) out.push('no headline');
  if (document.body.dataset.own !== undefined && !sheet && !tour && h1?.closest('#say').getBoundingClientRect().bottom > H) out.push('the text leaves the screen');
  const solid = [
    ['the name', name && ink(name)],
    ...heads.map(e => [`button ${e.textContent}`, box(e)]),
    ['the headline', h1 && ink(h1)],
    ['the note', note && note.textContent && ink(note)],
    ...$('#time').map(e => ['the time', ink(e)]),
    ...$('#mine > *').map(e => [`"${e.textContent.slice(0, 16)}"`, ink(e)]),
    ...$('#acts button, #acts a').map(e => [`button ${e.textContent}`, box(e)]),
    ['the stage bar', film && box(film)],
  ].filter(x => x[1]);
  for (let i = 0; i < solid.length; i++) for (let j = i + 1; j < solid.length; j++) add(...solid[i], ...solid[j]);
  if (document.body.dataset.own !== undefined && W > 1040) {
    if (!name) out.push('the name is hidden'); const next = name && heads.length ? box(heads[0]).l - ink(name).r : 99;
    if (next < 12) out.push(`only ${next | 0} px between the name and ${heads[0].textContent}`);
  }
  const top = sheet && box(sheet), card = tour && box(tour), step = document.body.dataset.tour;
  for (const [a, A] of solid) {
    if (card && !(step === '5' && /^button/.test(a))) add('the tour card', card, a, A);
    if (step === '5' && card && /^button (Quick|What|All)/.test(a)) add('the tour card', card, a, A);
    if (top) {
      const cut = hit(A, top) && !(A.l >= top.l - 1 && A.t >= top.t - 1 && A.r <= top.r + 1 && A.b <= top.b + 1);
      if (cut) out.push(`the panel cuts ${a}`);
    }
  }
  if (card && top) add('the tour card', card, 'the panel', top);
  if (card && (card.l < 0 || card.t < 0 || card.r > W || card.b > H)) out.push('the tour card leaves the screen'); const ring = $('#ring')[0];
  if (ring && tour) {
    const R = box(ring), at = step === '3' ? film : step === '4' ? sheet : null;
    if (at) {
      const q = box(at), d = Math.max(Math.abs(R.l - q.l), Math.abs(R.r - q.r), Math.abs(R.t - q.t), Math.abs(R.b - q.b));
      if (d > 14) out.push(`the frame is ${d | 0} px off (${n(R)}, should be ${n(q)})`);
    }
    if (step === '5')
      for (const e of heads.filter(e => /^(Quick|What|All)/.test(e.textContent))) {
        const q = box(e); if (q.l < R.l - 1 || q.r > R.r + 1 || q.t < R.t - 1 || q.b > R.b + 1) out.push(`the frame misses ${e.textContent}`);
      }
  }
  for (const g of [tags, who, floor])
    for (let i = 0; i < g.length; i++) {
      const A = box(g[i]);
      if (A.l < -1 || A.r > W + 1 || A.t < -1 || A.b > H + 1) out.push(`label ${g[i].textContent.slice(0, 24)} leaves the screen`);
      for (let j = i + 1; j < g.length; j++) add(`label ${g[i].textContent.slice(0, 20)}`, A, `label ${g[j].textContent.slice(0, 20)}`, box(g[j]), 1);
      for (const [b, B] of solid) add(`label ${g[i].textContent.slice(0, 24)}`, A, b, B);
      if (card) add(`label ${g[i].textContent.slice(0, 24)}`, A, 'the tour card', card);
      if (top) add(`label ${g[i].textContent.slice(0, 24)}`, A, 'the panel', top);
    }
  const S = dashcam.scene;
  if (S) {
    for (const g of tags) {
      const G = box(g); let c = 0;
      for (const r of S.R()) { const [x, y] = S.spot(r, 'chest'); if (x > G.l + 6 && x < G.r - 6 && y > G.t + 6 && y < G.b - 6) c++; }
      if (c > 5) out.push(`label ${g.textContent.slice(0, 20)} covers ${c} robots`);
    }
    const crew = S.crew || [];
    if (crew.length && sheet && sheet.id === 'team') {
      const bad = [];
      for (const r of crew) {
        const a = S.spot(r, 'head', .12), f = S.spot(r, 'foot.L', -.06), m = { l: a[0] - 4, r: a[0] + 4, t: a[1], b: f[1] };
        if (a[0] < 0 || a[0] > W || a[1] < 0 || f[1] > H) bad.push('leaves the screen'); if (hit(m, top, 0)) bad.push('is behind the panel');
        if (card && hit(m, card, 0)) bad.push('is behind the tour card');
        for (const e of [name, ...heads].filter(Boolean)) if (hit(m, box(e), 0)) bad.push('is behind the header');
      }
      if (bad.length) out.push(`${bad.length} times a robot of the team ${[...new Set(bad)].join(', ')}`);
    }
    if (card && ['1', '2'].includes(step)) {
      const b = S.subject(),
        c = (Math.max(0, Math.min(b.r, card.r) - Math.max(b.l, card.l)) * Math.max(0, Math.min(b.b, card.b) - Math.max(b.t, card.t))) / ((b.r - b.l) * (b.b - b.t));
      if (c > .04) out.push(`the tour card covers ${Math.round(c * 100)}% of what it explains`);
    }
    if (!sheet && (S.info().stage !== 'home' || (document.body.dataset.own !== undefined && !card))) {
      const b = S.subject(), own = document.body.dataset.own !== undefined;
      if (b.t < -2 || b.l < -2 || b.r > W + 2) out.push(`the shape leaves the screen (${n(b)})`);
      for (const [a, A] of solid.filter(([a]) => a === 'the note' || (own && /^("|the headline|the time)/.test(a))))
        if (hit(A, { l: b.l + (b.r - b.l) * .12, r: b.r - (b.r - b.l) * .12, t: b.t + (b.b - b.t) * .12, b: b.b }))
          out.push(`the shape (${n(b)}) runs into ${a} (${n(A)})`);
      if (own && b.b - b.t < H * .12) out.push(`the robots are tiny (${n(b)})`);
    }
  }
  for (const e of $('button, .acts a')) {
    if (sheet && !sheet.contains(e) && !(tour && tour.contains(e))) continue; const r = e.getBoundingClientRect();
    if (e.scrollWidth > e.clientWidth + 2 && !e.closest('ol')) out.push(`text spills: ${e.textContent.slice(0, 24)}`);
    if (!e.closest('.runs,.script,.table') && (r.left < -1 || r.right > W + 1 || r.top < -1 || r.bottom > H + 1))
      out.push(`button ${e.textContent.slice(0, 20) || e.id} leaves the screen`);
    if (document.body.dataset.own !== undefined && !e.closest('.runs,ol') && r.height < 43.5)
      out.push(`button ${e.textContent.slice(0, 20) || e.id} is only ${r.height | 0} px high`);
  }
  return [...new Set(out)];
};
/* How well the name and the logo can be read: the lowest contrast of the dark letters with what is behind them, over the whole line. With the robots out, a black scene
   counts, because nothing can be worse. At home the sky is behind the name, so there the page draws a real picture */
let lens; // a page of its own that looks at the pictures
async function contrast(page, p) {
  const { lines, home } = await p.evaluate(() => {
    const name = document.querySelector('.name'), lines = [], S = dashcam.scene;
    if (getComputedStyle(name).visibility === 'hidden' || document.body.dataset.tour) return { lines }; // the tour makes everything dark but what it points at
    for (const t = document.createTreeWalker(name, NodeFilter.SHOW_TEXT); t.nextNode();)
      if (t.currentNode.data.trim()) {
        const g = document.createRange(); g.selectNodeContents(t.currentNode);
        for (const r of g.getClientRects()) if (r.width > 1) lines.push([r.left, r.top, r.right, r.bottom].map(Math.round));
      }
    for (const a of document.getAnimations()) a.finish(); for (const e of name.querySelectorAll('*')) e.style.webkitTextFillColor = 'transparent';
    name.style.webkitTextFillColor = 'transparent'; return { lines, home: !!S && S.info().stage === 'home' && !document.body.dataset.panel };
  });
  if (!lines.length) return 99;
  if (home)
    await p.evaluate(async () => {
      const S = dashcam.scene; let n = 0; S.st.draw = (...a) => { if (!n++) paint(...a); }; while (!n) await new Promise(requestAnimationFrame);
      S.st.draw = () => {};
    });
  else await p.evaluate("if(dashcam.scene){document.getElementById('view').style.visibility='hidden';document.getElementById('stage').style.background='#000'}");
  const W = Math.max(...lines.map(l => l[2])) + 1, H = Math.max(...lines.map(l => l[3])) + 1,
    shot = await page.screenshot({ clip: { x: 0, y: 0, width: W, height: H } });
  await p.evaluate(
    "document.getElementById('view').style.visibility='';document.getElementById('stage').style.background='';for(const e of document.querySelectorAll('.name,.name *'))e.style.webkitTextFillColor=''",
  );
  lens ||= await browser.newPage();
  return lens.evaluate(
    async ([u, lines]) => {
      const i = new Image(); i.src = u; await i.decode(); const c = document.createElement('canvas'); c.width = i.width; c.height = i.height;
      const x = c.getContext('2d'); x.drawImage(i, 0, 0);
      const light = (r, g, b) =>
          [.2126, .7152, .0722].reduce((s, k, j) => {
            const v = [r, g, b][j] / 255; return s + k * (v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
          }, 0),
        ink = light(18, 32, 46);
      let low = 99;
      for (const [l, t, r, b] of lines) {
        const d = x.getImageData(l, t, r - l, b - t).data;
        for (let k = 0; k < d.length; k += 4) low = Math.min(low, (light(d[k], d[k + 1], d[k + 2]) + .05) / (ink + .05));
      }
      return low;
    },
    [`data:image/png;base64,${shot.toString('base64')}`, lines],
  );
}
/* the views that differ behind the name: at home, with the robots out, and with each panel */
const LIT = /^(idle|plan|proven|stopped|the four|my runs|example|example, (team|results|what it does))$/;
async function layout() {
  const which = MORE.filter(m => /^(own|public)$/.test(m)), only = MORE.filter(m => /^\d+x\d+$/.test(m)),
    jobs = SIZES.filter(s => !only.length || only.includes(`${s[0]}x${s[1]}`)).flatMap(s =>
      (which.length ? which : ['public', 'own']).map(w => [s, w]),
    );
  for (const [[w, h, touch], kind] of mine(jobs)) {
    const it = kind === 'own', { c, page, p, errs } = await open({ place: 'public', data: 'failures', frame: it, size: [w, h], touch: !!touch });
    for (const [name, js] of it ? MINE() : PUBLIC) {
      try {
        await p.evaluate(js); await wait(p, it ? 100 : 480);
        await p.evaluate(async () => {
          const S = dashcam.scene;
          for (let i = 0; i < 4; i++) { S.seek(1.6); S.still(); await new Promise(requestAnimationFrame); await new Promise(requestAnimationFrame); }
          S.still(); for (let i = 0; i < 4; i++) await new Promise(requestAnimationFrame);
        });
        if (it) await p.evaluate(ENDED); // nothing is still fading or sliding
        const where = `${kind} ${w}x${h} ${name}`, out = await p.evaluate(cover);
        if (it && LIT.test(name)) {
          const c = await contrast(page, p); if (c < 4.5) out.push(`the name has a contrast of only ${c.toFixed(1)} to 1`);
        }
        say(where, !out.length, out.slice(0, 5).join(' | '));
      } catch (e) { say(`${kind} ${w}x${h} ${name}`, false, e.message.split('\n')[0]); }
    }
    if (errs.length) say(`${kind} ${w}x${h} errors`, false, errs[0]); await c.close(); if (!it) continue;
    const flat = await open({ frame: true, size: [w, h], touch: !!touch, no3d: true });
    for (const [name, js] of PLAIN()) {
      await flat.p.evaluate(js); await wait(flat.p, 80); await flat.p.evaluate(ENDED);
      const out = await flat.p.evaluate(cover), c = await contrast(flat.page, flat.p);
      if (c < 4.5) out.push(`the name has a contrast of only ${c.toFixed(1)} to 1`);
      say(`own ${w}x${h} without 3D, ${name}`, !out.length, out.slice(0, 5).join(' | '));
    }
    await flat.c.close();
  }
}

/* ---------- use: odd recordings, rough use and every way in, on the public page ---------- */
const state = p =>
  p.evaluate(() => ({
    line: document.getElementById('line').textContent,
    note: document.getElementById('note').textContent,
    team: !document.getElementById('team').hidden,
    results: !document.getElementById('results').hidden,
    stage: dashcam.scene?.info().stage,
    red: dashcam.scene?.info().red,
    focus: document.activeElement?.id || document.activeElement?.className || document.activeElement?.tagName,
  }));
const card = p =>
  p.evaluate(() => ({
    open: !document.getElementById('tour').hidden,
    title: document.getElementById('tourName')?.textContent,
    focus: document.activeElement?.id,
    veil: !document.getElementById('veil').hidden,
    team: !document.getElementById('team').hidden,
    stage: dashcam.scene?.info().stage,
  }));
const USE = {
  'six quick presses start it once': [
    {},
    async (p, ok) => {
      await p.evaluate("for(let i=0;i<6;i++)document.getElementById('go').click()"); await wait(p, 200); const s = await state(p);
      ok(s.focus === 'play' && s.stage === 'plan' && (await p.getAttribute('#play', 'aria-label')) === 'Pause', JSON.stringify(s));
    },
  ],
  'every Show me button': [
    {},
    async (p, ok) => {
      await p.click('#openAbout');
      const n = await p.locator('#about [data-a]').count(), out = [];
      for (let i = 0; i < n; i++) {
        if (await p.evaluate("document.getElementById('about').hidden")) { await p.keyboard.press('Escape'); await p.evaluate('dashcam.about()'); }
        const name = await p.locator('#about [data-a]').nth(i).getAttribute('aria-label'); await p.locator('#about [data-a]').nth(i).click();
        await wait(p, 250); const s = await state(p); if (!(s.team || s.stage !== 'home') || s.focus === 'BODY') out.push(name + JSON.stringify(s));
      }
      ok(n >= 8 && !out.length, `${n} buttons, ${out.join(' | ')}`);
    },
  ],
  'no version is shown': [
    {},
    async (p, ok) => {
      const t = await p.evaluate(() => {
        dashcam.about(); const t = document.body.innerText; document.getElementById('openResults').click();
        return t + document.body.innerText + document.title;
      });
      ok(!/0\.\d\.|DevSquad \d/.test(t) && /DevSquad\s+Swarm/.test(t), (t.match(/.{20}0\.\d\..{10}/) || ['name missing'])[0]);
    },
  ],
  'the tour, by keyboard': [
    { tour: true },
    async (p, ok) => {
      const seen = [];
      for (let i = 0; i < 6; i++) {
        const c = await card(p); seen.push(c.title); if (!c.open || c.focus !== 'tourNext') return ok(false, `step ${i}: ${JSON.stringify(c)}`);
        await p.keyboard.press('Enter'); await wait(p, 350);
      }
      const c = await card(p);
      ok(new Set(seen).size === 6 && !c.open && !c.veil && !c.team && c.stage === 'home' && c.focus === 'go', JSON.stringify(c));
      await p.evaluate("document.getElementById('openTour').click()"); await wait(p, 200); await p.keyboard.press('ArrowRight');
      await p.keyboard.press('ArrowLeft'); await wait(p, 200); ok((await card(p)).title === seen[1], `arrows: ${(await card(p)).title}`);
    },
  ],
  'skip at every step': [
    { tour: true },
    async (p, ok) => {
      for (let i = 0; i < 6; i++) {
        await p.evaluate(i => dashcam.tour(i), i); await wait(p, 250); if (i % 2 || i === 5) await p.keyboard.press('Escape');
        else await p.click('#skip'); await wait(p, 300); const c = await card(p);
        if (c.open || c.veil || c.team || c.stage !== 'home' || !c.focus) return ok(false, `step ${i}: ${JSON.stringify(c)}`);
      }
      await p.click('#go'); await wait(p, 400); ok((await card(p)).stage === 'plan', 'the page is stuck after skipping');
    },
  ],
  'the tour comes once': [
    { tour: true },
    async (p, ok) => {
      ok((await card(p)).open, 'not offered to a new visitor'); await p.click('#skip'); await p.reload(); await wait(p, 100); await ready(p);
      await wait(p, 800); ok(!(await card(p)).open, 'offered again');
    },
  ],
  'the tour without 3D': [
    { tour: true, no3d: true },
    async (p, ok) => {
      await wait(p, 300); let n = 0; while ((await card(p)).open && n < 9) { await p.click('#tourNext'); await wait(p, 200); n++; }
      const c = await card(p); ok(n === 3 && !c.team && c.focus === 'openResults', n + JSON.stringify(c));
    },
  ],
  'another agent while a team plays': [
    {},
    async (p, ok) => {
      await p.evaluate("dashcam.open('D5',2);document.getElementById('run').click()"); await wait(p, 300);
      await p.evaluate('dashcam.data().push(structuredClone(dashcam.data()[0]));dashcam.choose(1)'); await wait(p, 2600); const s = await state(p);
      ok(!s.team && s.stage === 'home' && !/undefined|NaN/.test(s.line + s.note), JSON.stringify(s));
    },
  ],
  'leave while it plays': [
    {},
    async (p, ok) => {
      await p.evaluate("dashcam.goTo(7);dashcam.open('D8',1);document.getElementById('run').click()"); await wait(p, 200);
      await p.keyboard.press('Escape'); await wait(p, 2600); const s = await state(p);
      ok(!s.team && s.stage === 'result' && s.focus !== 'BODY', JSON.stringify(s));
    },
  ],
  'team, other team, stage': [
    {},
    async (p, ok) => {
      await p.evaluate("dashcam.goTo(7);dashcam.open('D5',0);dashcam.open('D8',4);dashcam.goTo(2)"); await wait(p, 1500);
      const s = await state(p), far = await p.evaluate('dashcam.scene.R().filter(r=>r.p.z>44).length');
      ok(!s.team && s.stage === 'code' && far === 0, JSON.stringify({ ...s, far }));
    },
  ],
  'click a robot': [
    {},
    async (p, ok) => {
      await p.evaluate('dashcam.goTo(7)'); await wait(p, 1200);
      const [x, y] = await p.evaluate("dashcam.scene.screen(dashcam.scene.R().find(r=>r.part==='chest'))"); await p.mouse.click(x, y);
      await wait(p, 500); ok((await state(p)).team, `nothing opened at ${x | 0},${y | 0}`);
    },
  ],
  'a drag opens nothing': [
    {},
    async (p, ok) => {
      await p.evaluate('dashcam.goTo(7)'); await wait(p, 900); await p.mouse.move(500, 300); await p.mouse.down();
      await p.mouse.move(560, 320, { steps: 4 }); await p.mouse.up(); await wait(p, 300); ok(!(await state(p)).team, 'a team opened');
    },
  ],
  'only the keyboard': [
    {},
    async (p, ok) => {
      await p.focus('#openResults'); await p.keyboard.press('Enter'); await wait(p, 200); ok((await state(p)).results, 'results stay shut');
      await p.keyboard.press('Tab'); await p.keyboard.press('Tab'); await p.keyboard.press('Enter'); await wait(p, 400); let s = await state(p);
      ok(s.team && s.focus !== 'BODY', `open: ${JSON.stringify(s)}`); await p.keyboard.press('ArrowDown'); await p.keyboard.press('Escape');
      await wait(p, 300); s = await state(p); ok(!s.team && s.focus === 'openResults', `close: ${JSON.stringify(s)}`);
    },
  ],
  'what went wrong': [
    { data: 'failures' },
    async (p, ok) => {
      await p.click('#wrong'); await wait(p, 600);
      const a = await p.innerText('#teamName'), why = await p.locator('.beat[aria-current] .why').count(); await p.click('#next'); await wait(p, 400);
      const b = await p.innerText('#teamName'); ok(why === 1 && a !== b, `${a} | ${why} | ${b}`);
    },
  ],
  'every run opens': [
    {},
    async (p, ok) => {
      const bad = await p.evaluate(() => {
        const out = [];
        for (const t of dashcam.data()[0].tests)
          for (let n = 0; n < t.runs.length; n++) {
            dashcam.open(t.id, n); const x = document.getElementById('team').innerText;
            if (/undefined|NaN|null/.test(x) || !document.querySelector('.beat')) out.push(t.id + n);
          }
        return out;
      });
      ok(!bad.length, bad.join());
    },
  ],
  'graphics card lost and back': [
    { draw: true, size: [600, 420] },
    async (p, ok) => {
      const look = async () => {
        const b = await p.screenshot({ clip: { x: 300, y: 140, width: 240, height: 180 } });
        return p.evaluate(
          async u => {
            const i = new Image(); i.src = u; await i.decode(); const c = document.createElement('canvas'); c.width = 30; c.height = 24;
            const x = c.getContext('2d'); x.drawImage(i, 0, 0, 30, 24); return [...x.getImageData(0, 0, 30, 24).data];
          },
          `data:image/png;base64,${b.toString('base64')}`,
        );
      };
      await film(p, .4); const before = await look();
      await p.evaluate("(()=>{const g=document.getElementById('view').getContext('webgl2');self.X=g.getExtension('WEBGL_lose_context');X.loseContext()})()");
      await wait(p, 600); await p.evaluate('X.restoreContext()'); await wait(p, 2500);
      ok(await p.evaluate("!document.getElementById('view').getContext('webgl2').isContextLost()&&document.body.dataset.mode==='ready'"), 'did not come back');
      const after = await look(), diff = before.reduce((s, v, i) => s + Math.abs(v - after[i]), 0) / before.length;
      ok(diff < 6, `the picture came back different: ${diff.toFixed(1)}`);
    },
  ],
  'window shrinks to nothing': [
    {},
    async (p, ok) => {
      await p.evaluate("document.getElementById('stage').style.cssText='height:0;min-height:0'"); await wait(p, 400);
      await p.evaluate("document.getElementById('stage').style.cssText=''"); await wait(p, 700);
      ok(await p.evaluate('dashcam.scene.screen(dashcam.scene.R()[0]).every(Number.isFinite)'), 'lost its place');
    },
  ],
  'no 3D': [
    { no3d: true },
    async (p, ok) => {
      await p.click('#openResults'); await p.click('.runs button >> nth=3'); await wait(p, 200); const t = await state(p);
      ok(t.team && /can't show/.test(t.line), JSON.stringify(t));
    },
  ],
};
for (const name of Object.keys(ODD))
  USE[`recordings: ${name}`] = [
    { data: name, size: [420, 320] },
    async (p, ok) => {
      const said = [];
      for (let i = 0; i < 8; i++) {
        await p.evaluate(i => dashcam.goTo(i), i); await wait(p, 160); const t = await state(p);
        if (/undefined|NaN/.test(t.line + t.note)) said.push(t.line + t.note);
      }
      const lost = await p.evaluate(() => dashcam.scene.R().filter(r => !Number.isFinite(r.p.x + r.p.y + r.p.z)).length);
      await p.evaluate(() => { const t = dashcam.data()[0].tests.find(t => t.runs.length); if (t) dashcam.open(t.id, 0); }); await wait(p, 200);
      await p.evaluate("document.getElementById('openResults').click()"); await wait(p, 100); const hacked = await p.evaluate('!!self.hacked');
      ok(!said.length && !lost && !hacked, [...said, lost && `${lost} robots nowhere`, hacked && 'RAN CODE'].filter(Boolean).join(' | '));
    },
  ];
async function use() {
  for (const name of mine(Object.keys(USE).filter(n => n.includes(MORE.join(' '))))) {
    const [how, check] = USE[name];
    let o, n = 0;
    try {
      o = await open({ place: 'public', size: [900, 600], calm: true, ...how });
      await check(o.p, (ok, more) => say(name + (n++ ? ` (${n})` : ''), ok, more));
      if (o.errs.length) say(`${name} (errors)`, false, o.errs[0]);
    } catch (e) { say(name, false, e.message.split('\n')[0]); }
    await o?.c.close();
  }
}

/* ---------- public: the page without DevSquad behind it is the page in FOLDER, word for word, place for place and picture for picture ---------- */
/* Chance and time are the same for both: a fixed row of random numbers, and pictures that come when the check says so, 40 ms apart */
const SAME = `{let s=7;Math.random=()=>{s=(s*16807)%2147483647;return s/2147483647;};const q=[];let ms=1000;self.requestAnimationFrame=f=>{q.push(f);return q.length;};performance.now=()=>ms;self.pictures=n=>{for(let i=0;i<n;i++){ms+=40;for(const f of q.splice(0))f(ms);}for(const a of document.getAnimations())a.finish();};const go=Element.prototype.scrollTo;Element.prototype.scrollTo=function(o){go.call(this,{...o,behavior:'auto'});};}`;
const facts = () => {
  const S = dashcam.scene, near = v => Math.round(v * 1000) / 1000;
  return {
    title: document.title,
    words: document.body.innerText,
    page: document.body.outerHTML.replace(/ data-own(="")?/, ''),
    places: [...document.querySelectorAll('body *')]
      .map(e => {
        const r = e.getBoundingClientRect(), s = getComputedStyle(e);
        return [e.tagName, near(r.left), near(r.top), near(r.width), near(r.height), s.color, s.backgroundColor, s.font, s.opacity, s.visibility].join(' ');
      })
      .join('\n'),
    robots: S
      ? S.R()
          .map(r => [r.p.x, r.p.y, r.p.z, r.q.x, r.q.w, r.work, r.red, r.doubt || 0].map(near).join(' '))
          .join('\n')
      : '',
    camera: S
      ? S.R()
          .slice(0, 9)
          .map(r => S.spot(r, 'head').map(near).join())
          .join(' ')
      : '',
  };
};
/* Where the page in FOLDER covers something and ours doesn't: a wide panel cut the name, and the tour's card covered the four robots. The words are the same there
   too, but not the places and the camera. Everywhere else, and one step beyond these sizes, nothing may differ */
const CHANGED = { '1100x760': ['all results', 'what it does'], '1190x775': ['all results', 'what it does'], '568x320': ['tour 4'] };
async function samePublic() {
  site.other = path.resolve(MORE[0] || '');
  if (!MORE[0] || !fs.existsSync(path.join(site.other, 'index.html'))) {
    console.log('public needs the FOLDER of the page to compare with'); process.exitCode = 2; return;
  }
  const press = id => `document.getElementById('${id}').click()`,
    SCENES = [
      ['start', ''],
      ...[0, 1, 2, 3, 4, 5].map(i => [`tour ${i}`, `dashcam.tour(${i})`]),
      ['after the tour', 'dashcam.endTour()'],
      ...[0, 1, 2, 3, 4, 5, 6, 7].map(i => [`stage ${i}`, `dashcam.goTo(${i})`]),
      ['a team', "dashcam.open('D8',0)"],
      ['another', "dashcam.open('D10',3)"],
      ['its next step', "document.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}))"],
      ['closed', "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))"],
      ['all results', press('openResults')],
      ['what it does', press('openAbout')],
      ['play', `document.querySelector('#about .close').click();${press('play')}`],
      ['pause', press('play')],
    ];
  const JOBS = mine([
    { size: [1280, 800] },
    { size: [950, 775], draw: true },
    { size: [640, 620], data: 'failures' },
    { size: [390, 844], tour: true },
    { size: [900, 600], no3d: true },
    { size: [844, 390], calm: true },
    ...[...Object.keys(CHANGED), '1099x760', '1228x760', '568x331', '680x320'].map(size => ({ size: size.split('x').map(Number) })),
  ]);
  for (const job of JOBS) {
    const two = []; for (const place of ['other', 'public']) two.push(await open({ ...job, place, init: SAME }));
    if (job.draw) for (const { p } of two) await p.evaluate('{const S=dashcam.scene.st,d=S.draw;S.draw=(...a)=>{if(self.drawing)d(...a);};}');
    for (const [name, js] of SCENES) {
      const got = [];
      for (const { p } of two) {
        if (js) await p.evaluate(js).catch(e => got.push(e.message));
        /* once on the way and once there */ await p.evaluate('pictures(45)');
        const way = (await p.evaluate(facts)).robots; await p.evaluate(() => { dashcam.scene?.seek(3); pictures(60); });
        /* the camera comes from another place after a corrected scene, so here it's let to arrive */ if (CHANGED[job.size.join('x')]) await p.evaluate('dashcam.scene.still();pictures(2)');
        got.push({ way, ...(await p.evaluate(facts)) });
      }
      const [a, b] = got, wanted = CHANGED[job.size.join('x')]?.includes(name), all = Object.keys(a).filter(k => a[k] !== b[k]);
      if (wanted) say(`${job.size.join('x')} ${name}, corrected`, all.includes('places'), 'it looks as it did in FOLDER');
      const off = all.filter(k => !wanted || !/^(page|places|camera)$/.test(k));
      say(
        `${job.size.join('x')} ${name}`,
        !off.length,
        off
          .map(k => {
            const x = String(a[k]).split('\n'), y = String(b[k]).split('\n'), i = x.findIndex((l, i) => l !== y[i]);
            return `${k}: "${String(x[i]).slice(0, 160)}" is now "${String(y[i]).slice(0, 160)}"`;
          })
          .join(' | '),
      );
      if (job.draw && /start|stage [147]|a team/.test(name)) {
        const [x, y] = await Promise.all(
          two.map(({ p }) =>
            p.evaluate(() => {
              const c = document.getElementById('view'), k = document.createElement('canvas'); k.width = 475; k.height = 388; self.drawing = true;
              pictures(1); self.drawing = false; const g = k.getContext('2d', { willReadFrequently: true }); g.drawImage(c, 0, 0, 475, 388);
              return [...g.getImageData(0, 0, 475, 388).data];
            }),
          ),
        );
        let n = 0, bright = 0;
        for (let i = 0; i < x.length; i++) { n += Math.abs(x[i] - y[i]) > 2; bright = Math.max(bright, x[i % 4 === 3 ? 0 : i]); }
        say(`${job.size.join('x')} ${name}, the picture`, !n && bright > 60, `${n} of ${x.length} values differ, brightest ${bright}`);
      }
    }
    const [before, after] = await Promise.all(
      two.map(({ p }) => p.evaluate("performance.getEntriesByType('resource').map(e=>e.name.split('/').slice(4).join('/')).sort().join(' ')")),
    );
    say(`${job.size.join('x')} asks for the same files, and for nothing else`, before === after && !/api|own|words/.test(after) && !two[1].errs.length, [
      after,
      ...two[1].errs,
    ]);
    for (const { c } of two) await c.close();
  }
}

/* ---------- inside: the Studio as DevSquad serves it, with made-up runs in a real project (inside.py). The office takes its 3D code from FOLDER or the internet ---------- */
const squad = {
  folder: '',
  port: 0,
  child: null,
  answers: [],
  async start() {
    this.folder ||= fs.mkdtempSync(path.join(os.tmpdir(), 'swarm-inside-'));
    this.child = spawn(process.platform === 'win32' ? 'python' : 'python3', [path.join(__dirname, 'inside.py'), this.folder, String(this.port)], {
      stdio: ['pipe', 'pipe', 'inherit'],
    });
    readline.createInterface({ input: this.child.stdout }).on('line', l => this.answers.shift()?.[0](l));
    this.child.once('exit', () => this.answers.splice(0).forEach(([, no]) => no(Error("DevSquad's server ended"))));
    this.port = Number(await this.answer());
  },
  answer() {
    return new Promise((yes, no) => {
      this.answers.push([yes, no]);
    });
  },
  tell(...what) {
    const a = this.answer();
    this.child.stdin.write(`${JSON.stringify(what)}\n`);
    return a;
  },
  /* gone at once, as if somebody had pulled the plug */
  stop() {
    return new Promise(done => {
      this.child.once('exit', done);
      this.child.kill('SIGKILL');
    });
  },
};
/* The Studio's public demo: its files, and its headers as Cloudflare reads them. "! Name" takes a header away again, and one that's set twice is joined */
async function demo() {
  const web = path.join(WEB, '..'), rules = fs.readFileSync(path.join(__dirname, '../../cloudflare/_headers'), 'utf8').split('\n').filter(l => l && l[0] !== '#');
  const site = http.createServer((q, r) => {
    const at = q.url.split('?')[0], file = path.join(web, at === '/' ? 'studio.html' : at.endsWith('/') ? `${at}index.html` : at), sent = {};
    let fits = false;
    for (const line of rules) {
      const [, name, value] = line.match(/^  ([^:]+): (.*)$/) || [];
      if (line[0] === '/') fits = line.endsWith('*') ? at.startsWith(line.slice(0, -1)) : at === line;
      else if (fits && line.startsWith('  ! ')) delete sent[line.slice(4)];
      else if (fits) sent[name] = name in sent ? `${sent[name]}, ${value}` : value;
    }
    fs.readFile(file, (e, body) => { r.writeHead(e ? 404 : 200, { ...sent, 'content-type': TYPES[path.extname(file)] || 'application/octet-stream' }); r.end(e ? '' : body); });
  });
  await new Promise(done => site.listen(0, '127.0.0.1', done));
  site.unref();
  return `http://127.0.0.1:${site.address().port}/`;
}
const WHAT = { plan: 'PLANNING', test: 'TEST_DESIGN', code: 'CODING', check: 'VERIFYING', fix: 'HEALING', review: 'FRESH_REVIEW', pack: 'GIT_PREP' };
/* a run whose steps came three seconds apart, the last one `ago` seconds back */
const record = (id, stages, ago, goal = TASK) => {
  const names = stages.split(' ');
  return squad.tell(
    'steps',
    id,
    goal,
    names.map((s, i) => [ago + (names.length - 1 - i) * 3, SAID[s][0], WHAT[s], SAID[s][1]]),
  );
};
const proven = (id, goal = TASK) =>
  squad.tell('end', id, goal, 'tested_green', 'Proven: the new test failed before the change, and all 144 tests pass after it.');

/* Looks at the graphics memory from outside: are the office and the Swarm ever awake at the same time, and does the office draw? Where its picture
   doesn't matter, the drawing is only counted and not done: it takes seconds here */
const WATCH = real => `if(self===top){Object.assign(self,{office:null,both:[],drawn:0});const get=HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext=function(kind,...a){const g=get.call(this,kind,...a);if(!g||!/webgl/.test(kind)||self.office)return g;self.office=g;
    for(const n of['drawElements','drawArrays','drawElementsInstanced','drawArraysInstanced']){const d=g[n];g[n]=function(...b){self.drawn++;if(${real})d.apply(this,b);};}return g;};
  /* how often the memory was asked for before it came back: more than once means that the first time was too early */
  Object.assign(self,{asks:0,again:0,streams:[]});const ext=WebGL2RenderingContext.prototype.getExtension;
  WebGL2RenderingContext.prototype.getExtension=function(n){const x=ext.call(this,n);if(n==='WEBGL_lose_context'&&x&&!x.counted){x.counted=1;const r=x.restoreContext.bind(x);x.restoreContext=()=>{self.asks++;r();};}return x;};
  document.addEventListener('webglcontextrestored',()=>{if(self.asks>1)self.again++;self.asks=0;},true);
  self.EventSource=class extends EventSource{constructor(...a){super(...a);self.streams.push(this);}};
  const look=()=>{if(document.querySelector('iframe')&&self.office&&!self.office.isContextLost())self.both.push(Math.round(performance.now()));};
  setInterval(look,4);document.addEventListener('DOMContentLoaded',()=>new MutationObserver(look).observe(document.body,{childList:true,subtree:true}));}`;
async function studio({
  size = [1000, 640],
  touch = false,
  moving = false,
  toured = true,
  no3d = false,
  slow = 0,
  only2d = false,
  real = false,
  at = async () => `http://127.0.0.1:${squad.port}/`,
  on = async () => {},
} = {}) {
  const c = await browser.newContext({ viewport: { width: size[0], height: size[1] }, hasTouch: touch, isMobile: touch }),
    page = await c.newPage(),
    errs = [],
    loading = new Set();
  page.setDefaultTimeout(30000);
  page.on('pageerror', e => {
    if (!(no3d && /WebGL/.test(e.message))) errs.push(e.message);
  });
  page.on(
    'console',
    m => m.type() === 'error' && !/Failed to load resource|ERR_|WebSocket/.test(m.text()) && !(no3d && /WebGL/.test(m.text())) && errs.push(m.text()),
  );
  page.on('console', m => m.type() === 'warning' && /built-in look stays/.test(m.text()) && errs.push(m.text().split('\n')[0]));
  page.on('request', q => /\/models\//.test(q.url()) && loading.add(q));
  for (const end of ['requestfinished', 'requestfailed']) page.on(end, q => loading.delete(q));
  /* the office gives up on a model after 20 seconds. That's too soon for a computer that draws four offices at once without a graphics card */
  await page.addInitScript(`{const st=self.setTimeout;self.setTimeout=(f,ms,...a)=>st(f,ms===20000?120000:ms,...a);}${WATCH(real)};try{${toured ? "localStorage.setItem('devsquad_toured','1');" : ''}${moving ? '' : "localStorage.setItem('devcity_animations','false');"}}catch{};
    ${no3d ? 'HTMLCanvasElement.prototype.getContext=(g=>function(k,...a){return /webgl/.test(k)?null:g.call(this,k,...a);})(HTMLCanvasElement.prototype.getContext);' : ''}`);
  await stayHome(page, { three: THREE, none: only2d, slow });
  await on(page);
  await page.goto(await at(), { waitUntil: 'commit' });
  await page.waitForFunction(() => typeof openSwarm === 'function');
  return { c, page, errs, loading };
}
const started = p => p.waitForFunction(() => self.__office3dSleep, null, { timeout: 40000 });
const drawing = (p, n = 2) =>
  p.evaluate(async n => {
    const past = drawn;
    while (drawn === past || --n > 0) await new Promise(requestAnimationFrame);
  }, n);
/* the office with everything in it: models, floors, city and people */
async function furnished({ page, loading }) {
  await page.waitForFunction(() => self.__office3dPeople?.().every(a => a.rig), null, { timeout: 40000 });
  for (let quiet = 0; quiet < 5; ) {
    await wait(page, 150);
    quiet = loading.size ? 0 : quiet + 1;
  }
  await drawing(page, 3);
}
const swarmFrame = page => page.frames().find(f => /\/swarm\/$/.test(f.url()));
/* the page in the frame. Its pictures aren't needed here, only its words */
async function shown(page) {
  await page.waitForSelector('#swarmPlace iframe.on', { state: 'attached' });
  const f = swarmFrame(page);
  await ready(f);
  await f.evaluate('if(dashcam.scene){const S=dashcam.scene;S.level(3);S.st.draw=()=>{};}');
  return f;
}
const around = page =>
  page.evaluate(() =>
    ['#sidebar', '.viewport-topbar', '.viewport-bottombar', '#chat-panel']
      .map(s => {
        const r = document.querySelector(s).getBoundingClientRect();
        return [r.x, r.y, r.width, r.height].join();
      })
      .join(' '),
  );
/* the office without its name tags: those are text, and the browser smooths text a little differently every time it comes back */
const picture = page => page.locator('.office-canvas-frame').screenshot({ style: '#office3dLabels{visibility:hidden}' });
/* how much two pictures differ: the share of points that are clearly different, and by how much on average (0 to 255) */
async function differ(a, b) {
  lens ??= await browser.newPage();
  return lens.evaluate(
    async two => {
      const [x, y] = await Promise.all(
        two.map(async s => {
          const i = await createImageBitmap(await (await fetch(`data:image/png;base64,${s}`)).blob()),
            c = new OffscreenCanvas(i.width, i.height),
            g = c.getContext('2d');
          g.drawImage(i, 0, 0);
          return g.getImageData(0, 0, i.width, i.height);
        }),
      );
      if (x.width !== y.width || x.height !== y.height) return { far: 1, mean: 255 };
      let far = 0,
        sum = 0;
      const n = x.width * x.height;
      for (let i = 0; i < n * 4; i += 4) {
        const d = Math.max(...[0, 1, 2].map(k => Math.abs(x.data[i + k] - y.data[i + k])));
        far += d > 24;
        sum += d;
      }
      return { far: far / n, mean: sum / n };
    },
    [a, b].map(x => x.toString('base64')),
  );
}
const nav = page => page.evaluate("[...document.querySelectorAll('.nav-item.active')].map(e=>e.textContent.trim()).join()"),
  item = name => `.nav-item:has-text("${name}")`;
const bothAwake = async (page, ok) => {
  const b = await page.evaluate('both');
  ok(!b.length, `the office and the Swarm were awake together ${b.length} times, first at ${b[0]} ms`);
  const n = await page.evaluate('again');
  ok(!n, `the office needed a second try to wake, ${n} times: it asked for its memory too early`);
};

/* waits until this is so. Everything here is slower than on a computer with a graphics card */
const soon = async (p, js, ms = 6000) => {
  for (const end = Date.now() + ms; ; await wait(p, 50)) {
    if (await p.evaluate(js)) return true;
    if (Date.now() > end) return false;
  }
};
/* what a person can read in its place while there is no page in it */
const words = page => page.evaluate("[swarmLine.textContent,swarmRetry.getClientRects().length?`[${swarmRetry.textContent}]`:''].filter(Boolean).join(' ')");
/* what a person can read in the chat */
const chat = page =>
  page.evaluate("[...document.querySelectorAll('#chat-panel .chat-thread')].filter(e=>e.getClientRects().length).map(e=>e.innerText).join(' || ')");
const PROVEN = 'Proven. Your change is ready for you',
  READY = 'Give DevSquad a task, and watch it happen';

const SMALL = [800, 500];
const same = (d, more) => [d.far < 0.002 && d.mean < 0.5, `the office isn't the same ${more}: ${JSON.stringify(d)}`];
const THREE_TIMES = time => [
  { real: true, size: SMALL, on: page => page.addInitScript(`try{localStorage.setItem('devsquad-office-time','${time}')}catch{}`) },
  async (s, ok) => {
    const { page } = s;
    await furnished(s);
    const places = await around(page),
      chat = await page.evaluate('chatThread.innerText'),
      before = await picture(page);
    await page.fill('#taskInput', 'Add a disc');
    const now = '[office.isContextLost(),drawn,chatThread.innerText,taskInput.value].join("|")';
    for (let i = 0; i < 3; i++) {
      await page.click('#navSwarm');
      await shown(page);
      const at = await page.evaluate(now);
      await wait(page, 500);
      ok(
        /^true/.test(at) && at === (await page.evaluate(now)) && (await around(page)) === places && (await nav(page)) === 'Swarm',
        `${at} ${await around(page)} ${await nav(page)}`,
      );
      await page.click('#navOffice');
      await drawing(page, 2);
      ok(!(await page.locator('iframe').count()) && (await around(page)) === places && (await nav(page)) === 'Office HQ', await nav(page));
    }
    await drawing(page, 2);
    ok(...same(await differ(before, await picture(page)), 'after three rounds'));
    ok((await page.evaluate('taskInput.value')) === 'Add a disc' && (await page.evaluate('chatThread.innerText')) === chat, 'the chat changed');
    await bothAwake(page, ok);
  },
];
const INSIDE = {
  /* in this order, eight parts take about the same time */
  'DevSquad stops and comes back, and nobody reloads': [
    {
      on: async page => {
        page.looked = 0;
        await page.route('**/api/status', async r => {
          page.looked++;
          await new Promise(f => setTimeout(f, 300));
          await r.continue().catch(() => {});
        });
      },
    },
    async (s, ok) => {
      const { page } = s;
      await furnished(s);
      const open = () => page.evaluate('streams.filter(s=>s.readyState<2).length');
      ok((await soon(page, 'hasLiveDaemon')) && (await open()) === 1, 'not connected at the start');
      await page.evaluate('self.stayed=true');
      await wait(page, 5500);
      ok(page.looked === 1, `it asks although it's connected, ${page.looked} times`);
      await squad.stop();
      ok(await soon(page, '!hasLiveDaemon'), "it didn't notice");
      /* nobody can see the window: nothing is asked */
      const hide = on =>
        page.evaluate(on => {
          if (on) Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
          else delete document.hidden;
          document.dispatchEvent(new Event('visibilitychange'));
        }, on);
      await hide(true);
      await wait(page, 500);
      let n = page.looked;
      await wait(page, 6000);
      ok(page.looked === n, `it asked ${page.looked - n} times unseen`);
      await hide(false);
      await wait(page, 700);
      ok(page.looked === n + 1, `on return it asked ${page.looked - n} times`);
      n = page.looked;
      await squad.start();
      ok(await soon(page, 'hasLiveDaemon', 9000), 'it never came back');
      ok(page.looked - n <= 2 && (await page.evaluate("stayed&&daemonBadge.textContent==='Connected'")), `${page.looked - n} questions`);
      /* the old way: two questions before the first answer */
      await page.evaluate('checkDaemonConnection();checkDaemonConnection()');
      await wait(page, 1500);
      ok((await open()) === 1, `${await open()} streams are open`);
      await page.fill('#taskInput', 'What is everyone working on?');
      await page.press('#taskInput', 'Enter');
      await page.waitForSelector('.status-answer');
      await wait(page, 800);
      const t = await chat(page);
      ok((await page.locator('.status-answer').count()) === 1 && !/Nothing ran/.test(t), t.slice(-300));
      await page.fill('#taskInput', 'Write a function that adds two numbers');
      await page.press('#taskInput', 'Enter');
      ok(await soon(page, "/Done|Not proven|didn't work|Nothing ran/.test(chatThread.innerText)", 60000), 'no answer to a task');
      await wait(page, 1000);
      const end = (await chat(page)).split('adds two numbers')[1];
      /* no model runs, so the test is only a template and proves nothing: the chat says so, and why */
      ok(/^\s*Not proven\. \d files staged for review\. \S/.test(end) && end.split('Not proven').length === 2 && !/Done|Nothing ran|working on it/.test(end), end);
      await drawing(page, 2);
    },
  ],
  'another project at the same address': [
    {},
    async (s, ok) => {
      const { page } = s;
      const mine = squad.folder, goal = 'Send a receipt by email', other = fs.mkdtempSync(path.join(os.tmpdir(), 'swarm-inside-'));
      ok((await soon(page, 'hasLiveDaemon')) && (await soon(page, `reviewTaskList.textContent.includes('${goal}')`)), 'not connected at the start');
      await page.evaluate('self.stayed=true');
      try {
        await squad.stop();
        await soon(page, '!hasLiveDaemon');
        squad.folder = path.join(other, path.basename(mine));   // the same name, to make it hard
        await squad.start();
        ok(await soon(page, "!self.stayed&&typeof hasLiveDaemon!=='undefined'&&hasLiveDaemon", 15000), 'the window still shows the other project');
        await wait(page, 500);
        ok(!(await page.evaluate('reviewTaskList.textContent')).includes(goal), 'a change of the other project is on the desk');
      } finally {
        await squad.stop();
        squad.folder = mine;
        await squad.start();
        fs.rmSync(other, { recursive: true, force: true });
      }
      s.errs.splice(0, s.errs.length, ...s.errs.filter(e => !/built-in look stays/.test(e)));   // the office was still loading its pieces when DevSquad went
    },
  ],
  'quick clicks': [
    { moving: true },
    async (s, ok) => {
      const { page } = s;
      await drawing(page, 2);
      const click = async (name, ms) => {
        await page.evaluate(id => document.getElementById(id).click(), name);
        await wait(page, ms);
      };
      /* in one go, before the browser has even said that the memory is gone */
      await page.evaluate('navSwarm.click();navOffice.click()');
      await drawing(page, 2);
      for (const gap of [0, 0, 5, 30, 90, 250, 700]) {
        await click('navSwarm', gap);
        await click('navOffice', gap);
      }
      await drawing(page, 3);
      ok(!(await page.locator('iframe').count()) && (await nav(page)) === 'Office HQ', 'after the last click on Office HQ');
      for (const gap of [0, 0, 5, 30, 90, 250, 700]) {
        await click('navOffice', gap);
        await click('navSwarm', gap);
      }
      await shown(page);
      await wait(page, 500);
      const past = await page.evaluate('drawn');
      await wait(page, 600);
      ok((await page.locator('iframe').count()) === 1 && (await page.evaluate('office.isContextLost()&&drawn')) === past, 'after the last click on Swarm');
      await page.evaluate('for(let i=0;i<9;i++){navOffice.click();navSwarm.click();}navOffice.click()');
      await drawing(page, 3);
      ok(await page.evaluate('!office.isContextLost()&&swarmPlace.hidden'), 'many clicks at once');
      await bothAwake(page, ok);
    },
  ],
  'a stopped DevSquad': [
    {},
    async (s, ok) => {
      const { page } = s;
      await furnished(s);
      await page.click('#navSwarm');
      let f = await shown(page);
      await until(f, READY);
      await squad.stop();
      let l = await until(f, AWAY, 15000);
      ok(l === AWAY, l);
      await page.click('#navOffice');
      await drawing(page, 2);
      await page.click('#navSwarm');
      await page.waitForSelector('#swarmRetry', { state: 'visible' });
      const t = await words(page);
      ok(t === "DevSquad isn't answering. Start it again in your project with devsquad up, and this goes on by itself. [Try again]", t);
      await page.click('#swarmRetry');
      await wait(page, 600);
      ok((await words(page)) === t && !(await page.locator('iframe').count()), 'a second try without DevSquad');
      /* back again, and nobody presses anything */
      await squad.start();
      f = await shown(page);
      l = await until(f, READY, 15000);
      ok(l === READY && (await words(page)) === '', l);
      ok(await page.evaluate('hasLiveDaemon'), "the rest of the window doesn't know that DevSquad is back");
      await page.click('#navOffice');
      await drawing(page, 2);
      await bothAwake(page, ok);
    },
  ],
  'from a live run to the Review Desk, and a decision there': [
    {},
    async (s, ok) => {
      const { page } = s,
        id = 'run-live';
      await page.click('#navSwarm');
      const f = await shown(page);
      let l = await until(f, READY);
      ok(l === READY, l);
      await page.fill('#taskInput', '');
      await page.click('#taskInput');
      await page.keyboard.type('Then add ');
      await record(id, 'plan', 0);
      l = await until(f, LINE.plan);
      await page.keyboard.type('a test');
      ok(l === LINE.plan && (await page.evaluate('taskInput.value')) === 'Then add a test', `${l}, chat: ${await page.evaluate('taskInput.value')}`);
      await record(id, 'test code check pack', 0);
      await proven(id);
      await press(f, 'Full screen');
      l = await until(f, PROVEN, 25000);
      ok(l === PROVEN, l);
      /* another change is on the desk already: the window chose it when it connected */
      const desk = page.locator('#reviewTaskDetail'), before = await desk.innerText({ timeout: 100 }).catch(() => '') || (await desk.textContent());
      ok(/Send a receipt by email/.test(before), `no other change was on the desk: ${before.slice(0, 80)}`);
      await press(f, 'Open the Review Desk');
      await page.waitForSelector('#reviewModal', { state: 'visible' });
      await wait(page, 300);
      const chosen = "document.querySelector('#reviewTaskList [aria-current=true]')?.dataset.task";
      ok((await desk.innerText()).includes(TASK) && (await page.evaluate(chosen)) === id, `the desk shows ${(await desk.innerText()).slice(0, 80)}, marked is ${await page.evaluate(chosen)}`);
      await page.fill('#lessonReason', 'Name the discount');
      ok(
        await page.evaluate(
          "!swarmPlace.classList.contains('full')&&reviewModal.contains(document.activeElement)&&!!document.querySelector('#swarmPlace iframe')",
        ),
        'the desk is open, but the rest is wrong',
      );
      await page.keyboard.press('Escape');
      ok(
        (await soon(f, "document.hasFocus()&&document.activeElement.id==='desk'")) && !(await page.locator('#reviewModal').isVisible()),
        'Escape, and the keyboard goes back',
      );
      await press(f, 'Open the Review Desk');
      await soon(page, `reviewTaskDetail.innerText.includes(${JSON.stringify(TASK)})`);
      ok((await page.inputValue('#lessonReason')) === 'Name the discount', "the lesson that was begun is gone");
      await page.focus('#reviewTaskList [data-task="run-1"]');
      await page.evaluate('loadReviewTasks()');   // as when a run ends just now
      ok((await page.evaluate('document.activeElement.dataset.task')) === 'run-1', 'the list was loaded, and the keyboard lost its place in it');
      await page.focus('#reviewTaskList [data-task="run-1"]');
      await page.keyboard.press('Enter');
      ok((await soon(page, "reviewTaskDetail.innerText.includes('Send a receipt by email')")) && (await page.evaluate(chosen)) === 'run-1', 'another one, with the keyboard');
      await page.keyboard.press('Escape');
      await press(f, 'Open the Review Desk');
      ok((await soon(page, `reviewTaskDetail.innerText.includes(${JSON.stringify(TASK)})`)) && (await page.evaluate(chosen)) === id, 'the button leads back to the run on show');
      const asked = [];
      page.on('dialog', d => { asked.push(d.message()); d.accept(); });
      await page.locator('#reviewTaskDetail').getByRole('button', { name: /Apply/ }).first().click();
      l = await until(f, 'Proven, and applied', 5000);
      ok(l === 'Proven, and applied', `after Apply: ${l}`);
      ok(asked[0]?.startsWith(`Apply "${TASK}" (${id}) to your project?`), asked[0]);
      ok(/off=0/.test(fs.readFileSync(path.join(squad.folder, 'shop.py'), 'utf8')), 'nothing was applied');
      ok(!(await f.getByRole('button', { name: 'Open the Review Desk' }).isVisible()), 'the button is still there');
    },
  ],
  'what lies over it, and what takes its place': [
    { toured: false },
    async ({ page }, ok) => {
      await started(page);
      await page.click('#navSwarm');
      await shown(page);
      await wait(page, 4200);
      const open = () => page.evaluate("swarmOpen&&!!document.querySelector('#swarmPlace iframe')");
      ok((await open()) && !(await page.locator('#tourCard').isVisible()), 'the first tour pushed the Swarm away');
      for (const [name, close] of [
        ['Session Replay', '#replayModal'],
        ['Whiteboard', '#blastRadiusModal'],
        ['Bug fixer', '#bugSwarmModal'],
        ['Memory Lake', '#memoryModal'],
        ['Settings', '#settingsModal'],
      ]) {
        await page.click(item(name));
        await wait(page, 100);
        const top = await page.evaluate("document.elementFromPoint(innerWidth/2,innerHeight/2).closest('.modal-overlay')?.id");
        await page.keyboard.press('Escape');
        ok((await open()) && `#${top}` === close && !(await page.locator(close).isVisible()), `${name}: on top is ${top}`);
      }
      await page.click(item('Coffee Break'));
      await page.click(item('AI Agents'));
      ok((await open()) && (await nav(page)) === 'AI Agents' && /Roster/.test(await chat(page)), 'a list in the chat');
      await page.click('#navSwarm');
      let t = await chat(page);
      ok((await open()) && (await nav(page)) === 'Swarm' && !/Roster/.test(t) && /What should I work on[^]*Coffee break/.test(t), `back from a list: ${t}`);
      await page.click(item('All-Hands'));
      await drawing(page, 2);
      ok(!(await open()) && (await nav(page)) === 'Office HQ', 'the All-Hands is in the office');
      await page.click('#navSwarm');
      await shown(page);
      await page.evaluate('startTour()');
      await drawing(page, 2);
      ok(!(await open()) && (await page.locator('#tourCard').isVisible()), 'the tour goes through the office');
      await page.click('#navSwarm');
      await shown(page);
      ok((await open()) && !(await page.locator('#tourCard').isVisible()), "the tour's card stands over the Swarm");
      await page.click('#navOffice');
      await drawing(page, 2);
      await bothAwake(page, ok);
    },
  ],
  'three times to and fro': THREE_TIMES('night'),
  'three times to and fro, by day': THREE_TIMES('day'),
  'opened while the furniture and the city are still on their way': [
    {
      real: true,
      size: SMALL,
      on: async page => {
        page.held = [];
        await page.route(/\/models\/(city|office)\//, r => (page.held ? page.held.push(r) : r.continue()));
      },
    },
    async (s, ok) => {
      const { page } = s;
      await started(page);
      await page.click('#navSwarm');
      await shown(page);
      const held = page.held;
      page.held = null;
      ok(held.length > 10, `only ${held.length} files were on their way`);
      for (const r of held) await r.continue();
      while (s.loading.size) await wait(page, 200);
      /* the light changes twice while the office is asleep */
      for (const light of ['light', 'dark']) {
        await page.evaluate(light => document.documentElement.setAttribute('data-theme', light), light);
        await wait(page, 300);
      }
      await page.click('#navOffice');
      await furnished(s);
      const late = await picture(page);
      await bothAwake(page, ok);
      await page.goto('about:blank');
      const other = await studio({ real: true, size: SMALL });
      await furnished(other);
      ok(...same(await differ(await picture(other.page), late), 'as without the Swarm'));
      await other.c.close();
    },
  ],
  'DevSquad is stopped while the office is loading, and comes back': [
    {
      real: true,
      size: SMALL,
      on: async page => {
        page.held = [];
        await page.route(/\/models\//, r => (page.held ? page.held.push(r) : r.continue()));
      },
    },
    async (s, ok) => {
      const { page } = s;
      await started(page);
      ok(await soon(page, 'hasLiveDaemon', 20000), 'never connected');
      /* the furniture arrives in time. Everything else is asked of a DevSquad that isn't there */
      const early = page.held.filter(r => /furniture|oak/.test(r.request().url())), late = page.held.filter(r => !early.includes(r));
      page.held = null;
      ok(late.length > 10, `only ${late.length} files were on their way`);
      for (const r of early) await r.continue();
      while (s.loading.size > late.length) await wait(page, 100);
      await squad.stop();
      for (const r of late) await r.continue().catch(() => {});
      while (s.loading.size) await wait(page, 100);
      ok(await soon(page, '!hasLiveDaemon', 10000), "the window didn't notice");
      const asked = [], look = q => /\/models\//.test(q.url()) && asked.push(q.url().replace(/.*\/models\//, ''));
      page.on('request', look);
      await squad.start();
      ok(await soon(page, 'hasLiveDaemon', 20000), 'never connected again');
      await furnished(s).catch(e => ok(false, `the pieces never came: ${e.message.split('\n')[0]}`));
      ok(!asked.some(u => /furniture/.test(u)), 'the furniture was there already, and came twice');
      const after = await picture(page);
      /* once more: now there's nothing left to ask for */
      asked.length = 0;
      await squad.stop();
      await squad.start();
      ok(await soon(page, 'hasLiveDaemon', 20000), 'never connected the third time');
      await wait(page, 1000);
      ok(!asked.length, `asked again for ${asked.slice(0, 3)}`);
      s.errs.splice(0, s.errs.length, ...s.errs.filter(e => !/built-in look stays/.test(e)));
      await page.goto('about:blank');
      const other = await studio({ real: true, size: SMALL });
      await furnished(other);
      ok(...same(await differ(await picture(other.page), after), 'as one that loaded without a break'));
      await other.c.close();
    },
  ],
  "a browser that can't give its graphics memory back": [
    {
      on: page =>
        page.addInitScript(
          '{const g=WebGL2RenderingContext.prototype.getExtension;WebGL2RenderingContext.prototype.getExtension=function(n){return n==="WEBGL_lose_context"?null:g.call(this,n);};}',
        ),
    },
    async ({ page }, ok) => {
      await drawing(page, 2);
      await page.click('#navSwarm');
      await shown(page);
      const n = await page.evaluate('drawn');
      await wait(page, 500);
      ok((await page.evaluate('drawn')) === n, 'it goes on drawing');
      await page.evaluate("document.documentElement.setAttribute('data-theme','light')");
      await page.click('#navOffice');
      await drawing(page, 2);
      const t = await page.evaluate("document.getElementById('office3dTime').innerText");
      ok(/Day/.test(t), `it's day, but the office has the light of the ${t}`);
    },
  ],
  'on a phone': [
    { size: [390, 844], touch: true },
    async ({ page }, ok) => {
      await drawing(page, 2);
      ok(await page.evaluate('chatThread.scrollHeight>chatThread.clientHeight&&!chatThread.scrollTop'), "the chat doesn't begin at its beginning");
      await page.tap('.mobile-menu-btn');
      await wait(page, 400);
      await page.tap('#navSwarm');
      const f = await shown(page);
      await wait(page, 400);
      ok(await page.evaluate("!sidebar.classList.contains('open')&&!sidebarOverlay.classList.contains('active')"), 'the menu is still open');
      const r = await page.evaluate(
        "(r=>[r.x,r.width,Math.round(r.bottom),document.documentElement.scrollWidth])(document.querySelector('#swarmPlace iframe').getBoundingClientRect())",
      );
      ok(r[0] === 0 && r[1] === 390 && r[2] <= 457 && r[3] <= 390, `its place: ${r}`);
      await press(f, 'Full screen');
      await wait(page, 300);
      ok(
        await page.evaluate("document.elementFromPoint(195,830).tagName==='IFRAME'&&document.elementFromPoint(20,20).tagName==='IFRAME'"),
        'something lies over the full screen',
      );
      await press(f, 'Full screen');
      await page.tap('.mobile-menu-btn');
      await wait(page, 400);
      await page.tap('#navOffice');
      await drawing(page, 2);
      await bothAwake(page, ok);
    },
  ],
  'full screen': [
    {},
    async (s, ok) => {
      const { page } = s;
      await page.fill('#taskInput', 'Half a sen');
      await page.click('#navSwarm');
      const f = await shown(page),
        was = await around(page);
      const whole = async (on, more) => {
        await soon(page, `swarmFull===${on}`, 2000);
        await wait(page, 100);
        const got = await page.evaluate(() => {
          const r = document.querySelector('#swarmPlace iframe').getBoundingClientRect(),
            at = (x, y) => document.elementFromPoint(x, y)?.tagName;
          return (
            [r.x, r.y, r.width - innerWidth, r.height - innerHeight].every(v => !v) && at(5, 5) === 'IFRAME' && at(innerWidth - 5, innerHeight - 5) === 'IFRAME'
          );
        });
        ok(got === on && (on || (await around(page)) === was), `${more}: ${on ? 'not the whole window' : 'not back'}`);
      };
      await press(f, 'Full screen');
      await whole(true, 'the button');
      await press(f, 'Full screen');
      await whole(false, 'the button again');
      await press(f, 'Full screen');
      await whole(true, 'once more');
      await page.keyboard.press('Escape');
      await whole(false, 'Escape in the frame');
      await page.keyboard.press('Escape');
      await whole(false, 'Escape again');
      await press(f, 'Full screen');
      await whole(true, 'for the keyboard');
      const seen = [];
      for (let i = 0; i < 14; i++) {
        await page.keyboard.press('Tab');
        seen.push(await page.evaluate("document.activeElement.closest('#sidebar,#chat-panel,.viewport-topbar,.viewport-bottombar')?.id??''"));
      }
      ok(!seen.some(Boolean), `the keyboard got behind it: ${seen}`);
      await page.evaluate('document.activeElement.blur()');
      await page.keyboard.press('Escape');
      await whole(false, 'Escape outside the frame');
      ok((await page.evaluate('taskInput.value')) === 'Half a sen' && !(await page.evaluate("document.querySelectorAll('[inert]').length")), 'the chat');
      await page.evaluate("postMessage({devsquad:'full'},location.origin)");
      await whole(false, 'a message from the Studio itself');
      await page.evaluate(async () => {
        const i = document.createElement('iframe');
        i.srcdoc = "<script>parent.postMessage({devsquad:'full'},'*');parent.postMessage({devsquad:'review'},'*')</script>";
        document.body.append(i);
        await new Promise(f => setTimeout(f, 400));
        i.remove();
      });
      await whole(false, 'a message from another frame');
      ok(!(await page.locator('#reviewModal').isVisible()), 'another frame opened the Review Desk');
    },
  ],
  'the chat keeps every question and its answer': [
    {
      on: async page => {
        page.asked = [];
        await page.route('**/api/spawn', r => page.asked.push(r));
      },
    },
    async ({ page }, ok) => {
      await started(page);
      await soon(page, 'hasLiveDaemon');
      const ask = async (agent, task) => {
        const n = page.asked.length;
        await page.click(item('AI Agents'));
        await page.click(`#chat-panel :text-is("${agent}")`);
        await page.fill('#taskInput', task);
        await page.press('#taskInput', 'Enter');
        while (page.asked.length === n) await wait(page, 50);
      };
      const answer = async (n, file) => {
        await page.asked[n].fulfill({ json: { success: true, artifacts: { [file]: 'x' } } });
        await wait(page, 1100);
      };
      const times = (t, x) => t.split(x).length - 1;
      const holds = async (what, there, gone = []) => {
        const t = await chat(page);
        ok(there.every(x => times(t, x) === 1) && gone.every(x => !t.includes(x)), `${what}: ${JSON.stringify(t.slice(-300))}`);
      };
      /* from the office, over a list, into the Swarm, and back */
      await ask('Alpha BE', 'Add a discount code');
      const open = ['Add a discount code', 'Alpha BE is working on it…'];
      await holds('asked', open, ['Roster']);
      await page.click('#navSwarm');
      await holds('in the Swarm', open);
      await page.click('#navOffice');
      await holds('back in the office', open);
      await page.click('#navOffice');
      await holds('Office HQ once more', open);
      /* an answer that comes while a list is on show belongs behind the list */
      await page.click(item('Projects'));
      await answer(0, 'discount.py');
      await holds('Projects', ['Tracked Projects'], ['discount.py', 'Add a discount code']);
      await page.click('#navSwarm');
      const done = ['Add a discount code', 'discount.py'];
      await holds('the answer is there', done, ['working on it', 'Tracked Projects']);
      ok(
        await page.evaluate('chatThread.scrollHeight>chatThread.clientHeight&&chatThread.scrollHeight-chatThread.scrollTop-chatThread.clientHeight<2'),
        'the newest message is out of view',
      );
      await page.evaluate('chatThread.scrollTop=5');
      await page.click('#navOffice');
      ok((await page.evaluate('chatThread.scrollTop')) === 5, "somebody was reading further up, and it didn't stay there");
      /* with the Swarm open, somebody else is asked. Everyone has a conversation of their own */
      await page.click('#navSwarm');
      await shown(page);
      await ask('Zeta', 'Write the release notes');
      ok(await page.evaluate("swarmOpen&&!!document.querySelector('#swarmPlace iframe')"), 'the Swarm is closed while Zeta is asked');
      await page.click('#navOffice');
      await holds('the other one, in the office', ['Write the release notes', 'Zeta is working on it…'], ['discount']);
      await page.click(item('AI Agents'));
      await page.click('#chat-panel :text-is("Alpha BE")');
      await answer(1, 'notes.md');
      await holds('Alpha again', done, ['notes.md']);
      await page.click(item('AI Agents'));
      await page.click('#chat-panel :text-is("Zeta")');
      await holds('Zeta again', ['Write the release notes', 'notes.md'], ['working on it']);
      /* and a question asked while a list is on show brings the conversation forward */
      await page.click(item('Storage Room'));
      await page.fill('#taskInput', 'And a summary');
      await page.press('#taskInput', 'Enter');
      while (page.asked.length < 3) await wait(page, 50);
      await holds('asked over a list', ['Write the release notes', 'notes.md', 'And a summary'], ['Storage Room & Context']);
      /* somebody else is picked before DevSquad has taken the task: it still goes to the one it was typed to */
      await page.route('**/api/ask', async r => {
        await new Promise(f => setTimeout(f, 600));
        await r.continue();
      });
      await page.fill('#taskInput', 'One more page');
      await page.press('#taskInput', 'Enter');
      await page.evaluate("selectAgent('gamma_qa')");
      while (page.asked.length < 4) await wait(page, 50);
      const to = page.asked[3].request().postDataJSON().agent;
      ok(to === 'zeta_docs' && !(await chat(page)).includes('One more page'), `it went to ${to}`);
      await drawing(page, 2);
    },
  ],
  'the tenth time costs no more than the third': [
    {},
    async (s, ok) => {
      const { page, c } = s;
      await furnished(s);
      const cdp = await c.newCDPSession(page);
      await cdp.send('Performance.enable');
      const rounds = async n => {
        for (let i = 0; i < n; i++) {
          await page.evaluate('__office3dSleep(true).then(()=>__office3dSleep(false))');
          await drawing(page, 2);
        }
        await cdp.send('HeapProfiler.collectGarbage');
        const m = Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map(m => [m.name, m.value]));
        return [m.JSHeapUsedSize / 1048576, m.Nodes, m.JSEventListeners];
      };
      const a = await rounds(3),
        b = await rounds(7);
      ok(b[0] - a[0] < 4 && b[1] <= a[1] + 20 && b[2] <= a[2], `MB, nodes and listeners: ${a} | ${b}`);
    },
  ],
  'a site that answers everything with its home page': [
    {
      on: page =>
        page.route(/\/(swarm|api)\//, r => r.fulfill({ status: 200, contentType: 'text/html', body: '<!DOCTYPE html><title>Home</title><body>Home' })),
    },
    async ({ page }, ok) => {
      await page.click('#navSwarm');
      await wait(page, 1500);
      ok(!(await page.locator('iframe').count()) && /Swarm/.test(await words(page)), await words(page));
    },
  ],
  'a browser without WebGL': [
    { no3d: true },
    async ({ page }, ok) => {
      await wait(page, 2000);
      await page.click('#navSwarm');
      const f = await shown(page);
      ok((await until(f, READY)) === READY, await f.evaluate('line.textContent'));
      await page.click('#navOffice');
      await wait(page, 300);
      ok(await page.locator('#officeCanvas').isVisible(), 'no 2D office');
    },
  ],
  'without 3D': [
    { only2d: true },
    async ({ page }, ok) => {
      await wait(page, 1000);
      const flat = () => page.evaluate('(r=>[r.x,r.y,r.width,r.height].join())(officeCanvas.getBoundingClientRect())'),
        was = await flat();
      for (let i = 0; i < 2; i++) {
        await page.click('#navSwarm');
        const f = await shown(page);
        ok((await until(f, READY)) === READY, await f.evaluate('line.textContent'));
        await page.click('#navOffice');
        await wait(page, 300);
      }
      ok(was === (await flat()) && Number(was.split(',')[2]) > 100, `the 2D office: ${was} is now ${await flat()}`);
    },
  ],
  "the terminal and a relay leave the chat's agent alone": [
    {
      on: async page => {
        page.asked = [];
        await page.route('**/api/spawn', r => page.asked.push(r));
        /* a stand-in for the terminal's window, which comes from the internet: it keeps what's written and lets the check type */
        await page.addInitScript(() => {
          self.term = '';
          self.Terminal = class {
            open() {}
            write(t) {
              self.term += t;
            }
            writeln(t) {
              self.term += `${t}\n`;
            }
            onData(f) {
              self.type = f;
            }
            focus() {}
            clear() {}
          };
        });
      },
    },
    async ({ page }, ok) => {
      await drawing(page, 2);
      await soon(page, 'hasLiveDaemon');
      const pick = async name => {
        await page.click(item('AI Agents'));
        await page.click(`#chat-panel :text-is("${name}")`);
      };
      const sent = async n => {
        while (page.asked.length < n) await wait(page, 50);
        return page.asked[n - 1].request().postDataJSON().agent;
      };
      const send = async task => {
        const n = page.asked.length;
        await page.fill('#taskInput', task);
        await page.press('#taskInput', 'Enter');
        return sent(n + 1);
      };
      const answer = async (n, file) => {
        await page.asked[n].fulfill({ json: { success: true, artifacts: { [file]: 'x' } } });
        await wait(page, 1100);
      };
      const at = async (what, who, there, gone = []) => {
        const t = await chat(page),
          name = await page.evaluate('chatName.textContent');
        ok(name === who && there.every(x => t.split(x).length === 2) && gone.every(x => !t.includes(x)), `${what}: ${name}, ${JSON.stringify(t.slice(-260))}`);
      };
      const badge = () => page.evaluate('termActiveAgentBadge.textContent');
      /* Tools, Terminal belongs to Apex. The chat stays with Alpha */
      await pick('Alpha BE');
      await page.click('#menuBtn-tools');
      await page.click('[data-fn="openTerminalSidecar"]');
      let to = await send('Add a discount code');
      ok(to === 'alpha_be' && (await badge()) === 'APEX', `asked beside Apex's terminal, it went to ${to}, and the terminal is ${await badge()}'s`);
      await at('asked beside the terminal', 'Alpha BE', ['Add a discount code', 'Alpha BE is working on it…']);
      await page.click(item('Projects'));
      await answer(0, 'discount.py');
      await page.click('#navOffice');
      await at('after a list', 'Alpha BE', ['Add a discount code', 'discount.py'], ['working on it']);
      /* the same from a desk's card: opened for Zeta, and meanwhile the chat is with Gamma */
      await page.evaluate("[...document.querySelectorAll('.tag3d')].find(e=>e.textContent==='Zeta').click()");
      await pick('Gamma QA');
      await page.evaluate("document.querySelector('#office3dDesk [data-desk=terminal]').click()");
      to = await send('Test the discount code');
      ok(to === 'gamma_qa' && (await badge()) === 'ZETA_DOCS', `asked beside Zeta's terminal, it went to ${to}, and the terminal is ${await badge()}'s`);
      await at('asked beside another terminal', 'Gamma QA', ['Test the discount code', 'Gamma QA is working on it…'], ['Add a discount code']);
      /* what's typed in the terminal, and its buttons, stay with the terminal's agent */
      for (const [how, js] of [
        ['typed', "type('git status\\r')"],
        ['a button', "sendTerminalCommand('git status')"],
      ]) {
        await page.evaluate("term=''");
        await page.evaluate(js);
        await soon(page, '/@devsquad\\b[^\\n]*$/.test(term)');
        await wait(page, 300);
        const t = await page.evaluate('term');
        ok(
          /zeta_docs@/.test(t) && !/(apex|gamma_qa|alpha_be)@/.test(t) && (await badge()) === 'ZETA_DOCS',
          `${how} in the terminal: ${JSON.stringify(t.slice(-200))}`,
        );
      }
      await at('after the terminal', 'Gamma QA', ['Test the discount code']);
      /* a relay's result belongs where it was started, whoever is on show when it ends */
      for (const [n, where] of [
        [3, 'Zeta'],
        [4, 'a list'],
      ]) {
        await pick('Alpha BE');
        await page.evaluate('openRelayModal()');
        await page.fill('#relayFeatureInput', `Relay ${n}`);
        await page.click('#btnStartRelay');
        await sent(n);
        await page.keyboard.press('Escape');
        if (where === 'Zeta') await pick('Zeta');
        else await page.click(item('Storage Room'));
        await answer(n - 1, `relay-${n}.py`);
        const t = await chat(page);
        ok(!/Relay finished/.test(t), `the relay's result stands in front of ${where}: ${JSON.stringify(t.slice(-200))}`);
        if (where === 'Zeta') await pick('Alpha BE');
        else await page.click('#navOffice');
        await at(`the relay, after ${where}`, 'Alpha BE', ['Add a discount code', `relay-${n}.py`]);
      }
      await drawing(page, 2);
    },
  ],
  'the menu entry, and the keyboard alone': [
    {},
    async ({ page }, ok) => {
      await drawing(page, 2);
      await page.keyboard.press('Tab');
      for (let i = 0; i < 12 && (await page.evaluate('document.activeElement.id')) !== 'navSwarm'; i++) await page.keyboard.press('Tab');
      const looks = name =>
        page.evaluate(n => {
          const e = [...document.querySelectorAll('.nav-item')].find(e => e.textContent.trim() === n),
            s = (document.getAnimations().forEach(a => a.finish()), getComputedStyle(e)),
            r = e.getBoundingClientRect(),
            i = e.querySelector('svg').getBoundingClientRect();
          return [s.color, s.backgroundColor, s.font, s.padding, s.outline, s.cursor, r.x, r.width, r.height, i.x - r.x, i.width].join(' ');
        }, name);
      const focused = await looks('Swarm');
      await page.keyboard.press('Tab');
      await page.keyboard.press('Tab');
      await wait(page, 250);
      ok(
        focused === (await looks('AI Agents')) && (await looks('Swarm')) === (await looks('Projects')),
        `not like its neighbours: ${focused} | ${await looks('AI Agents')}`,
      );
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press('Enter');
      const f = await shown(page);
      ok((await nav(page)) === 'Swarm' && (await page.evaluate('document.activeElement.id')) === 'navSwarm', 'Enter opens it, and the keyboard stays');
      await wait(page, 250);
      const active = await looks('Swarm');
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press(' ');
      await soon(page, 'swarmPlace.hidden');
      await wait(page, 250);
      ok((await nav(page)) === 'Office HQ' && active === (await looks('Office HQ')), `active: ${active} | ${await looks('Office HQ')}`);
      await drawing(page, 2);
      await page.setViewportSize({ width: 1100, height: 640 });
      await wait(page, 300);
      ok(
        (await page.evaluate("navSwarm.title&&getComputedStyle(navSwarm.querySelector('.nav-text')).display")) === 'none' &&
          (await looks('Swarm')) === (await looks('Projects')),
        'the narrow menu',
      );
    },
  ],
  'the demo without the Swarm': [
    { on: page => page.route(/\/(swarm|api)\//, r => r.fulfill({ status: 404, body: 'Not found' })) },
    async ({ page }, ok) => {
      let looked = 0;
      page.on('request', q => /api\/status/.test(q.url()) && looked++);
      await page.click('#navSwarm');
      await wait(page, 6000);
      ok(looked < 2, `the demo looks for DevSquad, ${looked} times`);
      const t = await words(page);
      ok(t === "The Swarm isn't in this demo. It comes with DevSquad on your computer.", t);
      await page.click('#navOffice');
      await drawing(page, 2);
    },
  ],
  'the demo with the Swarm: the 80 recordings, in a frame that its headers allow': [
    { at: () => demo() },
    async ({ page }, ok) => {
      await page.click('#navSwarm');
      const f = await shown(page),
        t = await f.evaluate('document.body.innerText');
      ok(/80 recorded|Release the swarm/.test(t) && !/Your task|My runs|Full screen/.test(t), t.slice(0, 200));
      ok((await words(page)) === '' && (await f.evaluate("fetch('data.json').then(r=>r.json()).then(d=>d[0].tests.length)")) > 0, await words(page));
      await press(f, 'All results');
      ok(await f.locator('#results').isVisible(), "the recordings' results don't open");
      await page.click('#navOffice');
      await drawing(page, 2);
    },
  ],
  'opened before the office has started': [
    { slow: 1500 },
    async (s, ok) => {
      const { page } = s;
      await page.click('#navSwarm');
      await shown(page);
      await wait(page, 5000);
      ok(await page.evaluate('!self.office&&!self.__office3d'), 'the office started behind the Swarm');
      await page.click('#navOffice');
      await furnished(s);
      await drawing(page, 3);
      ok((await page.evaluate('document.querySelectorAll("#office3d canvas").length')) === 1, 'there is no office');
      await bothAwake(page, ok);
      /* and once more, now that it's there */ await page.click('#navSwarm');
      await shown(page);
      await page.click('#navOffice');
      await drawing(page, 2);
      await bothAwake(page, ok);
    },
  ],
  'while it loads': [
    {
      on: page =>
        page.route('**/swarm/', async r => {
          await new Promise(f => setTimeout(f, 1500));
          await r.continue();
        }),
    },
    async ({ page }, ok) => {
      await started(page);
      await page.click('#navSwarm');
      await wait(page, 600);
      let t = await words(page);
      ok(t === 'Opening the Swarm…', t);
      await shown(page);
      t = await words(page);
      ok(t === '', t);
      await page.click('#navOffice');
      await drawing(page, 2);
    },
  ],
  'the city comes while the graphics memory is away': [
    {
      size: SMALL,
      /* the browser reports the loss three seconds late, so that there's time for the city to come in between */
      on: async page => {
        page.held = [];
        await page.route(/\/models\/city\/city\.glb/, r => page.held.push(r));
        await page.addInitScript(() => {
          const late = e => {
            if (!e.isTrusted) return;
            e.preventDefault();
            e.stopImmediatePropagation();
            setTimeout(() => e.target.dispatchEvent(new Event('webglcontextlost', { cancelable: true })), 3000);
          };
          document.addEventListener('webglcontextlost', late, true);
        });
      },
    },
    async ({ page }, ok) => {
      await drawing(page, 2);
      await page.evaluate('navSwarm.click();navOffice.click()');
      await wait(page, 300);
      ok(await page.evaluate('office.isContextLost()&&!swarmOpen'), 'the memory is there');
      for (const r of page.held) await r.continue();
      await wait(page, 1500);
      ok(await page.evaluate('office.isContextLost()'), 'the memory came back too early for this check');
      await drawing(page, 3);
      await bothAwake(page, ok);
    },
  ],
  'what the window says about the model and the server': [
    {
      on: async page => {
        page.held = [];
        await page.route('**/api/status', r => (page.held ? page.held.push(r) : r.continue()));
        /* the FastAPI server's answer */
        await page.route('**/api/spawn', r => r.fulfill({ status: 404, json: { detail: 'Not Found' } }));
      },
    },
    async ({ page }, ok) => {
      const model = () => page.evaluate("[...document.querySelectorAll('#chatThread .fact')].find(e=>/^Model/.test(e.innerText)).lastElementChild.textContent"),
        until = async (text, when) => {
          for (let i = 0; i < 200 && (await model()) !== text; i++) await wait(page, 50);
          ok((await model()) === text, `${when} the card says ${await model()}, not ${text}`);
        };
      await until('Not connected', 'before the first answer');
      await page.evaluate("self.about=chatThread.firstChild;chatThread.append('Said before the answer came')");
      await page.fill('#taskInput', 'Add a disc');
      page.held.splice(0).forEach(r => r.continue());
      page.held = null;
      await until('template-offline', 'connected');
      await squad.stop();
      await until('Not connected', 'without DevSquad');
      await squad.start();
      await until('template-offline', 'with DevSquad again');
      ok(
        await page.evaluate("chatThread.firstChild===about&&/Said before the answer came$/.test(chatThread.innerText)&&taskInput.value==='Add a disc'"),
        `the conversation changed: ${JSON.stringify((await chat(page)).slice(-200))}`,
      );
      await page.fill('#taskInput', 'Add a discount code');
      await page.press('#taskInput', 'Enter');
      await soon(page, "/Nothing ran|didn't work/.test(chatThread.innerText)");
      const t = (await chat(page)).split('Add a discount code').at(-1).trim();
      ok(t === "Nothing ran. This server takes no tasks from the chat. Start DevSquad with devsquad up, without --fastapi.", t);
      await drawing(page, 2);
    },
  ],
};
async function inside() {
  await squad.start();
  try {
    await record('run-1', 'plan test code check review pack', 4000, 'Send a receipt by email');
    await proven('run-1', 'Send a receipt by email');
    for (const name of mine(Object.keys(INSIDE).filter(n => n.includes(MORE.join(' '))))) {
      const [how, check] = INSIDE[name];
      let s,
        n = 0;
      try {
        s = await studio(how);
        await check(s, (ok, more) => say(name + (n++ ? ` (${n})` : ''), ok, more));
        if (s.errs.length) say(`${name} (errors)`, false, [...new Set(s.errs)].join(' | '));
      } catch (e) {
        say(name, false, e.message.split('\n')[0]);
      }
      await s?.c.close();
    }
  } finally {
    await squad.stop();
    fs.rmSync(squad.folder, { recursive: true, force: true });
  }
}

const KINDS = { own, layout, use, public: samePublic, inside };
if (!KINDS[KIND]) { console.log('node tools/swarm/check.js own|layout|use|public|inside [PART PARTS] [more]'); process.exit(2); }
server.listen(0, '127.0.0.1', async () => {
  home = `http://127.0.0.1:${server.address().port}`;
  browser = await launch();
  try { await KINDS[KIND](); } catch (e) {
    say('the check itself', false, e.stack);
  } finally { await browser.close(); server.close(); server.closeAllConnections(); }
  if (!process.exitCode) { console.log(`${KIND} ${PART}: ${good} right, ${wrong} wrong`); process.exitCode = wrong || !good ? 1 : 0; }
});
