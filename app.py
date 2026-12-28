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
@app.post('/resolve')
def resolve():
    try:
        data=request.get_json()
        board=chess.Board()
        for move in data.get('moves',[]): board.push_uci(move)
        legal={m.uci() for m in board.legal_moves}
        candidates=data.get('candidates',[])
        matches=sorted(legal.intersection(candidates))
        return jsonify(matches=matches)
    except (ValueError,TypeError,AttributeError,KeyError):
        return jsonify(error='Проверьте историю партии'),400

@app.get('/')
def home():
    return """<!doctype html><html lang="ru"><meta name="viewport" content="width=device-width, initial-scale=1"><title>ACCORD Chess AI</title><style>body{font:18px system-ui;max-width:600px;margin:30px auto;padding:16px}input,button{font:inherit;padding:12px;margin:5px 0;width:100%;box-sizing:border-box}pre{white-space:pre-wrap}</style><h1>ACCORD Chess AI</h1><p>Тренировочный анализ Stockfish 2.3. Введите все ходы партии в формате e2e4 e7e5.</p><input id="moves" placeholder="e2e4 e7e5"><p>Только для тренировок, где помощь разрешена. Произнесите «Е два Е четыре» или «Европа два Европа четыре».</p><button id="voice">🎙 Диктовать ход</button><input id="pending" placeholder="Распознанный ход"><button id="add">Подтвердить ход</button><button id="undo">Отменить последний ход</button><button id="go">Рассчитать ход</button><button id="reset">Новая партия</button><pre id="out"></pre><script>
const m=document.getElementById('moves'),o=document.getElementById('out'),g=document.getElementById('go');
m.value=localStorage.getItem('moves')||'';
const p=document.getElementById('pending'),v=document.getElementById('voice');
const letters={'а':'a','эй':'a','б':'b','бэ':'b','би':'b','с':'c','цэ':'c','си':'c','д':'d','дэ':'d','ди':'d','е':'e','э':'e','и':'e','ф':'f','эф':'f','г':'g','гэ':'g','джи':'g','аш':'h','эйч':'h','х':'h'};
Object.assign(letters,{'анна':'a','борис':'b','центр':'c','дмитрий':'d','европа':'e','фёдор':'f','федор':'f','григорий':'g','харитон':'h'});
Object.assign(letters,{'я':'e','дж':'g','же':'g','еф':'f','фэ':'f','це':'c','эйч':'h','ха':'h','эй':'a'});
const digits={'один':'1','два':'2','три':'3','четыре':'4','пять':'5','шесть':'6','семь':'7','восемь':'8'};
Object.assign(digits,{'one':'1','two':'2','three':'3','four':'4','five':'5','six':'6','seven':'7','eight':'8'});
function normalize(t){return t.toLowerCase().replace(/[a-z]+/g,w=>digits[w]||w).replace(/[а-яё]+/g,w=>letters[w]||digits[w]||w).replace(/[^a-z0-9а-яё]/g,'');}
v.onclick=()=>{const R=window.SpeechRecognition||window.webkitSpeechRecognition;if(!R){o.textContent='Используйте диктовку клавиатуры iPhone в поле хода.';p.focus();return;}try{const rec=new R();rec.lang='ru-RU';rec.maxAlternatives=5;rec.onresult=async e=>{const alternatives=Array.from(e.results[0]);p.value='';try{const candidates=alternatives.map(a=>normalize(a.transcript));const response=await fetch('/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({moves:m.value.trim().split(/\\s+/).filter(Boolean),candidates})});const d=await response.json();if(!response.ok)throw Error(d.error);if(d.matches.length===1){p.value=d.matches[0];o.textContent='Проверьте ход перед подтверждением.';}else{o.textContent=d.matches.length?'Несколько допустимых вариантов: '+d.matches.join(', ')+'. Повторите ход.':'Не распознан допустимый ход: '+alternatives[0].transcript+'. Повторите или используйте фонетический алфавит.';}}catch(err){o.textContent=err.message;}};rec.onerror=()=>{o.textContent='Распознавание недоступно. Используйте диктовку клавиатуры.';};rec.start();}catch(e){o.textContent=e.message;}};
document.getElementById('add').onclick=()=>{const move=normalize(p.value);if(!/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(move)){o.textContent='Введите ход в формате e2e4';return;}m.value=[m.value.trim(),move].filter(Boolean).join(' ');localStorage.setItem('moves',m.value);p.value='';o.textContent='Ход добавлен: '+move;};
document.getElementById('undo').onclick=()=>{m.value=m.value.trim().split(/\\s+/).slice(0,-1).join(' ');localStorage.setItem('moves',m.value);o.textContent='Последний ход удалён';};
document.getElementById('reset').onclick=()=>{m.value='';localStorage.removeItem('moves');o.textContent='';};
g.onclick=async()=>{g.disabled=true;o.textContent='Анализ позиции…';try{const moves=m.value.trim().split(/\\s+/).filter(Boolean);const r=await fetch('/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({moves})});const d=await r.json();if(!r.ok)throw Error(d.error);o.textContent='Рекомендуемый ход: '+d.move+' ('+d.san+')';localStorage.setItem('moves',m.value);const u=new SpeechSynthesisUtterance('Рекомендуемый ход '+d.move.split('').join(' '));u.lang='ru-RU';speechSynthesis.speak(u);}catch(e){o.textContent=e.message;}finally{g.disabled=false;}};
</script></html>"""
