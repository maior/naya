// Runs inside a real VS Code. Writes what it saw to $NAYA_SEEN; test_vscode.py judges it.
const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const wait = ms => new Promise(r => setTimeout(r, ms));

exports.run = async () => {
  const seen = {};
  try {
    const dir = process.env.NAYA_WORK;
    const uri = n => vscode.Uri.file(path.join(dir, n));
    const marks = u => vscode.languages.getDiagnostics(u).map(d => ({ line: d.range.start.line, from: d.range.start.character, to: d.range.end.character, text: d.message, source: d.source }));
    const until = async (f, ms = 15000) => { for (const end = Date.now() + ms; Date.now() < end; await wait(100)) if (f()) return true; return false; };
    const ext = vscode.extensions.all.find(e => e.packageJSON.name === "naya-lang");
    seen.installed = !!ext && !ext.extensionPath.includes("packaging");

    const bad = await vscode.workspace.openTextDocument(uri("bad.naya"));
    await vscode.window.showTextDocument(bad);
    seen.language = bad.languageId;
    await until(() => marks(bad.uri).length);
    seen.onOpen = marks(bad.uri);
    const edit = new vscode.WorkspaceEdit();
    edit.replace(bad.uri, new vscode.Range(1, 17, 1, 20), "1");
    await vscode.workspace.applyEdit(edit); // not saved: marks follow the typing
    await until(() => !marks(bad.uri).length);
    seen.afterFix = marks(bad.uri);
    seen.unsaved = bad.isDirty;
    await bad.save();

    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(uri("uses.naya")));
    await until(() => marks(uri("part.naya")).length);
    seen.inImported = marks(uri("part.naya"));
    seen.inImporter = marks(uri("uses.naya"));

    const part = await vscode.workspace.openTextDocument(uri("part.naya"));
    await vscode.window.showTextDocument(part);
    const fix = new vscode.WorkspaceEdit();
    fix.replace(part.uri, new vscode.Range(1, 11, 1, 15), "a / 2");
    await vscode.workspace.applyEdit(fix);
    await until(() => !marks(part.uri).length);
    seen.importedAfterFix = marks(part.uri);
    await part.save();
    const uses = uri("uses.naya");
    const at = new vscode.Position(2, 14); // half, in uses.naya
    const said = h => h.flatMap(x => x.contents.map(c => c.value)).join("\n");
    seen.hoverCall = said(await vscode.commands.executeCommand("vscode.executeHoverProvider", uses, at));
    const own = await vscode.workspace.openTextDocument(uri("own.naya"));
    seen.hoverParam = said(await vscode.commands.executeCommand("vscode.executeHoverProvider", own.uri, new vscode.Position(0, 9)));
    seen.definition = (await vscode.commands.executeCommand("vscode.executeDefinitionProvider", uses, at)).map(l => [path.basename(l.uri.fsPath), l.range.start.line, l.range.start.character]);
    seen.outline = (await vscode.commands.executeCommand("vscode.executeDocumentSymbolProvider", own.uri)).map(s => s.name);

    const wide = await vscode.workspace.openTextDocument(uri("wide.naya"));
    await until(() => marks(wide.uri).length);
    seen.wide = marks(wide.uri);

    const noPlace = await vscode.workspace.openTextDocument(uri("noplace.naya")); // imports a file that is not UTF-8
    await until(() => marks(noPlace.uri).length);
    seen.noPlace = marks(noPlace.uri);

    const good = await vscode.workspace.openTextDocument(uri("good.naya"));
    seen.tokens = (await vscode.commands.executeCommand("_workbench.captureSyntaxTokens", good.uri)).map(t => [t.c, t.t]);

    const ended = new Promise(r => vscode.tasks.onDidEndTaskProcess(e => r(e.exitCode)));
    await vscode.window.showTextDocument(good);
    await vscode.commands.executeCommand("naya.run");
    seen.runExit = await Promise.race([ended, wait(60000).then(() => "timeout")]);
    seen.commands = (await vscode.commands.getCommands(true)).filter(c => c.startsWith("naya."));
    seen.pages = (await ext.exports.resultPages()).map(u => path.basename(path.dirname(u.fsPath)));
    seen.left = fs.readdirSync(dir).sort();
    seen.server = ext.exports.agentTools.provideMcpServerDefinitions().map(d => [d.label, d.command, d.args, d.cwd.fsPath]);
    const known = () => vscode.lm.tools.map(t => t.name).filter(n => /naya/i.test(n));
    vscode.commands.executeCommand("workbench.mcp.startServer", "*", { waitForLiveTools: true }).then(undefined, e => { seen.startError = String(e); });
    await until(() => known().length, 12000);
    seen.agentTools = known();
    // last: a compiler that is too old, one that is not there, and the right one again
    const conf = vscode.workspace.getConfiguration("naya");
    const right = conf.get("path");
    const use = async (p, done) => { await conf.update("path", p, vscode.ConfigurationTarget.Global); await until(done); return [...ext.exports.told]; };
    seen.old = await use(process.env.NAYA_OLD, () => ext.exports.told.size);
    seen.missing = await use("/no/such/naya", () => [...ext.exports.told].some(t => t.includes("not found")));
    await vscode.window.showTextDocument(own);
    const broken = new vscode.WorkspaceEdit();
    broken.insert(own.uri, new vscode.Position(1, 4), "nope()\n    ");
    await vscode.workspace.applyEdit(broken);
    seen.again = await use(right, () => marks(own.uri).length);
    seen.marksAgain = marks(own.uri).map(m => m.text);
  } catch (e) { seen.crash = String(e.stack || e); }
  fs.writeFileSync(process.env.NAYA_SEEN, JSON.stringify(seen, null, 1));
};
