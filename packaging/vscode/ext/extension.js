// The compiler does the checking (`naya lsp`); this carries messages between it and VS Code.
const vscode = require("vscode");
const { execFile, spawn } = require("child_process");
const { createHash, randomBytes } = require("crypto");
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

// The picture beside the code (`naya panel`): the compiler finds the words and draws the page, this carries messages between the two.
let kept;           // the folder that VS Code gives this extension
let memory;         // what is remembered of this workspace
let bar;            // the agent, in the row at the bottom
let shown;          // the file whose picture this is, or undefined
let red;            // the line at which it stopped
let other;          // a server that somebody else has started, in the same row, while the picture is of something that runs

const claude = () => vscode.extensions.getExtension("anthropic.claude-code");

const place = file => path.join(kept, createHash("sha256").update(file).digest("hex").slice(0, 16)); // nothing lies next to the code

class Shown {
  constructor(file, out) {
    this.file = file;
    this.out = out;
    fs.mkdirSync(this.out, { recursive: true });
    const e = process.env, says = e.LC_ALL || e.LC_MESSAGES || e.LANG || ""; // what the terminal below goes by
    const words = says.startsWith("ko") || vscode.env.language.startsWith("ko") ? "ko_KR.UTF-8" : "en_US.UTF-8";
    this.process = spawn(compiler(), ["panel", file, "--out", this.out], { cwd: path.dirname(file), env: { ...process.env, LC_ALL: words, PYTHONUTF8: "1" }, stdio: ["pipe", "pipe", "ignore"] });
    this.first = new Promise(done => { this.begun = done; }); // its first state, or nothing from an older compiler
    this.process.on("error", () => this.begun());
    this.process.on("exit", () => this.begun());
    this.process.stdin.on("error", () => {});
    let inbox = "";
    this.process.stdout.setEncoding("utf8");
    this.process.stdout.on("data", d => {
      const lines = (inbox + d).split("\n");
      inbox = lines.pop();
      for (const line of lines) this.receive(JSON.parse(line));
    });
  }
  tell(m) { if (this.process.stdin.writable) this.process.stdin.write(JSON.stringify(m) + "\n"); }
  receive(m) {
    if (m.page) this.page = m.page;
    if (!m.state || shown !== this) return;
    this.state = m.state;
    this.begun(m.state);
    this.draw();
    bar.text = `$(pulse) ${m.state.foot}`;
    bar.tooltip = m.state.title;
    bar.backgroundColor = m.state.tone === "bad" ? new vscode.ThemeColor("statusBarItem.errorBackground") : undefined;
    bar.show();
    this.paint();
  }
  where(name) { return path.resolve(path.dirname(this.file), name === path.basename(this.file) ? this.file : name); }
  paint() {
    for (const e of vscode.window.visibleTextEditors) {
      const s = this.state;
      const here = s && s.stop && s.line && e.document.uri.fsPath === this.where(s.file) && s.line <= e.document.lineCount;
      e.setDecorations(red, here ? [e.document.lineAt(s.line - 1).range] : []);
    }
  }
  open() {
    if (this.panel || !this.page) return;
    this.panel = vscode.window.createWebviewPanel("naya.picture", path.basename(this.file), { viewColumn: vscode.ViewColumn.Beside, preserveFocus: true }, { enableScripts: true, retainContextWhenHidden: true, localResourceRoots: [] });
    this.panel.onDidDispose(() => {
      this.panel = undefined;
      if (!this.gone) memory.update("closed", true); // a person closed it: it stays closed until it is asked for
    });
    this.panel.webview.onDidReceiveMessage(m => this.hear(m));
    this.panel.webview.html = this.page.replaceAll("nonce-naya", "nonce-" + (this.nonce = randomBytes(16).toString("hex"))).replace('nonce="naya"', `nonce="${this.nonce}"`);
  }
  async hear(m) {
    if (m.ready) this.draw();
    else if (m.go) {
      const doc = await vscode.workspace.openTextDocument(this.where(m.go.file));
      const at = new vscode.Position(Math.min(m.go.line, doc.lineCount) - 1, 0);
      await vscode.window.showTextDocument(doc, { viewColumn: vscode.ViewColumn.One, selection: new vscode.Range(at, at) });
    } else if (m.do === "open") {
      if (/^http:\/\/127\.0\.0\.1:\d+$/.test(m.url)) await vscode.env.openExternal(vscode.Uri.parse(m.url));
    } else if (m.do === "why" || m.do === "keep") this.tell({ do: m.do, n: m.n });
    else if (m.give) await this.give();
    else if (m.act) this.tell({ act: m.act, key: m.key, option: m.option }); // a button for a server that runs
  }
  draw() {
    this.panel?.webview.postMessage({ state: this.state, claude: !!claude() });
  }
  // The chosen answer goes to the coding AI. Claude Code writes the words into its box, and a person sends them.
  async give() {
    const words = this.state?.ops?.give?.request;
    if (!words) return;
    if (claude()) await vscode.env.openExternal(vscode.Uri.from({ scheme: vscode.env.uriScheme, authority: "anthropic.claude-code", path: "/open", query: `prompt=${encodeURIComponent(words)}` }));
    else {
      await vscode.env.clipboard.writeText(words);
      vscode.window.showInformationMessage(vscode.l10n.t("The request is copied. Paste it into the AI that writes your code."));
    }
    this.tell({ act: "give" });
  }
  end() {
    this.gone = true;
    this.process.stdin.end();
    this.panel?.dispose();
    if (shown === this) shown = undefined;
    bar.hide();
  }
}

async function show(file, out = place(file)) {
  if (shown?.file !== file || shown.out !== out || shown.process.exitCode !== null) {
    shown?.end();
    shown = new Shown(file, out);
  }
  return shown.first;
}

// A server that a coding AI, a terminal or a script has started: `naya run` leaves a note in the folder of its record. Whether one runs, and
// of which file, is for the compiler to say. An older one says nothing, and nothing happens.
// While it is made, each command leaves a line in out/making, and so do the tools of a coding AI.
const NOTES = "**/events*.jsonl.page", MAKING = "**/out/making/*.jsonl";
let looking = Promise.resolve();
let heard = new Set(), soon;

function noted(uri) {
  heard.add(uri.fsPath);
  clearTimeout(soon);
  soon = setTimeout(() => { look([...heard]); heard = new Set(); }, 200); // it is made first, and then written
}

function look(notes, asked = false) {
  if (!notes.length) return looking;
  return looking = looking.then(async () => {
    const said = await new Promise(done => execFile(compiler(), ["panel", "--found", ...notes], { encoding: "utf8", timeout: 20000, env: { ...process.env, PYTHONUTF8: "1" } }, (e, out) => done(e ? "" : out)));
    const it = said.split("\n").filter(Boolean).map(ln => JSON.parse(ln)).pop();
    if (it) await meet(it, asked); else if (asked) other.hide();
  }).catch(() => {});
}

async function meet(it, asked) {
  const made = it.record.endsWith(".jsonl") && path.basename(path.dirname(it.record)) === "making";
  const same = shown?.file === it.file && (made || shown.outside || shown.out === it.out);
  if (!asked && !same && shown?.state?.running && shown.process.exitCode === null) { // what is looked at stays
    other.text = `$(pulse) ${path.basename(it.file)}`;
    other.tooltip = made ? vscode.l10n.t("This program is being made outside this window. Click to see it.") : vscode.l10n.t("This server was started outside this window. Click to see it.");
    other.command = { command: "naya.other", title: "", arguments: [made ? it.record : it.record + ".page"] };
    other.show();
    return;
  }
  other.hide();
  if (asked) await memory.update("closed", false);
  if (!(await show(it.file, same ? shown.out : it.out))) return;
  if (!same) shown.outside = true;
  shown.tell({ found: it.record });
  if (!memory.get("closed")) shown.open();
}

async function picture() {
  const doc = vscode.window.activeTextEditor?.document;
  const file = doc && ours(doc) ? doc.uri.fsPath : shown?.file;
  if (!file) return;
  await memory.update("closed", false);
  if (await show(file, file === shown?.file ? shown.out : undefined)) shown.open();
  else tooOld();
}

const tooOld = () => tell(vscode.l10n.t("The picture beside the code needs a newer naya-lang. Update it with \"pip install -U naya-lang\"."));

async function run() {
  const doc = vscode.window.activeTextEditor?.document;
  if (!doc || doc.languageId !== "naya" || doc.uri.scheme !== "file") return;
  if (!(await doc.save()) && doc.isDirty) return;
  const file = doc.uri.fsPath;
  const state = await show(file);
  const mine = shown;
  if (state && !memory.get("closed")) mine.open();
  else if (!state) tooOld();
  const words = state ? [...state.words] : ["run", file, "--out", mine.out];
  // without a folder VS Code says that a program outside the home folder has ended, and starts it all the same: the compiler goes there itself
  const at = !vscode.workspace.workspaceFolders?.length && state?.at;
  if (at) words.push("--at", at);
  const task = new vscode.Task({ type: "naya" }, vscode.TaskScope.Workspace, path.basename(file), "naya", new vscode.ProcessExecution(compiler(), words, { cwd: at ? os.homedir() : path.dirname(file), env: { NAYA_MAKING: "off" } })); // this picture is told by itself
  mine.tell({ began: true });
  const listening = [];
  const over = code => {
    listening.splice(0).forEach(x => x.dispose());
    fs.rmSync(path.join(mine.out, "build"), { recursive: true, force: true }); // the record stays, what was built does not
    mine.tell({ ended: code });
  };
  let running;
  // listened for before it starts: a program that ends at once would be missed
  listening.push(vscode.tasks.onDidEndTaskProcess(e => { if (running ? e.execution === running : e.execution.task.name === task.name) over(e.exitCode ?? 1); }));
  running = await vscode.tasks.executeTask(task);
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
  kept = path.join((context.storageUri || context.globalStorageUri).fsPath, "runs");
  memory = context.workspaceState;
  bar = vscode.window.createStatusBarItem("naya.agent", vscode.StatusBarAlignment.Left, 50);
  bar.name = "Naya";
  bar.command = "naya.picture";
  red = vscode.window.createTextEditorDecorationType({ isWholeLine: true, backgroundColor: new vscode.ThemeColor("diffEditor.removedLineBackground"), overviewRulerColor: new vscode.ThemeColor("editorError.foreground") });
  other = vscode.window.createStatusBarItem("naya.other", vscode.StatusBarAlignment.Left, 49);
  other.name = "Naya: another server";
  const onDisk = vscode.workspace.createFileSystemWatcher("**/*.naya");
  const notes = vscode.workspace.createFileSystemWatcher(NOTES), making = vscode.workspace.createFileSystemWatcher(MAKING);
  const reread = uri => server && server.ready && server.tell("workspace/didChangeWatchedFiles", { changes: [{ uri: uri.toString(), type: 2 }] });
  context.subscriptions.push(
    marks, onDisk, ...answers, bar, other, red, notes, making, making.onDidCreate(noted), making.onDidChange(noted), notes.onDidCreate(noted), notes.onDidChange(noted), notes.onDidDelete(uri => { if (other.command?.arguments[0] === uri.fsPath) other.hide(); }), { dispose: () => shown?.end() },
    vscode.window.onDidChangeVisibleTextEditors(() => shown?.paint()),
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
      shown?.end(); // its picture came from the compiler that was set before
      told.clear();
      if (vscode.workspace.textDocuments.some(ours)) start();
    }),
    ...(vscode.lm?.registerMcpServerDefinitionProvider ? [vscode.lm.registerMcpServerDefinitionProvider("naya", agentTools)] : []),
    vscode.commands.registerCommand("naya.run", run),
    vscode.commands.registerCommand("naya.picture", picture),
    vscode.commands.registerCommand("naya.openResult", openResult),
    vscode.commands.registerCommand("naya.other", note => look([note], true)),
  );
  if (vscode.workspace.textDocuments.some(ours)) start(); // nobody pays for a compiler who has no Naya open
  vscode.workspace.findFiles(NOTES, "**/node_modules/**").then(them => look(them.map(u => u.fsPath))); // those that were here before
  return { resultPages, told, agentTools, shown: () => shown && { state: shown.state, open: !!shown.panel, bar: bar.text, out: shown.out, other: other.text } };
};
exports.deactivate = () => server && server.stop();
