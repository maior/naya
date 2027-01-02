// Runs inside a real VS Code that was given one file and no folder, as by a double click on it: the run button, a server and then a program that ends.
const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const wait = ms => new Promise(r => setTimeout(r, ms));

exports.run = async () => {
  const seen = { processes: [] }, file = process.env.NAYA_WORK;
  try {
    const ext = vscode.extensions.all.find(e => e.packageJSON.name === "naya-lang");
    const now = () => ext.exports?.shown?.();
    const until = async (f, ms, what) => { for (const end = Date.now() + ms; Date.now() < end; await wait(50)) if (await f()) return; throw new Error(`never: ${what} ${JSON.stringify(now()?.state)} ${JSON.stringify(seen)}`); };
    vscode.tasks.onDidStartTaskProcess(e => seen.processes.push(["began", e.processId > 0]));
    vscode.tasks.onDidEndTaskProcess(e => seen.processes.push(["ended", e.exitCode]));
    const press = async f => { await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(f), vscode.ViewColumn.One); await vscode.commands.executeCommand("naya.run"); };
    await until(() => ext.isActive, 20000, "the extension is there");
    seen.folders = vscode.workspace.workspaceFolders?.length ?? 0;
    await press(file);
    await until(() => now()?.state?.ops?.live, 90000, "the server runs");
    await wait(2500); // it is not taken back
    seen.server = [now().state.title, now().state.running, now().open, now().bar];
    seen.answer = await (await fetch(`http://127.0.0.1:${process.env.NAYA_PORT}/pay`)).text();
    vscode.tasks.taskExecutions.forEach(t => t.terminate());
    await until(() => now().state.title === "The server is off", 20000, "it is off");
    await until(() => fetch(`http://127.0.0.1:${process.env.NAYA_PORT}/pay`).then(() => false, () => true), 10000, "nobody answers");
    await press(path.join(path.dirname(file), "well.naya"));
    await until(() => now()?.state?.name === "well.naya" && now().state.tone === "ok", 60000, "the other one ends");
    seen.well = now().state.title;
    seen.left = fs.readdirSync(path.dirname(file)).sort();
  } catch (e) { seen.crash = String(e.stack || e); }
  fs.writeFileSync(process.env.NAYA_SEEN, JSON.stringify(seen, null, 1));
};
