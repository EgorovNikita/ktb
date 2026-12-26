// Count complete strings, including boundaries. The tokenizer never sees answer keys.
const fs = require("node:fs");
const path = require("node:path");
const {getEncoding} = require("js-tiktoken");
const pkg = JSON.parse(fs.readFileSync(path.resolve(path.dirname(require.resolve("js-tiktoken")), "../package.json"), "utf8"));
if (pkg.version !== "1.0.21") throw Error("Unexpected js-tiktoken version");
const inputs = JSON.parse(fs.readFileSync(0, "utf8"));
const result = {};
for (const name of ["o200k_base","cl100k_base"]) {
    const enc = getEncoding(name);
    result[name] = inputs.map(text => enc.encode(text, [], []).length);
}
process.stdout.write(JSON.stringify(result));

