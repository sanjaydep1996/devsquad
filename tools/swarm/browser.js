/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* What check.js and window.js have in common: a browser that looks at the Studio and takes nothing from the internet but three.js, and that from a folder if there is one. */
const { chromium } = require('playwright'), fs = require('fs'), path = require('path');
const CDN = 'https://cdn.jsdelivr.net/npm/three@0.170.0/';
/* 3D also without a graphics card */
const launch = () => chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
/* an unpacked three@0.170.0 package from npm, or an empty string */
const threeIn = folder => (folder && fs.existsSync(path.join(folder, 'build/three.module.js')) ? path.resolve(folder) : '');
/* three: such a folder, or an empty string for the internet. none: not even three.js. slow: milliseconds until it comes */
const stayHome = (page, { three = '', none = false, slow = 0 }) =>
  page.route(
    u => u.hostname !== '127.0.0.1',
    async r => {
      const url = r.request().url();
      if (!url.startsWith(CDN) || none) return r.abort();
      if (slow) await new Promise(f => setTimeout(f, slow));
      if (!three) return r.continue();
      r.fulfill({ path: path.join(three, url.slice(CDN.length)), contentType: 'text/javascript' }).catch(() => {});
    },
  );
module.exports = { launch, threeIn, stayHome };
