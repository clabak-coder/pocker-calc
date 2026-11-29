"""
NL Hold'em калькулятор (веб-сайт на Flask).

Запуск:
    pip install flask
    python poker_calc.py
Затем откройте http://127.0.0.1:5000
"""
import os
import random
from collections import Counter
from itertools import combinations

from flask import Flask, Response, jsonify, request

app = Flask(__name__)


# ---------------------------------------------------------------- пароль (необязательно)
# Задайте переменную окружения POKER_PASSWORD, и сайт попросит логин/пароль.
# Логин: любой, пароль: значение переменной.
@app.before_request
def check_password():
    pw = os.environ.get("POKER_PASSWORD")
    if not pw:
        return None
    a = request.authorization
    if a and a.password == pw:
        return None
    return Response("Нужен пароль", 401, {"WWW-Authenticate": 'Basic realm="Poker"'})

RANKS = "23456789TJQKA"
SUITS = "shdc"
CAT_NAMES = ["Старшая карта", "Пара", "Две пары", "Тройка (сет)", "Стрит",
             "Флеш", "Фулл-хаус", "Каре", "Стрит-флеш"]


# ---------------------------------------------------------------- карты
def parse(card):
    return RANKS.index(card[0]) * 4 + SUITS.index(card[1])


def rname(r):
    return {10: "T", 11: "J", 12: "Q", 13: "K", 14: "A"}.get(r, str(r))


# ---------------------------------------------------------------- оценка руки
def straight_high(rs):
    if 14 in rs:
        rs = rs | {1}
    for h in range(14, 4, -1):
        if all((h - i) in rs for i in range(5)):
            return h
    return 0


def evaluate(cards):
    """Возвращает кортеж: чем больше, тем сильнее рука. Работает для 2-7 карт."""
    ranks = [c // 4 + 2 for c in cards]
    suits = [c % 4 for c in cards]
    sc = Counter(suits)
    flush_suit = next((s for s, n in sc.items() if n >= 5), None)
    fr = []
    if flush_suit is not None:
        fr = sorted((r for r, s in zip(ranks, suits) if s == flush_suit), reverse=True)
        sh = straight_high(set(fr))
        if sh:
            return (8, sh)
    rc = Counter(ranks)
    groups = sorted(rc.items(), key=lambda x: (x[1], x[0]), reverse=True)
    counts = [n for _, n in groups]
    if counts[0] == 4:
        quad = groups[0][0]
        return (7, quad, max(r for r in ranks if r != quad))
    if counts[0] == 3 and len(counts) > 1 and counts[1] >= 2:
        return (6, groups[0][0], groups[1][0])
    if flush_suit is not None:
        return (5, *fr[:5])
    sh = straight_high(set(ranks))
    if sh:
        return (4, sh)
    if counts[0] == 3:
        kick = sorted((r for r in ranks if r != groups[0][0]), reverse=True)[:2]
        return (3, groups[0][0], *kick)
    if counts[0] == 2 and len(counts) > 1 and counts[1] == 2:
        p1, p2 = groups[0][0], groups[1][0]
        return (2, p1, p2, max(r for r in ranks if r != p1 and r != p2))
    if counts[0] == 2:
        kick = sorted((r for r in ranks if r != groups[0][0]), reverse=True)[:3]
        return (1, groups[0][0], *kick)
    return (0, *sorted(ranks, reverse=True)[:5])


def hand_name(t):
    if t[0] == 8 and t[1] == 14:
        return "Роял-флеш"
    name = CAT_NAMES[t[0]]
    if t[0] in (0, 1, 3, 4, 5, 8):
        name += f" ({rname(t[1])})"
    elif t[0] == 2:
        name += f" ({rname(t[1])} и {rname(t[2])})"
    elif t[0] == 6:
        name += f" ({rname(t[1])} на {rname(t[2])})"
    elif t[0] == 7:
        name += f" ({rname(t[1])})"
    return name


# ---------------------------------------------------------------- диапазоны соперников
def chen(a, b):
    ra, rb = sorted((a // 4 + 2, b // 4 + 2), reverse=True)

    def base(r):
        return {14: 10, 13: 8, 12: 7, 11: 6}.get(r, r / 2)

    s = base(ra)
    if ra == rb:
        return max(5, s * 2)
    if a % 4 == b % 4:
        s += 2
    gap = ra - rb - 1
    s -= {0: 0, 1: 1, 2: 2, 3: 4}.get(gap, 5)
    if gap <= 1 and ra < 12:
        s += 1
    return s


ALL_HANDS = [(a, b, chen(a, b)) for a, b in combinations(range(52), 2)]
_sorted_scores = sorted((h[2] for h in ALL_HANDS), reverse=True)


def make_pool(pct):
    cutoff = _sorted_scores[max(0, int(len(_sorted_scores) * pct) - 1)]
    return [(a, b) for a, b, s in ALL_HANDS if s >= cutoff]


POOLS = {"any": make_pool(1.0), "50": make_pool(0.5),
         "25": make_pool(0.25), "12": make_pool(0.12)}


# ---------------------------------------------------------------- Монте-Карло
def simulate(hero, board, n_opp, pool, iters=5000):
    known = set(hero) | set(board)
    deck = [c for c in range(52) if c not in known]
    need = 5 - len(board)
    win = tie = 0.0
    done = 0
    cats = Counter()
    for _ in range(iters):
        used = set(known)
        opps = []
        ok = True
        for _o in range(n_opp):
            for _try in range(40):
                h = random.choice(pool)
                if h[0] not in used and h[1] not in used:
                    used.update(h)
                    opps.append(h)
                    break
            else:
                ok = False
                break
        if not ok:
            continue
        rest = [c for c in deck if c not in used]
        full = board + (random.sample(rest, need) if need else [])
        hs = evaluate(hero + full)
        cats[hs[0]] += 1
        beaten = True
        ties = 0
        for h in opps:
            os_ = evaluate(list(h) + full)
            if os_ > hs:
                beaten = False
                break
            if os_ == hs:
                ties += 1
        if beaten:
            if ties:
                tie += 1.0 / (ties + 1)
            else:
                win += 1
        done += 1
    if not done:
        return 0, 0, 0, cats
    return (win + tie) / done, win / done, tie / done, cats


# ---------------------------------------------------------------- анализ стола
def board_notes(board, hero):
    notes = []
    if len(board) < 3:
        return notes
    suits = Counter(c % 4 for c in board)
    top_suit, n = suits.most_common(1)[0]
    if n == 3:
        notes.append("На столе 3 карты одной масти — у соперника может быть флеш-дро или флеш.")
    elif n >= 4:
        notes.append("На столе 4+ карты одной масти — флеш у соперника очень вероятен.")
    rc = Counter(c // 4 + 2 for c in board)
    if max(rc.values()) >= 3:
        notes.append("На столе тройка — возможны фулл-хаус и каре.")
    elif max(rc.values()) == 2:
        notes.append("Спаренный стол — возможны сет, фулл-хаус.")
    rs = set(rc)
    if 14 in rs:
        rs = rs | {1}
    for h in range(5, 15):
        if sum(1 for i in range(5) if (h - i) in rs) >= 3:
            notes.append("Связанный стол — у соперника может быть стрит или стрит-дро.")
            break
    # флеш-дро героя
    if len(board) < 5:
        allsuits = Counter(c % 4 for c in hero + board)
        for s, cnt in allsuits.items():
            if cnt == 4 and any(c % 4 == s for c in hero):
                notes.append("У вас флеш-дро: нужна одна карта этой масти (~9 аутсов).")
    return notes


def count_outs(hero, board):
    if len(board) not in (3, 4):
        return None
    cur = evaluate(hero + board)[0]
    known = set(hero) | set(board)
    return sum(1 for c in range(52) if c not in known
               and evaluate(hero + board + [c])[0] > cur)


# ---------------------------------------------------------------- рекомендация
def fmt(x):
    x = float(x)
    return str(int(round(x))) if x >= 10 or abs(x - round(x)) < 1e-9 else f"{x:.1f}"


def advise(eq, n_opp, pot, to_call, stack, street):
    f = 1.0 / (n_opp + 1)
    edge = max(0.0, (eq - f) / (1 - f))   # 0 = справедливая доля, 1 = стопроцентная победа

    def frac(e):
        return 1.0 if e >= .7 else .75 if e >= .5 else .5 if e >= .3 else .33 if e >= .15 else 0

    def cap(amount):
        if stack and amount >= 0.7 * stack:
            return stack, True
        return amount, False

    req = to_call / (pot + to_call) if to_call > 0 else 0
    info = f"Equity {eq*100:.0f}%"

    if to_call > 0:
        info += f", нужно для колла {req*100:.0f}% (шансы банка)"
        if eq < req + 0.02:
            return {"kind": "fold", "title": "ПАС",
                    "detail": f"{info}. Ваш шанс ниже, чем требуют шансы банка — колл в долгую убыточен."}
        if edge >= 0.4 and eq > req + 0.15:
            if street == 0:
                amt = 3 * to_call
            else:
                amt = to_call + max(.5, frac(edge)) * (pot + to_call)
            amt, allin = cap(amt)
            if allin:
                return {"kind": "raise", "title": f"ОЛЛ-ИН ({fmt(amt)})",
                        "detail": f"{info}. Рука сильная, а рейз забирает большую часть стека — ставьте всё."}
            return {"kind": "raise", "title": f"РЕЙЗ до {fmt(amt)}",
                    "detail": f"{info}. Вы заметно впереди — повышайте ради value."}
        return {"kind": "call", "title": f"КОЛЛ {fmt(to_call)}",
                "detail": f"{info}. Шансов хватает для колла, но для рейза рука недостаточно сильна."}

    fr = frac(edge)
    if fr == 0:
        return {"kind": "check", "title": "ЧЕК",
                "detail": f"{info}. Перевеса мало — лучше бесплатно увидеть следующую карту."}
    if street == 0:
        return {"kind": "raise", "title": "РЕЙЗ 2.5–3 ББ",
                "detail": f"{info}. Рука достаточно сильная для открытия/повышения."}
    amt, allin = cap(fr * pot)
    if allin:
        return {"kind": "raise", "title": f"ОЛЛ-ИН ({fmt(amt)})",
                "detail": f"{info}. Ставка по размеру почти равна стеку — идите ва-банк."}
    return {"kind": "raise", "title": f"СТАВКА {fmt(amt)} ({int(fr*100)}% банка)",
            "detail": f"{info}. У вас перевес — ставьте ради value и защиты от дро."}


# ---------------------------------------------------------------- API
@app.route("/api/analyze", methods=["POST"])
def analyze():
    d = request.get_json(force=True)
    try:
        hero = [parse(c) for c in d["hero"]]
        board = [parse(c) for c in d["board"]]
    except Exception:
        return jsonify(error="Неверный формат карт"), 400
    if len(hero) != 2 or len(board) not in (0, 3, 4, 5):
        return jsonify(error="Нужно 2 карты в руке и 0/3/4/5 на столе"), 400
    if len(set(hero + board)) != len(hero + board):
        return jsonify(error="Есть повторяющиеся карты"), 400

    n_opp = max(1, min(8, int(d.get("opponents", 1))))
    pool = POOLS.get(str(d.get("range", "any")), POOLS["any"])
    pot = max(0.0, float(d.get("pot") or 0))
    to_call = max(0.0, float(d.get("to_call") or 0))
    stack = max(0.0, float(d.get("stack") or 0))

    eq, win, tie, cats = simulate(hero, board, n_opp, pool)
    total = sum(cats.values()) or 1
    cur = evaluate(hero + board)
    street = {0: 0, 3: 1, 4: 2, 5: 3}[len(board)]

    return jsonify(
        hand=hand_name(cur),
        equity=round(eq * 100, 1), win=round(win * 100, 1), tie=round(tie * 100, 1),
        cats=[{"name": CAT_NAMES[k], "pct": round(v * 100 / total, 1)}
              for k, v in sorted(cats.items(), reverse=True) if v * 100 / total >= 0.5],
        outs=count_outs(hero, board),
        notes=board_notes(board, hero),
        advice=advise(eq, n_opp, pot, to_call, stack, street),
    )


# ---------------------------------------------------------------- страница
PAGE = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>NL Hold'em калькулятор</title>
<style>
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,Segoe UI,Roboto,sans-serif;background:#0d2a1f;color:#eaf3ee}
.wrap{max-width:980px;margin:0 auto;padding:16px}
h1{font-size:22px;margin:0 0 12px}
.card-box{background:#12382a;border:1px solid #1f5a43;border-radius:12px;padding:14px;margin-bottom:14px}
.stage{display:flex;gap:18px;flex-wrap:wrap}
.grp .lbl{font-size:12px;opacity:.7;margin-bottom:4px}
.grp.active .lbl{color:#ffd45e;opacity:1}
.slots{display:flex;gap:6px}
.slot{width:46px;height:64px;border-radius:7px;border:2px dashed #2f7a5b;display:flex;align-items:center;justify-content:center;font-size:20px;font-weight:700;background:#0d2a1f;cursor:default}
.slot.full{background:#fff;border:2px solid #fff;cursor:pointer}
.slot.red{color:#d62828}.slot.blk{color:#111}
.hint{margin:10px 0 0;color:#ffd45e;font-size:14px}
.grid{display:grid;grid-template-columns:repeat(13,1fr);gap:4px}
.grid button{padding:8px 0;border:0;border-radius:6px;background:#fff;font-weight:700;font-size:14px;cursor:pointer}
.grid button.red{color:#d62828}.grid button.blk{color:#111}
.grid button:disabled{opacity:.18;cursor:not-allowed}
.row{display:flex;gap:10px;flex-wrap:wrap;margin-top:10px}
.btn{background:#1f5a43;border:0;color:#fff;padding:8px 14px;border-radius:8px;cursor:pointer;font-size:14px}
.btn:hover{background:#2a7558}
.set{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.set label{font-size:12px;opacity:.8;display:block;margin-bottom:3px}
.set input,.set select{width:100%;padding:8px;border-radius:7px;border:1px solid #2f7a5b;background:#0d2a1f;color:#fff;font-size:15px}
.adv{border-radius:12px;padding:16px;margin-bottom:14px}
.adv .t{font-size:30px;font-weight:800}
.adv .d{margin-top:6px;opacity:.95}
.adv.fold{background:#7a1f1f}.adv.call{background:#1f5f8a}.adv.check{background:#555}
.adv.raise{background:#1f8a4c}
.bar{height:16px;border-radius:8px;background:#0d2a1f;overflow:hidden;margin:6px 0}
.bar span{display:block;height:100%;background:linear-gradient(90deg,#e0a82e,#3fd07c)}
table{width:100%;border-collapse:collapse}
td{padding:4px 0;font-size:14px}
td:last-child{text-align:right;font-weight:600}
ul{margin:6px 0 0 18px;padding:0}
.err{color:#ff9a9a}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:700px){.two{grid-template-columns:1fr}.slot{width:38px;height:54px}}
</style></head><body><div class="wrap">
<h1>♠ NL Hold'em калькулятор</h1>

<div class="card-box">
  <div class="stage" id="stage"></div>
  <div class="hint" id="hint"></div>
  <div class="row">
    <button class="btn" onclick="undo()">← Убрать последнюю</button>
    <button class="btn" onclick="resetAll()">Новая раздача</button>
  </div>
</div>

<div class="card-box"><div class="grid" id="grid"></div></div>

<div class="card-box set">
  <div><label>Соперников в раздаче</label>
    <select id="opp">
      <option>1</option><option>2</option><option>3</option><option>4</option>
      <option>5</option><option>6</option><option>7</option><option>8</option>
    </select></div>
  <div><label>Диапазон соперников</label>
    <select id="range">
      <option value="any">Любые руки</option>
      <option value="50">Лучшие 50%</option>
      <option value="25">Лучшие 25% (тайтовые)</option>
      <option value="12">Лучшие 12% (очень тайтовые)</option>
    </select></div>
  <div><label>Банк (с учётом ставки соперника)</label><input id="pot" type="number" min="0" value="100"></div>
  <div><label>Сколько надо доплатить (0 = можно чекать)</label><input id="call" type="number" min="0" value="0"></div>
  <div><label>Ваш стек (необязательно)</label><input id="stack" type="number" min="0" placeholder="напр. 1000"></div>
</div>

<div id="out"></div>
</div>

<script>
const R="23456789TJQKA";
const SUITS=[["s","♠","blk"],["h","♥","red"],["d","♦","red"],["c","♣","blk"]];
const GROUPS=[["Ваши карты",0,2],["Флоп",2,5],["Тёрн",5,6],["Ривер",6,7]];
let sel=[], timer=null, reqId=0;

function view(c){const s=SUITS.find(x=>x[0]===c[1]);return [(c[0]==="T"?"10":c[0])+s[1],s[2]]}
function buildGrid(){
  let h="";
  for(const [k,sym,cl] of SUITS){
    for(let i=12;i>=0;i--){
      const c=R[i]+k;
      h+=`<button class="${cl}" ${sel.includes(c)?"disabled":""} onclick="pick('${c}')">${R[i]==="T"?"10":R[i]}${sym}</button>`;
    }
  }
  document.getElementById("grid").innerHTML=h;
}
function buildStage(){
  let h="";
  const next=sel.length;
  for(const [name,a,b] of GROUPS){
    const active=next>=a&&next<b;
    h+=`<div class="grp ${active?"active":""}"><div class="lbl">${name}</div><div class="slots">`;
    for(let i=a;i<b;i++){
      if(sel[i]){const [t,cl]=view(sel[i]);h+=`<div class="slot full ${cl}" onclick="cut(${i})" title="Убрать эту карту и следующие">${t}</div>`}
      else h+=`<div class="slot"></div>`;
    }
    h+=`</div></div>`;
  }
  document.getElementById("stage").innerHTML=h;
  const n=sel.length;
  const hints=["Выберите первую карту в вашей руке","Выберите вторую карту в вашей руке",
   "Выберите 1-ю карту флопа (или считайте префлоп — уже готово)","Выберите 2-ю карту флопа","Выберите 3-ю карту флопа",
   "Можно добавить тёрн","Можно добавить ривер","Все карты выбраны"];
  document.getElementById("hint").textContent=hints[n];
}
function pick(c){ if(sel.length<7){sel.push(c);refresh()} }
function undo(){sel.pop();refresh()}
function cut(i){sel=sel.slice(0,i);refresh()}
function resetAll(){sel=[];refresh()}
function refresh(){buildGrid();buildStage();schedule()}
function schedule(){clearTimeout(timer);timer=setTimeout(analyze,250)}

async function analyze(){
  const out=document.getElementById("out");
  const n=sel.length;
  if(n<2){out.innerHTML="";return}
  if(n===3||n===4){out.innerHTML='<div class="card-box">Добавьте остальные карты флопа (нужно 3).</div>';return}
  const id=++reqId;
  out.innerHTML='<div class="card-box">Считаю…</div>';
  const body={hero:sel.slice(0,2),board:sel.slice(2),
    opponents:+document.getElementById("opp").value,range:document.getElementById("range").value,
    pot:document.getElementById("pot").value,to_call:document.getElementById("call").value,
    stack:document.getElementById("stack").value};
  try{
    const r=await fetch("/api/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const d=await r.json();
    if(id!==reqId)return;
    if(d.error){out.innerHTML=`<div class="card-box err">${d.error}</div>`;return}
    render(d);
  }catch(e){out.innerHTML='<div class="card-box err">Ошибка связи с сервером</div>'}
}
function render(d){
  const a=d.advice;
  let h=`<div class="adv ${a.kind}"><div class="t">${a.title}</div><div class="d">${a.detail}</div></div><div class="two">`;
  h+=`<div class="card-box"><b>Ваша рука сейчас:</b> ${d.hand}
    <div class="bar"><span style="width:${d.equity}%"></span></div>
    Equity <b>${d.equity}%</b> (победа ${d.win}%, ничья ${d.tie}%)`;
  if(d.outs!==null) h+=`<div style="margin-top:6px">Карт, улучшающих комбинацию: <b>${d.outs}</b></div>`;
  h+=`</div><div class="card-box"><b>Какие комбинации у вас получатся к ривер:</b><table>`;
  for(const c of d.cats) h+=`<tr><td>${c.name}</td><td>${c.pct}%</td></tr>`;
  h+=`</table></div></div>`;
  if(d.notes.length) h+=`<div class="card-box"><b>Что на столе:</b><ul>${d.notes.map(n=>`<li>${n}</li>`).join("")}</ul></div>`;
  document.getElementById("out").innerHTML=h;
}
for(const id of ["opp","range","pot","call","stack"]) document.getElementById(id).addEventListener("input",schedule);
refresh();
</script></body></html>"""


@app.route("/")
def index():
    return PAGE


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"Открой http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)
