"use strict";

const {readFileSync} = require("node:fs");
const {detect} = require("./js_clients.cjs");

const blocks = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(blocks.map(source => detect(source))));
