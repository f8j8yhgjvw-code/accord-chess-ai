import os, shutil, threading, atexit
import chess, chess.engine
from flask import Flask, request, jsonify
app=Flask(__name__)
import hmac
from flask import Response
@app.before_request
def require_password():
    password=os.environ.get('APP_PASSWORD','')
    if not password:
        return Response('Service not configured',503)
    auth=request.authorization
    if not auth or auth.type != 'basic' or auth.username != 'accord' or not hmac.compare_digest((auth.password or '').encode(),password.encode()):
        return Response('Authentication required',401,{'WWW-Authenticate':'Basic realm="ACCORD Chess AI", charset="UTF-8"','Cache-Control':'no-store'})
@app.after_request
def secure_headers(response):
    response.headers['Cache-Control']='no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    return response
app.config['MAX_CONTENT_LENGTH']=16384

engine_lock = threading.Lock()
engine_instance = None

def get_engine():
    global engine_instance
    if engine_instance is None:
        engine_instance = chess.engine.SimpleEngine.popen_uci('/usr/games/stockfish')
        engine_instance.configure({'Threads':1,'Hash':32})
    return engine_instance

@app.get('/health')
def health():
    return {'ok':os.path.isfile('/usr/games/stockfish')}
@app.post('/analyze')
def analyze():
    try:
        data=request.get_json()
        board=chess.Board(data.get('fen',chess.STARTING_FEN))
        if not board.is_valid(): raise ValueError('Invalid position')
        for move in data.get('moves',[]): board.push_uci(move)
        if board.is_game_over(): return jsonify(error='Game over'),400
        global engine_instance
        with engine_lock:
            try:
                result=get_engine().play(board,chess.engine.Limit(time=0.5))
            except (chess.engine.EngineError, OSError):
                if engine_instance is not None:
                    engine_instance.close()
                engine_instance=None
                return jsonify(error='Engine unavailable; retry'),503
        san=board.san(result.move)
        board.push(result.move)
        return jsonify(move=result.move.uci(),san=san,fen=board.fen())
    except (ValueError,TypeError,AttributeError,KeyError):
        return jsonify(error='Invalid position or move'),400
@app.get('/')
def home():
    return """<!doctype html><html lang="ru"><meta name="viewport" content="width=device-width, initial-scale=1"><title>ACCORD Chess AI</title><style>body{font:18px system-ui;max-width:600px;margin:30px auto;padding:16px}input,button{font:inherit;padding:12px;margin:5px 0;width:100%;box-sizing:border-box}pre{white-space:pre-wrap}</style><h1>ACCORD Chess AI</h1><p>Тренировочный анализ Stockfish 2.0. Введите все ходы партии в формате e2e4 e7e5.</p><input id="moves" placeholder="e2e4 e7e5"><button id="go">Рассчитать ход</button><button id="reset">Новая партия</button><pre id="out"></pre><script>
const m=document.getElementById('moves'),o=document.getElementById('out'),g=document.getElementById('go');
m.value=localStorage.getItem('moves')||'';
document.getElementById('reset').onclick=()=>{m.value='';localStorage.removeItem('moves');o.textContent='';};
g.onclick=async()=>{g.disabled=true;o.textContent='Анализ позиции…';try{const moves=m.value.trim().split(/\\s+/).filter(Boolean);const r=await fetch('/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({moves})});const d=await r.json();if(!r.ok)throw Error(d.error);o.textContent='Рекомендуемый ход: '+d.move+' ('+d.san+')';localStorage.setItem('moves',m.value);const u=new SpeechSynthesisUtterance('Рекомендуемый ход '+d.move.split('').join(' '));u.lang='ru-RU';speechSynthesis.speak(u);}catch(e){o.textContent=e.message;}finally{g.disabled=false;}};
</script></html>"""
