// Runs inside a real VS Code in which nobody ever opens a .naya file or presses a button: a program is made as a coding AI or a terminal does it.
const vscode = require("vscode");
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");
const wait = ms => new Promise(r => setTimeout(r, ms));

exports.run = async () => {
  const seen = {}, dir = process.env.NAYA_WORK, all = [], file = path.join(dir, "pay.naya");
  const ext = vscode.extensions.all.find(e => e.packageJSON.name === "naya-lang");
  const now = () => ext.exports?.shown?.();
  const until = async (f, ms, what) => { const t = Date.now(); for (; Date.now() < t + ms; await wait(50)) if (await f()) return Date.now() - t; throw new Error(`never: ${what} ${JSON.stringify(now() || null)}`); };
  const naya = words => { const p = spawn(process.env.NAYA_BIN, words, { cwd: dir, detached: true, stdio: ["pipe", "pipe", "ignore"] }); all.push(p); return p; };
  const does = async (...words) => { const p = naya(words); p.stdout.resume(); return new Promise(r => p.once("exit", r)); };
  const text = fs.readFileSync(file, "utf8"), write = t => fs.writeFileSync(file, t);
  const says = (title, name = "pay.naya") => () => now()?.state?.title === title && now().state.name === name;
  const boxed = () => now()?.state?.making?.box;
  const focus = () => { const t = vscode.window.tabGroups.activeTabGroup.activeTab; return [t?.label, vscode.window.activeTextEditor && path.basename(vscode.window.activeTextEditor.document.uri.fsPath)]; };
  const pictures = () => vscode.window.tabGroups.all.flatMap(g => g.tabs).filter(t => t.input instanceof vscode.TabInputWebview);
  let opened = 0;
  vscode.window.tabGroups.onDidChangeTabs(e => { opened += e.opened.filter(t => t.input instanceof vscode.TabInputWebview).length; });
  try {
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(path.join(dir, "note.txt")), vscode.ViewColumn.One);
    await until(() => ext.isActive, 20000, "the extension is there");
    seen.nothing = !now();

    write(text.replace("n: Int)", "n: Int"));
    await does("check", "pay.naya");
    seen.broken = [await until(() => boxed() && now().open, 10000, "the first command"), boxed().fns, now().state.title, ...focus()];
    // the tools of a coding AI, over the protocol that they have
    write(text);
    const mcp = naya(["mcp"]), ask = m => mcp.stdin.write(JSON.stringify({ jsonrpc: "2.0", ...m }) + "\n");
    mcp.stdout.resume();
    ask({ id: 1, method: "initialize", params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "t", version: "1" } } });
    ask({ method: "notifications/initialized" });
    ask({ id: 2, method: "tools/call", params: { name: "compile", arguments: { file: "pay.naya" } } });
    seen.built = [await until(says("It is built"), 10000, "the tool of an AI"), boxed(), now().state.making.tries.map(t => t.ok)];
    mcp.stdin.end();

    const server = naya(["run", "pay.naya"]);
    server.stdout.resume();
    await until(() => now().state.ops?.live && now().state.running, 90000, "the server runs");
    seen.runs = [opened, pictures().length, now().bar, now().state.making, ...focus()];
    await does("check", "other.naya"); // of another program, while this one runs
    await until(() => now().other, 10000, "the other is told");
    seen.other = [now().other, now().state.name, now().state.running];
    process.kill(-server.pid, "SIGTERM");
    await until(says("The server is off"), 20000, "it is off");

    await vscode.window.tabGroups.close(pictures());
    await until(() => !now().open, 5000, "it is closed");
    write(text.replace("n: Int)", "n: Int"));
    await does("check", "pay.naya");
    await until(() => boxed(), 10000, "the next mistake");
    await wait(700);
    seen.closed = [now().open, pictures().length];
  } catch (e) { seen.crash = String(e.stack || e); }
  for (const p of all) try { process.kill(-p.pid, "SIGKILL"); } catch { /* it is gone */ }
  fs.writeFileSync(process.env.NAYA_SEEN, JSON.stringify(seen, null, 1));
};
