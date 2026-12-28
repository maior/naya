// One program at a time, by the runner of the site (site/api/worker.py) in a Python that runs in the browser.
let go;
onmessage = async ({ data }) => {
  if (!data.start) return postMessage({ answer: go(data.files) });
  try {
    importScripts(data.start + "pyodide/pyodide.js");
    const engine = fetch(data.start + "engine.json").then((r) => r.json());
    const py = await loadPyodide({ indexURL: data.start + "pyodide/" });
    postMessage({ step: 1 });
    for (const [name, text] of Object.entries(await engine)) {
      py.FS.mkdirTree("/naya/" + name.slice(0, name.lastIndexOf("/")));
      py.FS.writeFile("/naya/" + name, text);
    }
    const run = py.runPython(`
import json, pathlib, sys, tempfile
sys.path.insert(0, "/naya/site/api")
import worker

def run(files):
    with tempfile.TemporaryDirectory(prefix="naya-site-") as d:
        return json.dumps(worker.answer(json.loads(files), pathlib.Path(d)), ensure_ascii=False)
run`);
    go = (files) => {
      try {
        return JSON.parse(run(JSON.stringify(files)));
      } catch (e) {
        // the browser gives a call less room than a computer does; this Python cannot be used after it
        return { lost: e instanceof RangeError || /recursion|call stack/i.test(e.message) ? "deep" : String(e) };
      }
    };
    postMessage({ ready: true });
  } catch (e) {
    postMessage({ failed: String(e) });
  }
};
