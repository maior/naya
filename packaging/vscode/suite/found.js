// Runs inside a real VS Code in which nobody ever opens a .naya file or presses a button: servers are started as a coding AI or a terminal does it.
const vscode = require("vscode");
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");
const wait = ms => new Promise(r => setTimeout(r, ms));

exports.run = async () => {
  const seen = { servers: [] }, dir = process.env.NAYA_WORK, all = [];
  const ext = vscode.extensions.all.find(e => e.packageJSON.name === "naya-lang");
  const now = () => ext.exports?.shown?.();
  const until = async (f, ms, what) => { const t = Date.now(); for (; Date.now() < t + ms; await wait(50)) if (await f()) return Date.now() - t; throw new Error(`never: ${what} ${JSON.stringify(now() || null)}`); };
  const note = (at, n = "") => path.join(dir, at, "out", `events${n}.jsonl.page`);
  const start = async (at, file, n) => { // without a terminal, in a group of its own
    const p = spawn(process.env.NAYA_BIN, ["run", file], { cwd: path.join(dir, at), detached: true, stdio: "ignore" });
    all.push(p);
    seen.servers.push(p.pid);
    await until(() => fs.existsSync(note(at, n)), 90000, `${file} runs`);
    return p;
  };
  const end = async (p, sign) => { const gone = new Promise(r => p.once("exit", r)); process.kill(-p.pid, sign); await gone; };
  const shows = file => () => now()?.state && now().state.name === file && now().state.running && now().state.ops?.live;
  const focus = () => { const t = vscode.window.tabGroups.activeTabGroup.activeTab; return [t?.label, vscode.window.activeTextEditor && path.basename(vscode.window.activeTextEditor.document.uri.fsPath)]; };
  const closes = async () => { const t = vscode.window.tabGroups.all.flatMap(g => g.tabs).filter(t => t.input instanceof vscode.TabInputWebview); await vscode.window.tabGroups.close(t); };
  try {
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(path.join(dir, "note.txt")), vscode.ViewColumn.One);
    seen.before = [await until(shows("early.naya"), 30000, "the server that ran before the editor was opened"), now().open, now().bar, ...focus()];
    process.kill(-Number(process.env.NAYA_EARLY), "SIGTERM");
    await until(() => now().state.title === "The server is off", 20000, "it is off");
    seen.off = [now().state.say, now().open];

    const a = await start("a", "a.naya");
    seen.ai = [await until(shows("a.naya"), 15000, "the server of an AI"), now().open, now().bar, ...focus()];
    const b = await start("b", "b.naya");
    await until(() => now().other, 15000, "the other server is told");
    seen.other = [now().other, now().state.name, now().open];
    await vscode.commands.executeCommand("naya.other", note("b"));
    seen.changed = [await until(shows("b.naya"), 15000, "the other server"), now().open];

    await closes();
    await until(() => !now().open, 5000, "it is closed");
    await end(b, "SIGKILL");
    await until(() => !now().state.running, 20000, "the killed server is off");
    seen.killed = [now().state.title, fs.existsSync(note("b"))];
    const again = await start("b", "b.naya");
    await until(shows("b.naya"), 20000, "it runs again");
    await wait(1000);
    seen.closed = [now().open, now().bar];
    await vscode.commands.executeCommand("naya.picture");
    seen.asked = [now().open, now().state.name, now().state.running];
    for (const p of [a, again]) await end(p, "SIGTERM");
    await until(() => !now().state.running, 20000, "all is off");
    await vscode.commands.executeCommand("naya.other", note("a"));
    await wait(1500);
    seen.last = now().state.name;
  } catch (e) { seen.crash = String(e.stack || e); }
  for (const p of all) try { process.kill(-p.pid, "SIGKILL"); } catch { /* it is gone */ }
  fs.writeFileSync(process.env.NAYA_SEEN, JSON.stringify(seen, null, 1));
};
