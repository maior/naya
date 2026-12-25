// Runs inside a real VS Code, over many programs. test_vscode_wide.py wrote the plan and judges what is written down here.
const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const wait = ms => new Promise(r => setTimeout(r, ms));

exports.run = async () => {
  const plan = JSON.parse(fs.readFileSync(process.env.NAYA_PLAN, "utf8")), out = { files: {} };
  const marks = u => vscode.languages.getDiagnostics(u).map(d => ({ line: d.range.start.line, from: d.range.start.character, to: d.range.end.character, text: d.message }));
  const until = async (f, ms = 8000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (f()) return Date.now() - t0; await wait(5); } return null; };
  const said = h => h.flatMap(x => x.contents.map(c => c.value)).join("\n");
  const spot = (doc, line, col) => new vscode.Position(line, [...doc.lineAt(line).text].slice(0, col).join("").length); // the plan counts characters, VS Code UTF-16 units
  try {
    for (const p of plan) {
      const uri = vscode.Uri.file(p.file), doc = await vscode.workspace.openTextDocument(uri), seen = out.files[p.name] = { faults: [], defs: [], hovers: [], wrong: [] };
      await vscode.window.showTextDocument(doc);
      // asking for the outline waits for the check: after it the marks are those of this text
      seen.outline = (await vscode.commands.executeCommand("vscode.executeDocumentSymbolProvider", uri) || []).map(s => [s.name, s.selectionRange.start.line]);
      await wait(30);
      seen.marks = marks(uri);
      for (const [line, col, word] of p.words) {
        const at = spot(doc, line, col), t0 = Date.now(), h = said(await vscode.commands.executeCommand("vscode.executeHoverProvider", uri, at));
        seen.hovers.push([word, h.includes("```naya"), Date.now() - t0]);
        for (const d of await vscode.commands.executeCommand("vscode.executeDefinitionProvider", uri, at)) {
          const there = (await vscode.workspace.openTextDocument(d.uri)).getText(d.range);
          if (there !== word && !(d.range.start.line === 0 && d.range.start.character === 0 && doc.lineAt(line).text.startsWith("import "))) seen.wrong.push([line, word, there]);
        }
      }
      for (const [line, col, word] of p.calls) {
        const at = spot(doc, line, col);
        seen.defs.push([line, word, (await vscode.commands.executeCommand("vscode.executeDefinitionProvider", uri, at)).map(d => [path.basename(d.uri.fsPath), d.range.start.line]), said(await vscode.commands.executeCommand("vscode.executeHoverProvider", uri, at))]);
      }
      for (const f of p.faults) {
        const was = doc.getText(), edit = new vscode.WorkspaceEdit();
        edit.replace(uri, new vscode.Range(spot(doc, f.line, f.from), spot(doc, f.line, f.to)), f.put);
        await vscode.workspace.applyEdit(edit);
        const shown = await until(() => marks(uri).length), got = marks(uri);
        const back = new vscode.WorkspaceEdit();
        back.replace(uri, new vscode.Range(0, 0, doc.lineCount, 0), was);
        await vscode.workspace.applyEdit(back);
        seen.faults.push({ kind: f.kind, line: f.line, shown, got, gone: await until(() => !marks(uri).length) });
      }
      await vscode.commands.executeCommand("workbench.action.revertAndCloseActiveEditor");
    }
    // typed quickly, key by key, into the longest program
    const p = plan.reduce((a, b) => b.lines > a.lines ? b : a), doc = await vscode.workspace.openTextDocument(vscode.Uri.file(p.file)), ed = await vscode.window.showTextDocument(doc);
    const text = "\n\nfn typed(xs: List<Int>) -> Int {\n    var n = 0\n    for x in xs {\n        n = n + x\n    }\n    return n + nowhere\n}";
    ed.selection = new vscode.Selection(doc.lineCount, 0, doc.lineCount, 0);
    const t0 = Date.now();
    for (const c of text) await ed.edit(b => b.insert(doc.lineAt(doc.lineCount - 1).range.end, c), { undoStopBefore: false, undoStopAfter: false });
    out.typing = { keys: text.length, ms: Date.now() - t0, settled: await until(() => marks(doc.uri).some(m => m.text.includes("nowhere"))), marks: marks(doc.uri), lines: p.lines };
  } catch (e) { out.crash = String(e.stack || e); }
  fs.writeFileSync(process.env.NAYA_SEEN, JSON.stringify(out));
};
