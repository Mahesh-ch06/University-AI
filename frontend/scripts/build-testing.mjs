/**
 * Second half of `npm run build`: puts the version named by TESTING_COMMIT into dist/testing (docs/119).
 * Without TESTING_COMMIT it does nothing. If anything goes wrong it leaves the live build as it is and says so:
 * the live site must never fail to publish because of a version under test.
 */
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const commit = (process.env.TESTING_COMMIT || "").trim().toLowerCase();
const repository = (process.env.RENDER_GIT_REPO_SLUG || "").trim();
const api = (process.env.VITE_API_BASE_URL || "").trim().replace(/\/+$/, "");
const out = resolve("dist", "testing");

// Runs before the version under test: it keeps its own chat, separate from the live chat in the same browser, and
// shows the address the owner opened.
const FIRST = `(function () {
  try {
    var p = Storage.prototype, get = p.getItem, set = p.setItem, remove = p.removeItem;
    p.getItem = function (k) { return get.call(this, "testing:" + k); };
    p.setItem = function (k, v) { return set.call(this, "testing:" + k, v); };
    p.removeItem = function (k) { return remove.call(this, "testing:" + k); };
    p.clear = function () {
      for (var i = this.length - 1; i >= 0; i--) {
        var k = this.key(i);
        if (k && k.indexOf("testing:") === 0) remove.call(this, k);
      }
    };
    if (/^\\/testing\\/(index\\.html)?$/.test(location.pathname)) {
      history.replaceState(null, "", "/testing=1" + location.search + location.hash);
    }
  } catch (e) {}
})();
`;

function build() {
  const work = mkdtempSync(join(tmpdir(), "testing-version-"));
  try {
    const run = (command, args, cwd, env = {}) =>
      execFileSync(command, args, { cwd, stdio: "inherit", timeout: 300_000, env: { ...process.env, ...env } });
    const archive = join(work, "source.tar.gz");
    run("curl", ["-fsSL", "--retry", "3", "-o", archive, `https://codeload.github.com/${repository}/tar.gz/${commit}`], work);
    const source = join(work, "source");
    mkdirSync(source);
    run("tar", ["-xzf", archive, "-C", source, "--strip-components=1"], work);
    const app = join(source, "frontend");
    run("npm", ["ci", "--no-audit", "--no-fund"], app);
    run("npx", ["vite", "build", "--base=/testing/", "--outDir", out, "--emptyOutDir"], app,
      { VITE_API_BASE_URL: `${api}/testing` });
    writeFileSync(join(out, "testing-first.js"), FIRST);
    const page = join(out, "index.html");
    const html = readFileSync(page, "utf8");
    const ready = html.replace("<head>",
      '<head>\n    <meta name="robots" content="noindex" />\n    <script src="/testing/testing-first.js"></script>');
    if (ready === html) throw new Error("index.html has no <head>");
    writeFileSync(page, ready);
    console.log(`Testing version ${commit.slice(0, 7)} is in dist/testing.`);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
}

if (!commit) {
  // The normal case.
} else if (!/^[0-9a-f]{40}$/.test(commit) || !/^[\w.-]+\/[\w.-]+$/.test(repository) || !api) {
  console.warn("Testing version skipped: TESTING_COMMIT, RENDER_GIT_REPO_SLUG or VITE_API_BASE_URL is not usable.");
} else {
  try {
    build();
  } catch (error) {
    if (existsSync(out)) rmSync(out, { recursive: true, force: true });
    console.warn(`Testing version skipped, the live site is not affected: ${error.message}`);
  }
}
