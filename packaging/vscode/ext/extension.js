// The compiler does the checking (`naya lsp`); this carries messages between it and VS Code.
const vscode = require("vscode");
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const compiler = () => vscode.workspace.getConfiguration("naya").get("path") || "naya";
const ours = doc => doc.languageId === "naya" && doc.uri.scheme === "file";
const FILES = { language: "naya", scheme: "file" };

let marks;          // the underlines
let server;         // the running compiler, or undefined
let crashes = 0;
const told = new Set(); // each problem with the compiler is said once

function tell(text) {
  if (!told.has(text)) vscode.window.showWarningMessage(text);
  told.add(text);
}

class Server {
  constructor() {
    this.waiting = new Map();
    this.next = 1;
    this.ready = false;
    this.last = "";
    this.inbox = Buffer.alloc(0);
    this.started = new Promise(done => { this.begun = done; }); // it knows the open files, or it is gone
    this.process = spawn(compiler(), ["lsp"], { stdio: "pipe" });
    this.process.on("error", e => this.ended(e));
    this.process.on("exit", () => this.ended());
    this.process.stdin.on("error", () => {}); // it went away: "exit" says so
    this.process.stderr.on("data", d => { this.last = (this.last + d).slice(-2000); });
    this.process.stdout.on("data", d => this.receive(d));
    this.ask("initialize", { processId: process.pid, rootUri: null, capabilities: {} }).then(r => {
      if (!r) return;
      this.ready = true;
      this.tell("initialized", {});
      vscode.workspace.textDocuments.filter(ours).forEach(d => this.open(d));
      this.begun();
    });
  }
  send(m) {
    const body = Buffer.from(JSON.stringify({ jsonrpc: "2.0", ...m }));
    if (this.process.stdin.writable) this.process.stdin.write(Buffer.concat([Buffer.from(`Content-Length: ${body.length}\r\n\r\n`), body]));
  }
  tell(method, params) { this.send({ method, params }); }
  ask(method, params) {
    if (this.gone) return Promise.resolve(null);
    const id = this.next++;
    this.send({ id, method, params });
    return new Promise(done => this.waiting.set(id, done));
  }
  receive(data) {
    this.inbox = Buffer.concat([this.inbox, data]);
    for (;;) {
      const head = this.inbox.indexOf("\r\n\r\n");
      if (head < 0) return;
      const size = +/content-length: *(\d+)/i.exec(this.inbox.subarray(0, head).toString())[1];
      if (this.inbox.length < head + 4 + size) return;
      const m = JSON.parse(this.inbox.subarray(head + 4, head + 4 + size).toString());
      this.inbox = this.inbox.subarray(head + 4 + size);
      if (m.method === "textDocument/publishDiagnostics") {
        marks.set(vscode.Uri.parse(m.params.uri), m.params.diagnostics.map(d => {
          const mark = new vscode.Diagnostic(range(d.range), d.message, vscode.DiagnosticSeverity.Error);
          mark.source = d.source;
          return mark;
        }));
      } else if (this.waiting.has(m.id)) {
        this.waiting.get(m.id)(m.result ?? null);
        this.waiting.delete(m.id);
      }
    }
  }
  open(doc) {
    if (this.ready) this.tell("textDocument/didOpen", { textDocument: { uri: doc.uri.toString(), languageId: "naya", version: doc.version, text: doc.getText() } });
  }
  ended(error) {
    if (this.gone) return;
    this.gone = true;
    this.begun();
    this.waiting.forEach(done => done(null));
    if (server !== this) return; // stopped on purpose
    server = undefined;
    marks.clear(); // no marks without a compiler, and the warning below says why
    if (error && error.code === "ENOENT") tell(vscode.l10n.t("The Naya compiler was not found. How to install it: https://github.com/maior/naya#readme. Is it installed? Restart VS Code, or set naya.path to the full path of the naya command."));
    else if (!this.ready && /usage: naya/.test(this.last)) tell(vscode.l10n.t("This extension needs naya-lang 0.2.0 or newer. Update it with \"pip install -U naya-lang\"."));
    else if (this.ready && ++crashes <= 3) start();
    else tell(vscode.l10n.t("The Naya compiler stopped: {0}", (error && error.message) || this.last.trim().split("\n").pop()));
  }
  stop() {
    if (server === this) server = undefined;
    this.ask("shutdown").then(() => this.tell("exit"));
    setTimeout(() => this.process.kill(), 1000).unref();
  }
}

const range = r => new vscode.Range(r.start.line, r.start.character, r.end.line, r.end.character);
const start = () => { server = new Server(); };
// a question while the compiler is still starting waits for it: VS Code does not ask again for a file that nobody changes
const ask = async (method, doc, at) => server && (await server.started, server && server.ready) ? server.ask(method, { textDocument: { uri: doc.uri.toString() }, position: at && { line: at.line, character: at.character } }) : null;

const answers = [
  vscode.languages.registerHoverProvider(FILES, { async provideHover(doc, at) {
    const r = await ask("textDocument/hover", doc, at);
    return r && new vscode.Hover(new vscode.MarkdownString(r.contents.value), range(r.range));
  } }),
  vscode.languages.registerDefinitionProvider(FILES, { async provideDefinition(doc, at) {
    const r = await ask("textDocument/definition", doc, at);
    return r && new vscode.Location(vscode.Uri.parse(r.uri), range(r.range));
  } }),
  vscode.languages.registerDocumentSymbolProvider(FILES, { async provideDocumentSymbols(doc) {
    const kinds = { 23: vscode.SymbolKind.Struct, 10: vscode.SymbolKind.Enum, 12: vscode.SymbolKind.Function };
    return (await ask("textDocument/documentSymbol", doc) || []).map(s => new vscode.DocumentSymbol(s.name, "", kinds[s.kind], range(s.range), range(s.selectionRange)));
  } }),
];

// The tools for coding agents (`naya mcp`), offered to VS Code's own agent. Editors without this API do without.
const agentTools = { provideMcpServerDefinitions() {
  const it = new vscode.McpStdioServerDefinition("Naya", compiler(), ["mcp"]);
  it.cwd = vscode.workspace.workspaceFolders?.[0]?.uri; // the agent names files from here
  return [it];
} };

async function run() {
  const doc = vscode.window.activeTextEditor?.document;
  if (!doc || doc.languageId !== "naya" || doc.uri.scheme !== "file") return;
  if (!(await doc.save()) && doc.isDirty) return;
  const file = doc.uri.fsPath;
  const out = fs.mkdtempSync(path.join(os.tmpdir(), "naya-run-"));
  const task = new vscode.Task({ type: "naya" }, vscode.TaskScope.Workspace, path.basename(file), "naya", new vscode.ProcessExecution(compiler(), ["run", file, "--out", out], { cwd: path.dirname(file) }));
  const running = await vscode.tasks.executeTask(task);
  const ended = vscode.tasks.onDidEndTask(e => {
    if (e.execution !== running) return;
    ended.dispose();
    fs.rmSync(out, { recursive: true, force: true });
  });
}

async function resultPages() {
  const pages = await vscode.workspace.findFiles("**/result.html", "**/node_modules/**");
  const age = u => fs.statSync(u.fsPath).mtimeMs;
  return pages.sort((a, b) => age(b) - age(a)); // newest first
}

async function openResult() {
  const pages = await resultPages();
  if (!pages.length) return void vscode.window.showInformationMessage(vscode.l10n.t("There is no result page (result.html) in this folder. A verifying agent writes one through naya-mcp."));
  const pick = pages.length === 1 ? { uri: pages[0] } : await vscode.window.showQuickPick(pages.map(uri => ({ label: vscode.workspace.asRelativePath(uri), uri })), { placeHolder: vscode.l10n.t("Which result? (newest first)") });
  if (pick) await vscode.env.openExternal(pick.uri);
}

exports.activate = context => {
  marks = vscode.languages.createDiagnosticCollection("naya");
  const onDisk = vscode.workspace.createFileSystemWatcher("**/*.naya");
  const reread = uri => server && server.ready && server.tell("workspace/didChangeWatchedFiles", { changes: [{ uri: uri.toString(), type: 2 }] });
  context.subscriptions.push(
    marks, onDisk, ...answers,
    onDisk.onDidChange(reread), onDisk.onDidCreate(reread), onDisk.onDidDelete(reread),
    vscode.workspace.onDidOpenTextDocument(doc => {
      if (!ours(doc)) return;
      if (server) server.open(doc); else start(); // it may have been installed since
    }),
    vscode.workspace.onDidChangeTextDocument(e => {
      if (ours(e.document) && e.contentChanges.length && server && server.ready) server.tell("textDocument/didChange", { textDocument: { uri: e.document.uri.toString(), version: e.document.version }, contentChanges: [{ text: e.document.getText() }] });
    }),
    vscode.workspace.onDidCloseTextDocument(doc => {
      if (ours(doc) && server && server.ready) server.tell("textDocument/didClose", { textDocument: { uri: doc.uri.toString() } });
    }),
    vscode.workspace.onDidChangeConfiguration(e => {
      if (!e.affectsConfiguration("naya.path")) return;
      if (server) server.stop();
      told.clear();
      start();
    }),
    ...(vscode.lm?.registerMcpServerDefinitionProvider ? [vscode.lm.registerMcpServerDefinitionProvider("naya", agentTools)] : []),
    vscode.commands.registerCommand("naya.run", run),
    vscode.commands.registerCommand("naya.openResult", openResult),
  );
  start();
  return { resultPages, told, agentTools };
};
exports.deactivate = () => server && server.stop();
