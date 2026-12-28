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
        # Recognition and chess legality are separate diagnostics.
        reasons={}
        for candidate in candidates:
            try:
                move=chess.Move.from_uci(candidate)
                piece=board.piece_at(move.from_square)
                if piece is None:
                    reasons[candidate]='На исходной клетке нет фигуры.'
                elif piece.color != board.turn:
                    reasons[candidate]='Фигура другого цвета. Сейчас ход '+('белых.' if board.turn else 'чёрных.')
                elif candidate not in legal:
                    reasons[candidate]='Ход недопустим в текущей позиции. Проверьте препятствия, шах и правила фигуры.'
            except (ValueError,TypeError):
                reasons[candidate]='Некорректные координаты.'
        return jsonify(matches=matches,turn='белых' if board.turn else 'чёрных',reasons=reasons)
    except (ValueError,TypeError,AttributeError,KeyError):
        return jsonify(error='Проверьте историю партии'),400

@app.get('/')
def home():
    return """<!doctype html><html lang="ru"><meta name="viewport" content="width=device-width, initial-scale=1"><title>ACCORD Chess AI</title><style>body{font:18px system-ui;max-width:600px;margin:30px auto;padding:16px}input,button{font:inherit;padding:12px;margin:5px 0;width:100%;box-sizing:border-box}pre{white-space:pre-wrap}</style><h1>ACCORD Chess AI</h1><p>Тренировочный анализ Stockfish 2.5. Введите все ходы партии в формате e2e4 e7e5.</p><input id="moves" placeholder="e2e4 e7e5"><p>Только для тренировок, где помощь разрешена. Произносите координаты: «джи один эф три», «би семь би шесть». Допустимые клетки: A1–H8.</p><label for="lang">Язык диктовки</label><select id="lang" style="font:inherit;width:100%;padding:10px"><option value="ru-RU">Русский</option><option value="en-US">English</option></select><button id="voice">🎙 Диктовать ход</button><input id="pending" placeholder="Распознанный ход"><button id="add">Подтвердить ход</button><button id="undo">Отменить последний ход</button><button id="go">Рассчитать ход</button><button id="reset">Новая партия</button><pre id="out"></pre><script>
const m=document.getElementById('moves'),o=document.getElementById('out'),g=document.getElementById('go');
m.value=localStorage.getItem('moves')||'';
const p=document.getElementById('pending'),v=document.getElementById('voice');
function coordinateCandidates(input){
  const files={a:["a","ay","эй","а","ей","анна","alpha","альфа"],b:["b","bee","be","би","бэ","бе","б","борис","bravo"],c:["c","see","sea","си","с","ц","цэ","це","центр","charlie"],d:["d","dee","de","ди","д","дэ","де","дмитрий","delta"],e:["e","ee","е","э","и","я","европа","echo"],f:["f","ef","eff","эф","еф","ф","фэ","фе","фёдор","федор","foxtrot"],g:["g","gee","ji","джи","дж","жи","гэ","ге","г","же","григорий","golf"],h:["h","aitch","haitch","эйч","ейч","аш","х","ха","аш","харитон","hotel"]};
  const ranks={"1":["1","one","won","один","одна","раз","ван","уан"],"2":["2","two","to","too","два","две","ту"],"3":["3","three","три","фри"],"4":["4","four","for","четыре","четыр","фор"],"5":["5","five","пять","файв"],"6":["6","six","шесть","сикс"],"7":["7","seven","семь","севен"],"8":["8","eight","ate","восемь","эйт"]};
  const promotion={"q":["q","queen","ферзь"],"r":["r","rook","ладья"],"b":["b","bishop","слон"],"n":["n","knight","конь"]};
  const text=input.toLowerCase().replace(/[^a-zа-яё0-9]/g,"");
  if(!text||text.length>100)return [];
  const cells=[];
  for(const [f,aliases] of Object.entries(files))for(const alias of aliases)for(const [n,words] of Object.entries(ranks))for(const word of words)cells.push([alias+word,f+n]);
  const out=new Set();
  for(const [prefix,from] of cells){
    if(!text.startsWith(prefix))continue;
    const tail=text.slice(prefix.length);
    for(const [suffix,to] of cells){
      if(!tail.startsWith(suffix)||from===to)continue;
      const rest=tail.slice(suffix.length);
      if(!rest)out.add(from+to);
      else for(const [p,aliases] of Object.entries(promotion))if(aliases.includes(rest))out.add(from+to+p);
    }
  }
  return [...out];
}
const lang=document.getElementById('lang');lang.value=localStorage.getItem('voiceLang')||'ru-RU';lang.onchange=()=>localStorage.setItem('voiceLang',lang.value);
async function resolveCandidates(candidates,history){
  const response=await fetch('/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({moves:history.trim().split(/\\s+/).filter(Boolean),candidates:[...new Set(candidates)]})});
  const d=await response.json();if(!response.ok)throw Error(d.error);return d;
}
v.onclick=()=>{const R=window.SpeechRecognition||window.webkitSpeechRecognition;if(!R){o.textContent='Используйте диктовку клавиатуры iPhone в поле хода.';p.focus();return;}try{const rec=new R();rec.lang=lang.value;rec.maxAlternatives=10;rec.interimResults=false;v.disabled=true;o.textContent='Произнесите две клетки';p.value='';rec.onend=()=>{v.disabled=false;};rec.onresult=async e=>{const alternatives=Array.from(e.results[0]);const history=m.value;const candidates=alternatives.flatMap(a=>coordinateCandidates(a.transcript));try{const d=await resolveCandidates(candidates,history),matches=d.matches;if(m.value!==history)return;if(matches.length===1){p.value=matches[0];o.textContent='Проверьте ход: '+matches[0];}else if(matches.length){o.textContent='Несколько допустимых вариантов: '+matches.join(', ')+'. Введите нужный.';}else if(candidates.length){const unique=[...new Set(candidates)];if(unique.length===1)p.value=unique[0];o.textContent='Координаты распознаны: '+unique.join(', ')+'. '+unique.map(c=>c+': '+(d.reasons[c]||'Ход недопустим.')).join(' / ');}else{o.textContent='Не распознаны координаты. Услышано: '+alternatives.map(a=>a.transcript).join(' / ')+'. Повторите или введите вручную.';}}catch(err){o.textContent=err.message;}};rec.onerror=()=>{v.disabled=false;o.textContent='Распознавание недоступно. Используйте диктовку клавиатуры.';};rec.start();}catch(e){v.disabled=false;o.textContent=e.message;}};
document.getElementById('add').onclick=async()=>{const history=m.value;const candidates=coordinateCandidates(p.value);if(!candidates.length){o.textContent='Введите две клетки A1–H8, например g1f3';return;}try{const d=await resolveCandidates(candidates,history),matches=d.matches;if(m.value!==history)return;if(matches.length!==1){o.textContent=matches.length?'Уточните ход: '+matches.join(', '):'Распознано: '+candidates.join(', ')+'. '+candidates.map(c=>d.reasons[c]||'Ход недопустим.').join(' / ');return;}m.value=[history.trim(),matches[0]].filter(Boolean).join(' ');localStorage.setItem('moves',m.value);p.value='';o.textContent='Ход добавлен: '+matches[0];}catch(err){o.textContent=err.message;}};
document.getElementById('undo').onclick=()=>{m.value=m.value.trim().split(/\\s+/).slice(0,-1).join(' ');localStorage.setItem('moves',m.value);o.textContent='Последний ход удалён';};
document.getElementById('reset').onclick=()=>{m.value='';localStorage.removeItem('moves');o.textContent='';};
g.onclick=async()=>{g.disabled=true;o.textContent='Анализ позиции…';try{const moves=m.value.trim().split(/\\s+/).filter(Boolean);const r=await fetch('/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({moves})});const d=await r.json();if(!r.ok)throw Error(d.error);o.textContent='Рекомендуемый ход: '+d.move+' ('+d.san+')';localStorage.setItem('moves',m.value);const u=new SpeechSynthesisUtterance('Рекомендуемый ход '+d.move.split('').join(' '));u.lang='ru-RU';speechSynthesis.speak(u);}catch(e){o.textContent=e.message;}finally{g.disabled=false;}};
</script></html>"""
