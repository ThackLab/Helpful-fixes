"""A small web page that runs on your own computer (http://127.0.0.1:8765).

Nothing is uploaded to the internet except, when weld reading is switched on,
images of the drawing pages sent to Claude to read the weld symbols.
"""

from __future__ import annotations

import html
import json
import re
import threading
import traceback
import uuid
import webbrowser
from datetime import datetime
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

from .pipeline import Options, process
from .to_pdf import CAD_EXT, SUPPORTED, ConversionError, convert_to_pdf

HOST, PORT = "127.0.0.1", 8765
MAX_UPLOAD = 300 * 1024 * 1024
OUT_ROOT = Path.home() / "Drawing Checker"

JOBS: dict[str, dict] = {}

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Drawing Checker</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body{font-family:system-ui,sans-serif;max-width:760px;margin:24px auto;padding:0 16px;color:#222}
 h1{margin-bottom:4px} .sub{color:#555;margin-top:0}
 .card{border:1px solid #ccc;border-radius:8px;padding:16px;margin:16px 0}
 #drop{border:2px dashed #888;border-radius:8px;padding:28px;text-align:center;cursor:pointer;background:#fafafa}
 #drop.over{background:#e8f0ff;border-color:#2a6be0}
 label{display:block;margin:8px 0} select,input[type=password]{padding:4px;font-size:14px}
 button{font-size:16px;padding:8px 18px;margin:8px 8px 0 0;cursor:pointer}
 #log{white-space:pre-wrap;background:#f4f4f4;padding:10px;border-radius:6px;min-height:20px}
 .ok{color:#0a7a2a;font-weight:bold}.bad{color:#c00000;font-weight:bold}
 .small{font-size:13px;color:#555} a.dl{display:inline-block;margin:6px 12px 6px 0;font-weight:bold}
</style></head><body>
<h1>Drawing Checker</h1>
<p class="sub">Converts imperial to metric and explains weld symbols. Your drawing is never changed: the results are a marked-up copy and a report.</p>

<div class="card">
 <div id="drop">Drop a drawing here, or click to choose<br><span class="small">PDF, or an image / Word / Excel file to convert first</span>
  <div id="fname" style="margin-top:8px;font-weight:bold"></div></div>
 <input type="file" id="file" style="display:none">

 <label><input type="checkbox" id="units" checked> Convert imperial measurements to metric</label>
 <label><input type="checkbox" id="welds" checked> Read and explain weld symbols (uses AI, needs an API key)</label>
 <label>Weld symbol standard:
  <select id="standard">
   <option value="auto">Work it out from each symbol</option>
   <option value="aws">AWS A2.4 / AS 1101.3 (symbol below line = arrow side)</option>
   <option value="iso">ISO 2553 / AS/NZS ISO 2553 (dashed line)</option>
  </select></label>
 <label>Weld notes written for:
  <select id="detail">
   <option value="trade">Tradespeople (short and exact)</option>
   <option value="explain">Apprentices (explained)</option>
  </select></label>
 <label>Anthropic API key <span class="small">(only if not already set up on this computer; used for this run, not saved)</span><br>
  <input type="password" id="key" size="50" autocomplete="off"></label>

 <button id="go">Check drawing</button>
 <button id="conv">Convert to PDF only</button>
</div>

<div class="card"><b>Progress</b><div id="log">Waiting for a drawing.</div><div id="links"></div></div>

<p class="small">Results are saved in: __OUT__<br>
Weld explanations are an AI reading and must be checked by a qualified person. The drawing is the authority.</p>

<script>
const drop=document.getElementById('drop'), file=document.getElementById('file');
let chosen=null;
drop.onclick=()=>file.click();
file.onchange=()=>pick(file.files[0]);
drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')};
drop.ondragleave=()=>drop.classList.remove('over');
drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');pick(e.dataTransfer.files[0])};
function pick(f){chosen=f;document.getElementById('fname').textContent=f?f.name:''}
async function send(path){
  if(!chosen){alert('Choose a drawing first');return}
  const fd=new FormData();
  fd.append('file',chosen);
  for(const id of ['standard','detail','key']) fd.append(id,document.getElementById(id).value);
  fd.append('units',document.getElementById('units').checked?'1':'0');
  fd.append('welds',document.getElementById('welds').checked?'1':'0');
  document.getElementById('log').textContent='Uploading...';
  document.getElementById('links').innerHTML='';
  const r=await fetch(path,{method:'POST',body:fd});
  const j=await r.json();
  if(j.error){document.getElementById('log').innerHTML='<span class="bad">'+j.error+'</span>';return}
  poll(j.job);
}
async function poll(id){
  const r=await fetch('/status/'+id); const j=await r.json();
  document.getElementById('log').innerHTML=j.log;
  document.getElementById('links').innerHTML=j.links||'';
  if(!j.done) setTimeout(()=>poll(id),1500);
}
document.getElementById('go').onclick=()=>send('/check');
document.getElementById('conv').onclick=()=>send('/convert');
</script></body></html>"""


def _safe_name(name: str) -> str:
    name = Path(name or "drawing").name
    name = re.sub(r"[^\w.\- ()]+", "_", name).strip() or "drawing"
    return name[:150]


def _job_dir(name: str) -> Path:
    d = OUT_ROOT / f"{datetime.now():%Y-%m-%d %H%M%S} {Path(name).stem}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _link(job_id: str, path: Path, label: str) -> str:
    return f'<a class="dl" href="/file/{job_id}/{quote(path.name)}" target="_blank">{html.escape(label)}</a>'


def _friendly(exc: Exception) -> str:
    text = str(exc)
    name = type(exc).__name__
    if name == "AuthenticationError" or "authentication" in text.lower() or "api_key" in text.lower():
        return ("No working Anthropic API key. Paste one into the API key box, or set it up on this computer "
                "(see README). You can also untick 'Read and explain weld symbols' to just convert units.")
    if name in ("APIConnectionError", "APITimeoutError"):
        return "Could not reach the AI service. Check the internet connection and try again."
    if name == "RateLimitError":
        return "The AI service is busy or your account limit was reached. Wait a minute and try again."
    return f"{name}: {text}"


def _run_check(job_id: str, src: Path, form: dict) -> None:
    job = JOBS[job_id]

    def say(msg: str) -> None:
        job["log"].append(msg)

    try:
        opts = Options(
            read_welds=form.get("welds") == "1",
            convert_units=form.get("units") == "1",
            standard=form.get("standard", "auto"),
            detail=form.get("detail", "trade"),
            api_key=(form.get("key") or "").strip() or None,
        )
        res = process(src, src.parent, opts, progress=say)
        integ = res.integrity
        say("")
        say(("<span class='ok'>Drawing verified unchanged.</span>" if integ.ok
             else "<span class='bad'>Drawing NOT verified unchanged: use the original. See report.</span>"))
        n_conv = sum(1 for c in res.conversions if not c.nominal)
        say(f"{n_conv} measurements converted.")
        if res.welds is not None:
            check = sum(1 for w in res.welds if w.needs_check)
            say(f"{len(res.welds)} weld symbols read, {check} need checking.")
        for w in res.warnings:
            say("Note: " + html.escape(w))
        links = [_link(job_id, res.marked_pdf, "Open marked-up drawing"), _link(job_id, res.report_pdf, "Open report")]
        if res.converted_from:
            links.append(_link(job_id, res.source_pdf, "Converted PDF"))
        job["links"] = "".join(links)
    except Exception as exc:  # noqa: BLE001 - shown to the user
        traceback.print_exc()
        say(f"<span class='bad'>{html.escape(_friendly(exc))}</span>")
    finally:
        job["done"] = True


def _run_convert(job_id: str, src: Path, form: dict) -> None:
    job = JOBS[job_id]
    try:
        if src.suffix.lower() == ".pdf":
            job["log"].append("That file is already a PDF.")
            return
        job["log"].append(f"Converting {html.escape(src.name)} to PDF...")
        pdf = convert_to_pdf(src, src.parent)
        job["log"].append("<span class='ok'>Done.</span> Compare it against the original before relying on it.")
        job["links"] = _link(job_id, pdf, "Open PDF")
    except ConversionError as exc:
        job["log"].append(f"<span class='bad'>{html.escape(str(exc))}</span>")
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        job["log"].append(f"<span class='bad'>{html.escape(_friendly(exc))}</span>")
    finally:
        job["done"] = True


class Handler(BaseHTTPRequestHandler):
    server_version = "DrawingChecker"

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj: dict, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self):
        if self.path == "/":
            page = PAGE.replace("__OUT__", html.escape(str(OUT_ROOT)))
            return self._send(200, page.encode(), "text/html; charset=utf-8")
        m = re.fullmatch(r"/status/([0-9a-f]{32})", self.path)
        if m and m.group(1) in JOBS:
            j = JOBS[m.group(1)]
            return self._json({"log": "<br>".join(j["log"]), "links": j.get("links", ""), "done": j["done"]})
        m = re.fullmatch(r"/file/([0-9a-f]{32})/(.+)", self.path)
        if m and m.group(1) in JOBS:
            folder = JOBS[m.group(1)]["dir"]
            target = (folder / unquote(m.group(2))).resolve()
            if target.parent == folder.resolve() and target.is_file() and target.suffix.lower() == ".pdf":
                return self._send(200, target.read_bytes(), "application/pdf",
                                  {"Content-Disposition": f"inline; filename*=UTF-8''{quote(target.name)}"})
        self._send(404, b"Not found", "text/plain")

    def do_POST(self):
        if self.path not in ("/check", "/convert"):
            return self._send(404, b"Not found", "text/plain")
        # only accept requests from this page, not from other web sites
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://{HOST}:{PORT}", f"http://localhost:{PORT}"):
            return self._json({"error": "Request refused."}, 403)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_UPLOAD:
            return self._json({"error": "File missing or too big (300 MB max)."}, 400)
        body = self.rfile.read(length)
        msg = BytesParser(policy=email_policy).parsebytes(
            b"Content-Type: " + self.headers.get("Content-Type", "").encode() + b"\r\n\r\n" + body)
        form, upload = {}, None
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if name == "file":
                upload = (part.get_filename(), part.get_payload(decode=True) or b"")
            elif name:
                form[name] = part.get_content().strip() if part.get_content_maintype() == "text" else ""
        if not upload or not upload[1]:
            return self._json({"error": "No file received."}, 400)
        fname = _safe_name(upload[0])
        ext = Path(fname).suffix.lower()
        if ext not in SUPPORTED and ext not in CAD_EXT:
            return self._json({"error": f"Can't open {ext or 'that'} files. Use a PDF, image, Word or Excel file."}, 400)
        folder = _job_dir(fname)
        src = folder / fname
        src.write_bytes(upload[1])
        job_id = uuid.uuid4().hex
        JOBS[job_id] = {"log": [f"Received {html.escape(fname)}"], "done": False, "dir": folder}
        target = _run_check if self.path == "/check" else _run_convert
        threading.Thread(target=target, args=(job_id, src, form), daemon=True).start()
        self._json({"job": job_id})


def serve(open_browser: bool = True) -> None:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}/"
    print(f"Drawing Checker is running at {url}")
    print("Leave this window open while you use it. Close it (or press Ctrl+C) to stop.")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
