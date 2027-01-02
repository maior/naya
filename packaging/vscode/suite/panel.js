// Runs inside a real VS Code: presses the run button for each kind of program. test_vscode_panel.py looks at what is drawn and clicks in it, in turns:
// this writes NAME.here, and goes on when NAME.done is there.
const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const wait = ms => new Promise(r => setTimeout(r, ms));

exports.run = async () => {
  const seen = {}, clip = process.env.NAYA_NO_CLAUDE ? await vscode.env.clipboard.readText() : null; // of the person at this computer: it is put back, and never written down
  vscode.window.onDidChangeTextEditorSelection(e => { (seen.went ||= []).push([path.basename(e.textEditor.document.uri.fsPath), e.textEditor.document.lineAt(e.selections[0].active.line).text.trim()]); });
  try {
    const dir = process.env.NAYA_WORK, turns = process.env.NAYA_TURNS;
    const ext = vscode.extensions.all.find(e => e.packageJSON.name === "naya-lang");
    const until = async (f, ms, what) => { for (const end = Date.now() + ms; Date.now() < end; await wait(50)) if (await f()) return; throw new Error(`never: ${what} ${JSON.stringify(ext.exports?.shown?.()?.state)}`); };
    const now = () => ext.exports.shown();
    const turn = async name => {
      fs.writeFileSync(path.join(turns, name + ".here"), "");
      await until(() => fs.existsSync(path.join(turns, name + ".done")) || fs.existsSync(path.join(turns, "wrong")), 200000, `${name}.done`);
      const e = vscode.window.activeTextEditor;
      seen[name] = { ...now(), at: e && [path.basename(e.document.uri.fsPath), e.selection.active.line], left: fs.readdirSync(dir).sort() };
    };
    const open = async n => vscode.window.showTextDocument(await vscode.workspace.openTextDocument(path.join(dir, n)), vscode.ViewColumn.One);
    const press = async (n, done, ms = 90000) => {
      await open(n);
      const since = Date.now();
      await vscode.commands.executeCommand("naya.run");
      seen.opened = [...(seen.opened || []), [n, Date.now() - since, now()?.open]];
      await until(() => now()?.state?.running, 20000, `${n} runs`); // before that it tells of the run before
      await until(() => now()?.state && path.basename(now().state.name) === path.basename(n) && done(now().state), ms, n);
    };
    await press("stop.naya", s => s.stop);
    const tab = vscode.window.tabGroups.activeTabGroup.activeTab; // activeTextEditor still names the code when the picture has the focus
    seen.focus = tab.input instanceof vscode.TabInputText && path.basename(tab.input.uri.fsPath);
    await turn("stop");
    await press("well.naya", s => s.tone === "ok");
    await turn("well");
    await press("card.naya", s => s.tone === "ok" && s.kind === "server");
    await turn("server");
    vscode.tasks.taskExecutions.forEach(t => t.terminate());
    await until(() => now().state.tone === "wait", 20000, "the server is off");
    seen.off = now().state.title;
    await press("pay&co/card.naya", s => s.tone === "ok" && s.kind === "server"); // its agent may hold a stop by itself
    await turn("guard");
    if (clip !== null) seen.clipboard = await vscode.env.clipboard.readText();
    if (clip !== null) await vscode.env.clipboard.writeText(clip);
    vscode.tasks.taskExecutions.forEach(t => t.terminate());
    await until(() => now().state.tone === "wait", 30000, "the guarded server is off");
    await press("till/pricing.naya", s => s.tone === "ok");
    await turn("library");
    await press("sheet/sheet.naya", s => s.title.includes("ended"));
    await turn("big");
    await turn("closed"); // a person closes the picture
    await press("well.naya", s => s.tone === "ok");
    seen.stays = now().open;
    await vscode.commands.executeCommand("naya.picture");
    seen.again = [now().open, now().state.tone];
    await open("stop.naya"); // the last run of another file is still known
    await vscode.commands.executeCommand("naya.picture");
    await until(() => now()?.state, 20000, "the last run");
    seen.last = now().state.stop;
    process.env.LC_ALL = "ko_KR.UTF-8"; // the terminal speaks Korean, the editor itself does not
    await open("well.naya");
    await vscode.commands.executeCommand("naya.picture");
    await until(() => now()?.state?.name === "well.naya", 20000, "the other language");
    seen.korean = now().state.title;
    await vscode.workspace.getConfiguration("naya").update("path", process.env.NAYA_OLD, vscode.ConfigurationTarget.Global);
    await open("well.naya");
    const ended = new Promise(r => vscode.tasks.onDidEndTaskProcess(e => r(e.exitCode)));
    await vscode.commands.executeCommand("naya.run");
    seen.old = [await Promise.race([ended, wait(60000).then(() => "timeout")]), fs.existsSync(path.join(turns, "old.ran")) && fs.readFileSync(path.join(turns, "old.ran"), "utf8").trim(), [...ext.exports.told]];
  } catch (e) { seen.crash = String(e.stack || e); }
  fs.writeFileSync(process.env.NAYA_SEEN, JSON.stringify(seen, null, 1));
};
