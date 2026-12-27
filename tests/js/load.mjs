/* Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
   Licensed under the MIT License. See LICENSE in the project root. */
/* The page's modules are .js files with no package.json beside them: a browser takes them as modules, Node 20 doesn't. So they're read
   and imported as data: addresses, with their imports of each other turned into such addresses too. */
import { readFileSync } from "node:fs";

const address = name => {
  const code = readFileSync(new URL(`../../devsquad/web/swarm/${name}.js`, import.meta.url), "utf8").replace(/from "\.\/(\w+)\.js"/g, (_, other) => `from "${address(other)}"`);
  return "data:text/javascript;base64," + Buffer.from(code).toString("base64");
};
export const load = name => import(address(name));
