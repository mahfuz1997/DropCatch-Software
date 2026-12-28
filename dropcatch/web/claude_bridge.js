// Run by the Claude app, which brings its own Node. Passes Claude's questions on to the DropCatch on this PC, one line of
// JSON each, and its answers back. While DropCatch is closed it still says hello and what can be asked, so that Claude
// can tell you to start it. See dropcatch/claude.py.
"use strict";
const fs = require("node:fs"), http = require("node:http"), path = require("node:path"), readline = require("node:readline");

const setup = JSON.parse(fs.readFileSync(path.join(__dirname, "setup.json"), "utf8"));
const CLOSED = "DropCatch isn't running on this PC, so its data can't be read. Ask the user to start DropCatch, then try again.";
const OLD_KEY = "DropCatch no longer accepts this connection. Ask the user to open Settings in DropCatch, get a new file under Ask Claude, and open it with the Claude app.";
const WAIT = 150_000; // the first prices after a start can take a while

function port() {
  try { // DropCatch takes another port when its usual one is in use
    const n = parseInt(fs.readFileSync(setup.port_file, "utf8"), 10);
    if (n > 0 && n < 65536) return n;
  } catch { /* the one it had when this file was made */ }
  return setup.port;
}

function ask(line) {
  return new Promise((done, failed) => {
    const body = Buffer.from(line, "utf8");
    const req = http.request({ host: "127.0.0.1", port: port(), path: "/api/claude/ask", method: "POST", agent: false,
      headers: { "Content-Type": "application/json", "Content-Length": body.length, Authorization: `Bearer ${setup.key}` } }, (res) => {
      const parts = [];
      res.on("data", (d) => parts.push(d));
      res.on("error", failed);
      res.on("end", () => done({ status: res.statusCode, text: Buffer.concat(parts).toString("utf8") }));
    });
    req.setTimeout(WAIT, () => req.destroy(Object.assign(new Error("no answer in time"), { code: "SLOW" })));
    req.on("error", failed);
    req.end(body);
  });
}

function alone(msg, why) {
  const p = msg.params || {};
  switch (msg.method) {
    case "initialize": return { result: { ...setup.hello, protocolVersion: setup.versions.includes(p.protocolVersion) ? p.protocolVersion : setup.versions[0] } };
    case "server/discover": return { result: setup.discover };
    case "tools/list": return { result: setup.tools };
    case "ping": return { result: {} };
    case "tools/call": return { result: { resultType: "complete", content: [{ type: "text", text: why }], isError: true } };
    default: return { error: { code: -32601, message: `unknown method: ${msg.method}` } };
  }
}

const say = (msg) => process.stdout.write(JSON.stringify(msg) + "\n");

async function handle(line) {
  let msg;
  try { msg = JSON.parse(line); } catch { return say({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "not JSON" } }); }
  if (!msg || typeof msg !== "object" || msg.id === undefined || msg.method === undefined) return; // wants no answer
  let why = CLOSED;
  try {
    const { status, text } = await ask(line);
    if (status === 200) return say(JSON.parse(text));
    why = status === 401 ? OLD_KEY : `DropCatch could not answer (${status}).`;
  } catch (e) {
    if (e.code === "SLOW") why = "DropCatch took too long to answer. Try again, or ask for fewer names.";
    else if (e.code !== "ECONNREFUSED") why = `${CLOSED} (${e.code || e.message})`;
  }
  say({ jsonrpc: "2.0", id: msg.id, ...alone(msg, why) });
}

readline.createInterface({ input: process.stdin }).on("line", (line) => { if (line.trim()) handle(line); });
