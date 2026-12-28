/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* The person in front of DevSquad's window, for real.py: opens it, types into the chat and reads what the Swarm says. Nothing here touches the Swarm.

     node tools/swarm/window.js '{"three": "", "words": false, "pixels": 1, "fonts": false}'

   three: an unpacked three@0.170.0 package from npm. words: a browser without 3D. pixels: for each point of the screen. fonts: the window may load its own.
   It takes one JSON list per line and answers each with a line: ["ready"], ["open", ADDRESS], ["type", TEXT], ["chat"], ["desk"] or ["picture", FILE].
   In between it tells what can be read in the Swarm whenever that changes: {"seen": {at, line, note, mine, mode, touched}}, and every error in the window:
   {"seen": {error}}. It ends with its input, and with 2 when there's no Playwright. */
const HOW = JSON.parse(process.argv[2] || '{}'), readline = require('readline'), say = what => process.stdout.write(`${JSON.stringify(what)}\n`);
let tools;
try {
  tools = require('./browser.js');
} catch (e) {
  if (e.code !== 'MODULE_NOT_FOUND') throw e;
  console.error('This needs Playwright for Node with Chromium: npm install playwright, then npx playwright install chromium.');
  process.exit(2);
}

/* In the Swarm's page: the headline, the line below it, and what it says about the run, as far as somebody can read them */
const WATCH = () => {
  if (self === top || location.pathname !== '/swarm/') return;
  let last = '', touched = 0;
  const read = id => {
    const e = document.getElementById(id), r = e?.getBoundingClientRect();
    const there = r?.width > 0 && r.top >= 0 && r.left >= 0 && r.bottom <= innerHeight && r.right <= innerWidth && e.checkVisibility({ opacityProperty: true, visibilityProperty: true });
    return there ? e.innerText.replace(/\s+/g, ' ').trim() : '';
  };
  const look = () => {
    const now = { line: read('line'), note: read('note'), mine: read('mine'), mode: document.body.dataset.mode, touched }, key = JSON.stringify(now);
    if (key !== last) { last = key; self.saw({ at: Date.now() / 1000, ...now }); }
  };
  for (const what of ['pointerdown', 'pointermove', 'wheel', 'touchstart', 'keydown']) addEventListener(what, () => touched++, true);
  document.addEventListener('DOMContentLoaded', () => {
    new MutationObserver(look).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'class', 'data-mode'] });
    setInterval(look, 200);
  });
};

let browser, page;
const connected = () => page.waitForFunction(() => document.getElementById('daemonBadge')?.innerText === 'Connected', null, { timeout: 60000 });
const swarm = () => page.frames().find(f => /\/swarm\/$/.test(f.url()));
/* What a browser reports although nothing is wrong: what the internet would bring doesn't come here, DevSquad is killed on purpose, this project has no usage file, and a
   task that fails is answered with a 500 */
const harmless = m => /net::ERR_/.test(m.text()) || (/status of 404/.test(m.text()) && /\/data\/usage\.json$/.test(m.location().url)) || (/status of 500/.test(m.text()) && /\/api\/spawn$/.test(m.location().url)) || (HOW.words && /WebGL/.test(m.text()));
const DO = {
  ready: async () => '',
  async open(address) {
    browser = await tools.launch(HOW.words);
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: HOW.pixels || 1 });
    await context.exposeBinding('saw', (_, seen) => say({ seen }));
    await context.addInitScript(WATCH);
    page = await context.newPage();
    page.setDefaultTimeout(60000);
    page.on('pageerror', e => say({ seen: { error: e.message } }));
    page.on('console', m => m.type() === 'error' && !harmless(m) && say({ seen: { error: `${m.text()} ${m.location().url}` } }));
    const three = tools.threeIn(HOW.three);
    await tools.stayHome(page, { three, none: !three, fonts: HOW.fonts });
    await page.goto(address);
    await connected();
    await page.getByRole('button', { name: 'Swarm', exact: true }).click();
    await page.waitForSelector('#swarmPlace iframe.on');
    while ((await swarm().evaluate('document.body.dataset.mode')) === 'loading') await page.waitForTimeout(100);
    return HOW.fonts && !(await page.evaluate("document.fonts.ready.then(() => [...document.fonts].some(f => f.status === 'loaded'))")) ? 'no fonts' : '';
  },
  async type(text) {
    await connected();
    await page.click('#taskInput');
    await page.keyboard.type(text, { delay: 15 });
    await page.keyboard.press('Enter');
  },
  chat: () => page.locator('#chatThread .msg-bubble').last().innerText(),
  /* presses the Swarm's own button, and reads which change the Review Desk shows */
  async desk() {
    await swarm().getByRole('button', { name: 'Open the Review Desk' }).click();
    await page.waitForFunction(() => /Status:/.test(document.getElementById('reviewTaskDetail').innerText));
    await page.waitForTimeout(1000);
    const got = await page.evaluate(() => {
      const text = document.getElementById('reviewTaskDetail').innerText.replace(/\s+/g, ' ').trim(), cards = [...document.querySelectorAll('#reviewTaskList [data-task]')];
      const apply = [...document.querySelectorAll('#reviewTaskDetail button')].some(b => /Apply/.test(b.innerText) && b.checkVisibility());
      return { text, waiting: cards.length, marked: cards.filter(c => c.getAttribute('aria-current') === 'true').map(c => c.dataset.task), apply };
    });
    await page.keyboard.press('Escape');
    return JSON.stringify(got);
  },
  /* A slow computer can't draw at its best while the robots move, so the page has lowered that. For the picture it's held at its best. The scene stays as it is */
  async picture(file) {
    await swarm().evaluate(async () => {
      self.keepLevel = true;
      self.dashcam.scene.level(0);
      for (let i = 0; i < 4; i++) await new Promise(requestAnimationFrame);
    });
    await page.screenshot({ path: file, type: 'jpeg', quality: 86 });
    await swarm().evaluate(() => { self.keepLevel = false; });
  },
};
(async () => {
  for await (const line of readline.createInterface({ input: process.stdin })) {
    const [what, ...more] = JSON.parse(line);
    await DO[what](...more).then(answer => say({ answer: typeof answer === 'string' ? answer : '' }), e => say({ error: e.message.split('\n')[0] }));
  }
  await browser?.close();
})();
