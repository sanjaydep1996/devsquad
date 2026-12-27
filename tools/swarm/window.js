/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* The person in front of DevSquad's window, for real.py: opens it, types into the chat and reads what the Swarm says. Nothing here touches the Swarm.

     node tools/swarm/window.js [an unpacked three@0.170.0 package from npm]

   It takes one JSON list per line and answers each with a line: ["ready"], ["open", ADDRESS, PIXELS], ["type", TEXT], ["chat"] or ["picture", FILE].
   In between it tells what can be read in the Swarm whenever that changes: {"seen": {at, line, note, mine, touched}}. It ends with its input, and
   with 2 when there's no Playwright. */
const readline = require('readline'), say = what => process.stdout.write(`${JSON.stringify(what)}\n`);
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
    const now = { line: read('line'), note: read('note'), mine: read('mine'), touched }, key = JSON.stringify(now);
    if (key !== last) { last = key; self.saw({ at: Date.now() / 1000, ...now }); }
  };
  for (const what of ['pointerdown', 'pointermove', 'wheel', 'touchstart', 'keydown']) addEventListener(what, () => touched++, true);
  document.addEventListener('DOMContentLoaded', () => {
    new MutationObserver(look).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'class'] });
    setInterval(look, 200);
  });
};

let browser, page;
const connected = () => page.waitForFunction(() => document.getElementById('daemonBadge')?.innerText === 'Connected', null, { timeout: 60000 });
const DO = {
  ready: async () => '',
  async open(address, pixels) {
    browser = await tools.launch();
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: pixels });
    await context.exposeBinding('saw', (_, seen) => say({ seen }));
    await context.addInitScript(WATCH);
    page = await context.newPage();
    page.setDefaultTimeout(60000);
    page.on('pageerror', e => say({ seen: { error: e.message } }));
    const three = tools.threeIn(process.argv[2]);
    await tools.stayHome(page, { three, none: !three });
    await page.goto(address);
    await connected();
    await page.getByRole('button', { name: 'Swarm', exact: true }).click();
    await page.waitForSelector('#swarmPlace iframe.on');
  },
  async type(text) {
    await connected();
    await page.click('#taskInput');
    await page.keyboard.type(text, { delay: 15 });
    await page.keyboard.press('Enter');
  },
  chat: () => page.locator('#chatThread .msg-bubble').last().innerText(),
  picture: file => page.screenshot({ path: file, type: 'jpeg', quality: 82 }),
};
(async () => {
  for await (const line of readline.createInterface({ input: process.stdin })) {
    const [what, ...more] = JSON.parse(line);
    await DO[what](...more).then(answer => say({ answer: typeof answer === 'string' ? answer : '' }), e => say({ error: e.message.split('\n')[0] }));
  }
  await browser?.close();
})();
