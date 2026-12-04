# -*- coding: utf-8 -*-
"""트엠 노트북 목소리 — 무료. 12/04 실장님: 노트북에서도 좌우 나눠 듣기를 공짜로.

왜 필요한가
  브라우저 내장 목소리(speechSynthesis)는 브라우저가 곧장 스피커로 내보내 트엠이 그 소리를 못 만진다
  → 좌우를 못 나눈다. OpenAI 목소리는 소리 데이터(24kHz 16bit 모노 PCM)를 받아 트엠이 직접 좌·우에
  싣는다. 이 프로그램은 그 OpenAI 와 똑같은 모양의 소리를 노트북 안에서 공짜로 만들어 준다.

어떻게 만드나
  1) 마이크로소프트 신경망 목소리(edge-tts, 무료·열쇠 없음). 한국어 SunHi · 베트남어 HoaiMy · 영어 Ava.
     글이 마이크로소프트로 건너간다 — 브라우저 내장 목소리가 베트남어에 쓰던 「Online」 목소리와 같은 길.
  2) 인터넷이 안 되면 한국어·영어만 윈도우 내장(SAPI, Heami/Zira)로. 베트남어는 내장 목소리가 없다.

주소  http://127.0.0.1:5080/tts   POST {"text","lang":"ko-KR|vi-VN|en-US","rate":1.2}  → audio/L16 24000 모노
      http://127.0.0.1:5080/ping  → ok
트엠 페이지(https://thomas-han85.github.io)만 받는다. 이 노트북 밖에서는 안 열린다(127.0.0.1).
켜기: tools/local_tts_start.bat (디버그 엣지 bat 가 함께 띄운다).
"""
import asyncio, io, json, os, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import numpy as np, av

PORT = 5080
ORIGINS = {"https://thomas-han85.github.io", "http://localhost:8000", "http://127.0.0.1:8000"}
VOICES = {"ko": "ko-KR-SunHiNeural", "vi": "vi-VN-HoaiMyNeural", "en": "en-US-AvaNeural"}
SAPI = {"ko": "Heami", "en": "Zira"}
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "local_tts.log")

def log(*a):
    try:
        with open(LOG, "a", encoding="utf-8") as f: f.write(time.strftime("%m-%d %H:%M:%S ") + " ".join(map(str, a)) + "\n")
    except Exception: pass

def to_pcm24k(data_or_path):
    """아무 소리(mp3·wav)나 24kHz 16bit 모노 PCM 바이트로."""
    src = io.BytesIO(data_or_path) if isinstance(data_or_path, (bytes, bytearray)) else data_or_path
    c = av.open(src); rs = av.AudioResampler(format="s16", layout="mono", rate=24000); out = []
    for fr in c.decode(audio=0):
        for o in rs.resample(fr): out.append(o.to_ndarray().reshape(-1))
    for o in rs.resample(None): out.append(o.to_ndarray().reshape(-1))
    c.close()
    return np.concatenate(out).astype("<i2").tobytes() if out else b""

def edge(text, lang, rate):
    import edge_tts
    pct = int(round((rate - 1) * 100)); r = ("+%d%%" % pct) if pct >= 0 else ("%d%%" % pct)
    async def go():
        buf = bytearray()
        async for ch in edge_tts.Communicate(text, VOICES[lang], rate=r).stream():
            if ch["type"] == "audio": buf += ch["data"]
        return bytes(buf)
    mp3 = asyncio.run(asyncio.wait_for(go(), 15))
    if not mp3: raise RuntimeError("빈 소리")
    return to_pcm24k(mp3)

def sapi(text, lang, rate):
    import pythoncom, win32com.client
    pythoncom.CoInitialize()
    try:
        v = win32com.client.Dispatch("SAPI.SpVoice")
        for t in v.GetVoices():
            if SAPI[lang] in t.GetDescription(): v.Voice = t; break
        v.Rate = max(-10, min(10, int(round((rate - 1) * 10))))
        fd, path = tempfile.mkstemp(suffix=".wav"); os.close(fd)
        fs = win32com.client.Dispatch("SAPI.SpFileStream"); fs.Open(path, 3)
        v.AudioOutputStream = fs; v.Speak(text); fs.Close()
        try: return to_pcm24k(path)
        finally: os.remove(path)
    finally:
        pythoncom.CoUninitialize()

def synth(text, lang, rate):
    lang = (lang or "ko")[:2].lower()
    if lang not in VOICES: lang = "en"
    try:
        return edge(text, lang, rate), "edge"
    except Exception as e:
        log("edge 실패", lang, repr(e)[:200])
        if lang in SAPI: return sapi(text, lang, rate), "sapi"
        raise

class H(BaseHTTPRequestHandler):
    def _cors(self):
        o = self.headers.get("Origin", "")
        if o in ORIGINS: self.send_header("Access-Control-Allow-Origin", o)
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")   # 공개 사이트 → 내 노트북 허락
        self.send_header("Access-Control-Expose-Headers", "X-Engine")
    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.end_headers()
    def do_GET(self):
        self.send_response(200 if self.path.startswith("/ping") else 400); self._cors()
        self.send_header("Content-Type", "text/plain"); self.end_headers(); self.wfile.write(b"ok")
    def do_POST(self):
        if self.headers.get("Origin", "") not in ORIGINS:
            self.send_response(403); self.end_headers(); return
        try:
            j = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)) or b"{}")
            text = str(j.get("text", ""))[:2000]
            rate = max(0.5, min(2.0, float(j.get("rate", 1) or 1)))
            t0 = time.time(); pcm, eng = synth(text, j.get("lang", "ko-KR"), rate)
            log(eng, j.get("lang"), rate, len(text), "자", "%.2fs" % (time.time() - t0))
            self.send_response(200); self._cors()
            self.send_header("Content-Type", "audio/L16; rate=24000; channels=1")
            self.send_header("X-Engine", eng); self.send_header("Content-Length", str(len(pcm)))
            self.end_headers(); self.wfile.write(pcm)
        except Exception as e:
            log("실패", repr(e)[:300])
            self.send_response(502); self._cors(); self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers(); self.wfile.write(("local tts: " + repr(e)[:200]).encode("utf-8"))
    def log_message(self, *a): pass

if __name__ == "__main__":
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    except OSError:
        sys.exit(0)   # 이미 떠 있다
    log("시작", PORT)
    srv.serve_forever()
