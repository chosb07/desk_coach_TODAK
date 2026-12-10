"""폰으로 보는 웹 대시보드. 표준 라이브러리만 사용 (같은 WiFi에서 http://<보드IP>:8000)."""
import json
import os
import threading
from urllib.parse import unquote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Desk Coach</title>
<style>
body{font-family:sans-serif;margin:0;padding:16px;background:#111;color:#eee}
.card{background:#1c1c1c;border-radius:12px;padding:14px;margin-bottom:12px}
#state{font-size:30px;font-weight:600}.sub{color:#999;margin-top:4px}
.row{display:flex;justify-content:space-between;margin:6px 0}
button{padding:10px 14px;border-radius:8px;border:0;background:#2d6cdf;color:#fff;margin-right:8px;font-size:15px}
canvas{width:100%;height:36px;background:#000;border-radius:6px}
</style></head><body>
<div class="card"><div id="state">-</div><div class="sub" id="pomo"></div></div>
<div class="card">
<div class="row"><span>자세 점수</span><b id="score">-</b></div>
<div class="row"><span>바른 자세</span><span id="good">-</span></div>
<div class="row"><span>구부정</span><span id="slouch">-</span></div>
<div class="row"><span>심각한 구부정</span><span id="severe_events">-</span></div>
<div class="row"><span>폰 경고</span><span id="phone_events">-</span></div>
<div class="row"><span>졸음 감지</span><span id="drowsy">-</span></div>
<div class="row"><span>자리 비움</span><span id="away">-</span></div>
<div class="row"><span>완료한 포모도로</span><span id="done">-</span></div></div>
<div class="card"><div class="sub">최근 30분</div><canvas id="tl" width="600" height="36"></canvas></div>
<div class="card" id="stcard" style="display:none"><div class="sub">스트레칭 시간</div>
<div id="sttitle" style="font-size:20px;font-weight:600;margin:6px 0"></div>
<video id="stvideo" playsinline muted controls style="width:100%;border-radius:8px;display:none"></video>
<div id="sttext" class="sub"></div><div id="sttime" class="sub"></div>
<div class="sub" style="margin:8px 0">가벼운 일반 스트레칭입니다. 통증이 있으면 즉시 중단하세요.</div>
<button onclick="post('/api/stretch/skip')">건너뛰기</button></div>
<div class="card"><div class="row"><span>스트레칭 이행률</span><b id="adh">-</b></div></div>
<div class="card"><button onclick="post('/api/stretch')">스트레칭 시작</button>
<button onclick="post('/api/calibrate')">자세 보정</button>
<button onclick="post('/api/pomodoro')">시작/일시정지</button></div>
<script>
const N=["바른 자세","구부정","졸음","자리 비움","휴식","보정 중","심각한 구부정","폰 들어올림","스트레칭"];
const COL=["#3b82f6","#f59e0b","#ef4444","#6b7280","#22c55e","#e5e7eb","#d946ef","#a855f7","#14b8a6"];
const mmss=s=>Math.floor(s/60)+":"+String(s%60).padStart(2,"0");
const sec=s=>s>=60?Math.floor(s/60)+"분 "+(s%60)+"초":s+"초";
async function post(u){await fetch(u,{method:"POST"});}
async function tick(){
 try{
  const d=await (await fetch("/api/status")).json(), s=d.status;
  if(!s||s.state===undefined)return;
  document.getElementById("state").textContent=s.calibrating?N[5]:N[s.state];
  document.getElementById("pomo").textContent=(s.phase==="focus"?"집중 ":"휴식 ")+mmss(s.remaining)+(s.running?"":" (일시정지)");
  document.getElementById("score").textContent=s.score+"점";
  for(const k of ["good","slouch","drowsy","away"])document.getElementById(k).textContent=sec(s[k]);
  document.getElementById("done").textContent=s.done+"회";
  document.getElementById("severe_events").textContent=s.severe_events+"회";
  document.getElementById("phone_events").textContent=s.phone_events+"회";
  const st=s.stretch,card=document.getElementById("stcard"),v=document.getElementById("stvideo");
  if(st&&st.active){
   card.style.display="block";
   document.getElementById("sttitle").textContent=st.title+"  ("+(st.idx+1)+"/"+st.total+")";
   document.getElementById("sttext").textContent=st.text;
   document.getElementById("sttime").textContent="남은 시간 "+mmss(Math.max(0,Math.round(st.sec-st.elapsed)));
   if(st.has_video){v.style.display="block";const src="/media/"+st.file;if(!v.src.endsWith(src)){v.src=src;v.play().catch(()=>{});}}
   else{v.style.display="none";}
  }else{card.style.display="none";if(!v.paused)v.pause();v.removeAttribute("src");}
  document.getElementById("adh").textContent=(st&&st.adherence!==null&&st.adherence!==undefined)?st.adherence+"% ("+st.completed+"/"+st.offered+"회)":"-";
  const c=document.getElementById("tl"),g=c.getContext("2d");g.clearRect(0,0,c.width,c.height);
  const h=d.history,w=c.width/360;
  h.forEach((p,i)=>{g.fillStyle=COL[p[1]];g.fillRect((360-h.length+i)*w,0,w+1,c.height);});
 }catch(e){}
}
setInterval(tick,1000);tick();
</script></body></html>"""


class Shared:
    def __init__(self):
        self.lock = threading.Lock()
        self.status = {}
        self.history = []       # [epoch, state] 5초 간격, 최근 30분
        self.callbacks = {}     # "calibrate", "pomodoro"

    def set_status(self, s):
        with self.lock:
            self.status = s

    def add_history(self, t, state):
        with self.lock:
            self.history.append([t, state])
            del self.history[:-360]

    def snapshot(self):
        with self.lock:
            return {"status": dict(self.status), "history": list(self.history)}


def start(shared: Shared, port: int, media_dir: str = "media"):
    class Handler(BaseHTTPRequestHandler):
        def _serve_media(self):
            """영상 파일 전송. 아이폰/사파리는 Range 요청(부분 전송)을 지원해야 재생되므로 직접 구현."""
            name = unquote(self.path[len("/media/"):].split("?")[0])
            if name != os.path.basename(name) or not name.lower().endswith((".mp4", ".webm")):
                return self._send(404, "not found", "text/plain")
            fp = os.path.join(media_dir, name)
            if not os.path.isfile(fp):
                return self._send(404, "not found", "text/plain")
            size = os.path.getsize(fp)
            start, end, status = 0, size - 1, 200
            rng = self.headers.get("Range", "")
            if rng.startswith("bytes="):
                a, _, b = rng[6:].partition("-")
                try:
                    if a:
                        start = int(a)
                        end = int(b) if b else size - 1
                    elif b:
                        start = max(0, size - int(b))
                except ValueError:
                    pass
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                end = min(end, size - 1)
                status = 206
            length = end - start + 1
            self.send_response(status)
            self.send_header("Content-Type", "video/webm" if name.lower().endswith(".webm") else "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                with open(fp, "rb") as fh:
                    fh.seek(start)
                    left = length
                    while left > 0:
                        chunk = fh.read(min(65536, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _send(self, code, body, ctype):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/api/status":
                self._send(200, json.dumps(shared.snapshot()), "application/json")
            elif self.path.startswith("/media/"):
                self._serve_media()
            elif self.path in ("/", "/index.html"):
                self._send(200, PAGE, "text/html; charset=utf-8")
            else:
                self._send(404, "not found", "text/plain")

        def do_POST(self):
            name = {"/api/calibrate": "calibrate", "/api/pomodoro": "pomodoro", "/api/stretch": "stretch",
                    "/api/stretch/skip": "stretch_skip"}.get(self.path)
            cb = shared.callbacks.get(name) if name else None
            if cb:
                cb()
                self._send(200, '{"ok":true}', "application/json")
            else:
                self._send(404, "not found", "text/plain")

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
