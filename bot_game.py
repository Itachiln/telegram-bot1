import json
import time
import random
from typing import Dict, Any, Tuple
from telegram.ext import Application, CommandHandler, MessageHandler, filters
from telegram import Update

# ========= Config =========
TOKEN = "8333133488:AAEA4QTFp83UGvbK-cgJfBlA8qU-c0eWWno"  # Token integrado
DATA_FILE = "players.json"

LEANDRO_ID = 8147329520
INITIAL_GOLD = 200

# Tiempos y límites
FARM_COOLDOWN = 60
WORK_COOLDOWN = 600
HOUSE_COOLDOWN = 3600
MISSION_COOLDOWN = 1800
DAILY_COOLDOWN = 24 * 3600
INACTIVITY_LOOT_HOURS = 12
BET_MAX_PERCENT = 0.30
BET_ABS_MAX = 300

# Tienda (permanentes, buffs y de un solo uso)
SHOP = {
    "espada":      {"price": 200, "desc": "+5 oro extra en /farm",         "type": "perm"},
    "mascota":     {"price": 300, "desc": "+3 oro extra en /trabajo",      "type": "perm"},
    "casa":        {"price": 500, "desc": "+20 oro/hora (reclama con /cobrar)", "type": "perm"},
    "decoracion":  {"price": 100, "desc": "Coleccionable sin efecto",      "type": "perm"},
    "ticket":      {"price": 30,  "desc": "Participa en eventos/loterías futuras", "type": "perm"},
    "escudo":      {"price": 180, "desc": "Protege pérdidas en apuestas (50%)", "type": "buff", "duration": 24*3600},
    "pocion_suerte": {"price": 220, "desc": "+50% oro por 1 h (farm y trabajo)", "type": "buff", "duration": 3600},
    "amuleto_mision": {"price": 250, "desc": "Duplica la próxima /mision", "type": "single"},
    "ladron":      {"price": 600, "desc": "Roba 5–10% del oro de otro (máx. 120)", "type": "single"},
    "operativo":   {"price": 500, "desc": "Bloquea el próximo /farm de alguien por 12 h", "type": "single"},
    "pacificador": {"price": 450, "desc": "Elimina bloqueos activos sobre ti", "type": "single"},
}

# ========= Persistencia =========
def load_data() -> Dict[str, Any]:
    try:
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    except:
        return {}

def save_data():
    with open(DATA_FILE, "w") as f:
        json.dump(players, f)

players: Dict[str, Any] = load_data()

# ========= Utilidades =========
def ensure_player(user) -> str:
    uid = str(user.id)
    if uid not in players:
        players[uid] = {
            "gold": 0,
            "bank": 0,
            "last_active": 0,
            "last_farm": 0,
            "last_work": 0,
            "work_count": 0,
            "last_house": 0,
            "last_mission": 0,
            "last_daily": 0,
            "hearts": 0,
            "gifts": 0,
            "bets_won": 0,
            "bets_lost": 0,
            "name": user.first_name,
            "username": user.username,
            "items": [],
            "buffs": {},
            "singles": {},
            "blocks": {},
            "achievements": {},
            "last_thief_targets": {},
        }
        if user.id == LEANDRO_ID:
            players[uid]["gold"] = INITIAL_GOLD
    else:
        players[uid]["name"] = user.first_name
        players[uid]["username"] = user.username
    return uid

def display_name(data: Dict[str, Any], uid: str) -> str:
    return data.get("username") or data.get("name") or uid

def touch_activity(p: Dict[str, Any]):
    p["last_active"] = time.time()

def buff_active(p: Dict[str, Any], buff_name: str) -> bool:
    b = p.get("buffs", {}).get(buff_name)
    if not b:
        return False
    if "expires" in b and b["expires"] <= time.time():
        del p["buffs"][buff_name]
        return False
    return True

def add_single(p: Dict[str, Any], item: str, count: int = 1):
    p.setdefault("singles", {})
    p["singles"][item] = p["singles"].get(item, 0) + count

def use_single(p: Dict[str, Any], item: str) -> bool:
    if p.get("singles", {}).get(item, 0) > 0:
        p["singles"][item] -= 1
        if p["singles"][item] <= 0:
            del p["singles"][item]
        return True
    return False

def can_bet(p: Dict[str, Any], amount: int) -> Tuple[bool, str]:
    if amount <= 0:
        return False, "La cantidad debe ser mayor que 0."
    max_by_percent = int(p["gold"] * BET_MAX_PERCENT)
    allowed = min(max_by_percent, BET_ABS_MAX)
    if allowed < 1:
        return False, "No tienes suficiente oro para apostar."
    if amount > allowed:
        return False, f"Máximo permitido: {allowed} oro."
    return True, ""

def apply_shield_loss_reduction(p: Dict[str, Any], loss: int) -> int:
    if buff_active(p, "escudo"):
        return max(0, loss // 2)
    return loss

def check_and_apply_farm_block(p: Dict[str, Any]) -> bool:
    until = p.get("blocks", {}).get("farm_block_until")
    if until and until > time.time():
        return True
    return False

def consume_farm_block(p: Dict[str, Any]):
    if "blocks" in p and "farm_block_until" in p["blocks"]:
        del p["blocks"]["farm_block_until"]

def inactivity_hours(p: Dict[str, Any]) -> float:
    if p.get("last_active", 0) == 0:
        return 9999.0
    return (time.time() - p["last_active"]) / 3600.0

# ========= Ayuda y básicos =========
async def help(update: Update, context):
    msg = (
        "📖 Ayuda del bot\n\n"
        "💰 Economía:\n"
        " - /stats → estado completo\n"
        " - /depositar <cantidad> → guardar oro en banco\n"
        " - /retirar <cantidad> → sacar oro del banco\n"
        " - /saquear @usuario → robar por inactividad (12h)\n\n"
        "🌾 Progreso:\n"
        " - /farm → farmea oro (60s)\n"
        " - /trabajo <minero|pescador|agricultor|hacker> (10min)\n"
        " - /mision → misión aleatoria (30min)\n"
        " - /daily → bono diario (24h)\n"
        " - /cobrar → reclamar oro de tu casa (1h)\n\n"
        "🎲 Juegos:\n"
        " - /apuesta <cantidad> → dados (5–6 x2)\n"
        " - /ruleta <cantidad> → ruleta x2/x3/x5\n"
        " - /duelo @usuario <cantidad> → duelo simple\n\n"
        "🛒 Tienda y regalos:\n"
        " - /tienda → ver objetos\n"
        " - /comprar <objeto> → comprar\n"
        " - /gift_gold @usuario <cantidad> → regalar oro\n"
        " - /gift_item @usuario <objeto> → regalar objeto\n"
        " - /gift @usuario → regalar corazón\n\n"
        "⚔️ Acciones (uso único):\n"
        " - /ladron @usuario → roba 5–10% (máx.120)\n"
        " - /operativo @usuario → bloquea próximo /farm (12h)\n"
        " - /pacificador → limpia bloqueos\n\n"
        "🏆 Rankings:\n"
        " - /top → ranking por cartera\n"
        " - /work_top → ranking trabajos\n"
        " - /gift_top → ranking regalos\n\n"
        "🆔 Utilidad:\n"
        " - /whoami → ver tu ID\n"
        "Usa /start para iniciar y /help para recordar comandos."
    )
    await update.message.reply_text(msg)

async def start(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)
    save_data()
    await update.message.reply_text("👋 Bienvenido. Usa /help para ver todos los comandos organizados.")

async def whoami(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)
    save_data()
    await update.message.reply_text(f"🆔 Tu ID de usuario es: {update.effective_user.id}")

async def welcome(update: Update, context):
    user = update.effective_user
    uid = ensure_player(user)
    p = players[uid]
    touch_activity(p)
    save_data()

# ========= Núcleo: farm, stats, rankings =========
async def farm(update: Update, context):
    user = update.effective_user
    uid = ensure_player(user)
    p = players[uid]
    touch_activity(p)

    now = time.time()
    if check_and_apply_farm_block(p):
        consume_farm_block(p)
        save_data()
        await update.message.reply_text("🐈 Tu próximo farmeo estaba bloqueado. El bloqueo se ha consumido.")
        return

    if now - p["last_farm"] < FARM_COOLDOWN:
        await update.message.reply_text("⏳ Debes esperar antes de farmear otra vez.")
        return

    base = 10
    bonus = 0
    if "espada" in p["items"]:
        bonus += 5
    if buff_active(p, "pocion_suerte"):
        base = int(base * 1.5)

    gained = base + bonus
    p["gold"] += gained
    p["last_farm"] = now
    save_data()
    await update.message.reply_text(f"🌾 Has farmeado {gained} oro. Total (cartera): {p['gold']}")

async def stats(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    now = time.time()
    activos = []
    for k, v in list(p.get("buffs", {}).items()):
        if v.get("expires") and v["expires"] <= now:
            del p["buffs"][k]
        else:
            activos.append(k)

    items = ", ".join(p["items"]) if p["items"] else "Ninguno"
    singles = ", ".join([f"{k} x{v}" for k, v in p.get("singles", {}).items()]) if p.get("singles") else "Ninguno"
    buffs = ", ".join(activos) if activos else "Ninguno"
    inact = round(inactivity_hours(p), 2)

    save_data()
    await update.message.reply_text(
        f"📊 Cartera: {p['gold']} | Banco: {p['bank']}\n"
        f"💝 Corazones: {p['hearts']} | 🎁 Regalos: {p['gifts']}\n"
        f"🛒 Objetos: {items}\n"
        f"✨ Buffs activos: {buffs}\n"
        f"🎟️ Consumibles: {singles}\n"
        f"🔨 Trabajos: {p['work_count']}\n"
        f"🎲 Apuestas: {p['bets_won']} ganadas / {p['bets_lost']} perdidas\n"
        f"⌛ Inactividad: {inact} h"
    )

async def top(update: Update, context):
    ranking = sorted(players.items(), key=lambda x: x[1]["gold"], reverse=True)
    msg = "🏆 Ranking (cartera de oro):\n"
    for i, (uid, data) in enumerate(ranking[:10], start=1):
        name = display_name(data, uid)
        msg += f"{i}. {name} — {data['gold']} oro\n"
    await update.message.reply_text(msg)

async def work_top(update: Update, context):
    ranking = sorted(players.items(), key=lambda x: x[1].get("work_count", 0), reverse=True)
    msg = "🔨 Ranking de trabajos:\n"
    for i, (uid, data) in enumerate(ranking[:10], start=1):
        name = display_name(data, uid)
        msg += f"{i}. {name} — {data.get('work_count', 0)} trabajos\n"
    await update.message.reply_text(msg)

async def gift_top(update: Update, context):
    ranking = sorted(players.items(), key=lambda x: x[1]["gifts"], reverse=True)
    msg = "🎖️ Ranking de regalos:\n"
    for i, (uid, data) in enumerate(ranking[:10], start=1):
        name = display_name(data, uid)
        msg += f"{i}. {name} — {data['gifts']} regalos enviados\n"
    await update.message.reply_text(msg)

# ========= Regalos (corazones, oro, objetos) =========
async def buy_heart(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)
    if p["gold"] < 50:
        await update.message.reply_text("❌ No tienes suficiente oro (necesitas 50).")
        return
    p["gold"] -= 50
    p["hearts"] += 1
    save_data()
    await update.message.reply_text("💝 Compraste un corazón por 50 oro.")

async def gift(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)
    if p["hearts"] < 1:
        await update.message.reply_text("❌ No tienes corazones para regalar.")
        return

    target_id = None
    target_username = None
    if update.message.entities:
        for entity in update.message.entities:
            if entity.type == "mention":
                target_username = update.message.text[entity.offset:entity.offset+entity.length].replace("@", "")
                break
    for tid, data in players.items():
        if data.get("username") == target_username:
            target_id = tid
            break
    if not target_id:
        await update.message.reply_text("Uso: /gift @usuario")
        return

    p["hearts"] -= 1
    players[target_id]["hearts"] += 1
    p["gifts"] += 1
    save_data()
    await update.message.reply_text(f"🎁 Regalaste un corazón a @{target_username}.")

async def gift_gold(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /gift_gold @usuario <cantidad>")
        return

    target_id = None
    target_username = None
    if update.message.entities:
        for entity in update.message.entities:
            if entity.type == "mention":
                target_username = update.message.text[entity.offset:entity.offset+entity.length].replace("@", "")
                break

    try:
        amount = int(context.args[-1])
    except:
        await update.message.reply_text("❌ Cantidad inválida.")
        return

    if amount <= 0 or p["gold"] < amount:
        await update.message.reply_text("❌ No tienes suficiente oro en cartera.")
        return

    for tid, data in players.items():
        if data.get("username") == target_username:
            target_id = tid
            break

    if not target_id:
        await update.message.reply_text("❌ Debes mencionar a un usuario válido.")
        return

    p["gold"] -= amount
    players[target_id]["gold"] += amount
    save_data()
    await update.message.reply_text(f"💛 Transferiste {amount} oro a @{target_username}.")

async def gift_item(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /gift_item @usuario <objeto>")
        return

    target_id = None
    target_username = None
    item = context.args[-1].lower()

    if item not in SHOP:
        await update.message.reply_text("❌ Ese objeto no existe en la tienda.")
        return

    if SHOP[item]["type"] == "buff":
        await update.message.reply_text("❌ No puedes regalar buffs activos.")
        return

    if update.message.entities:
        for entity in update.message.entities:
            if entity.type == "mention":
                target_username = update.message.text[entity.offset:entity.offset+entity.length].replace("@", "")
                break
    for tid, data in players.items():
        if data.get("username") == target_username:
            target_id = tid
            break
    if not target_id:
        await update.message.reply_text("❌ Debes mencionar a un usuario válido.")
        return

    t = SHOP[item]["type"]
    if t == "perm":
        if item not in p["items"]:
            await update.message.reply_text("❌ No tienes ese objeto permanente.")
            return
        if item in players[target_id]["items"]:
            await update.message.reply_text("ℹ️ El receptor ya tiene ese objeto.")
            return
        p["items"].remove(item)
        players[target_id]["items"].append(item)
    elif t == "single":
        if p.get("singles", {}).get(item, 0) < 1:
            await update.message.reply_text("❌ No tienes ese consumible.")
            return
        p["singles"][item] -= 1
        if p["singles"][item] <= 0:
            del p["singles"][item]
        players[target_id].setdefault("singles", {})
        players[target_id]["singles"][item] = players[target_id]["singles"].get(item, 0) + 1
    else:
        await update.message.reply_text("⚠️ Tipo de objeto no transferible.")
        return

    save_data()
    await update.message.reply_text(f"🎁 Regalaste '{item}' a @{target_username}.")

# ========= Banco =========
async def depositar(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /depositar <cantidad>")
        return
    try:
        amount = int(context.args[0])
    except:
        await update.message.reply_text("❌ Cantidad inválida.")
        return
    if amount <= 0:
        await update.message.reply_text("❌ La cantidad debe ser mayor que 0.")
        return
    if p["gold"] < amount:
        await update.message.reply_text("❌ No tienes suficiente oro en cartera.")
        return

    p["gold"] -= amount
    p["bank"] += amount
    save_data()
    await update.message.reply_text(f"🏦 Depositaste {amount} oro. Cartera: {p['gold']} | Banco: {p['bank']}")

async def retirar(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /retirar <cantidad>")
        return
    try:
        amount = int(context.args[0])
    except:
        await update.message.reply_text("❌ Cantidad inválida.")
        return
    if amount <= 0:
        await update.message.reply_text("❌ La cantidad debe ser mayor que 0.")
        return
    if p["bank"] < amount:
        await update.message.reply_text("❌ No tienes suficiente oro en el banco.")
        return

    p["bank"] -= amount
    p["gold"] += amount
    save_data()
    await update.message.reply_text(f"🏦 Retiraste {amount} oro. Cartera: {p['gold']} | Banco: {p['bank']}")

# ========= Trabajos y pasivos =========
async def trabajo(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    now = time.time()
    if now - p["last_work"] < WORK_COOLDOWN:
        await update.message.reply_text("⏳ Debes esperar 10 minutos antes de trabajar otra vez.")
        return
    if not context.args:
        await update.message.reply_text("Uso: /trabajo <minero|pescador|agricultor|hacker>")
        return
    oficio = context.args[0].lower()

    recompensa = 0
    if oficio == "minero":
        recompensa = random.randint(25, 40)
    elif oficio == "pescador":
        if random.random() < 0.15:
            p["last_work"] = now
            save_data()
            await update.message.reply_text("🎣 No pescaste nada esta vez.")
            return
        recompensa = random.randint(20, 35)
    elif oficio == "agricultor":
        recompensa = 30
    elif oficio == "hacker":
        if random.random() < 0.10:
            p["last_work"] = now
            save_data()
            await update.message.reply_text("💻 Tu hackeo falló, no ganaste nada.")
            return
        recompensa = random.randint(15, 60)
    else:
        await update.message.reply_text("❌ Oficio no válido.")
        return

    bonus = 0
    if "mascota" in p["items"]:
        bonus += 3
    if buff_active(p, "pocion_suerte"):
        recompensa = int(recompensa * 1.5)

    p["gold"] += recompensa + bonus
    p["last_work"] = now
    p["work_count"] += 1
    save_data()
    await update.message.reply_text(f"🔨 Trabajaste como {oficio} y ganaste {recompensa+bonus} oro.")

async def cobrar(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    now = time.time()
    if "casa" not in p["items"]:
        await update.message.reply_text("❌ No tienes una casa para generar oro.")
        return
    if now - p["last_house"] < HOUSE_COOLDOWN:
        espera = int(HOUSE_COOLDOWN - (now - p["last_house"]))
        await update.message.reply_text(f"⏳ Debes esperar {espera} s para cobrar de tu casa.")
        return
    p["gold"] += 20
    p["last_house"] = now
    save_data()
    await update.message.reply_text("🏠 Cobraste 20 oro de tu casa.")

# ========= Misiones y daily =========
async def mision(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    now = time.time()
    if now - p["last_mission"] < MISSION_COOLDOWN:
        espera = int(MISSION_COOLDOWN - (now - p["last_mission"]))
        await update.message.reply_text(f"⏳ Debes esperar {espera} s para una nueva misión.")
        return

    rewards = [
        ("gold", random.randint(10, 50)),
        ("heart", 1 if random.random() < 0.25 else 0),
        ("item", "decoracion" if random.random() < 0.10 else None),
    ]

    total_gold = 0
    extra_msgs = []
    for kind, val in rewards:
        if kind == "gold":
            total_gold += val
        elif kind == "heart" and val:
            p["hearts"] += val
            extra_msgs.append("💝 +1 corazón")
        elif kind == "item" and val:
            if val not in p["items"]:
                p["items"].append(val)
                extra_msgs.append("🎨 +1 decoración")

    if use_single(p, "amuleto_mision"):
        total_gold *= 2
        extra_msgs.append("🔶 Amuleto de misión aplicado: oro duplicado")

    p["gold"] += total_gold
    p["last_mission"] = now
    save_data()
    extras = (" | " + " | ".join(extra_msgs)) if extra_msgs else ""
    await update.message.reply_text(f"🎯 Misión completada: +{total_gold} oro{extras}.")

async def daily(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    now = time.time()
    if now - p["last_daily"] < DAILY_COOLDOWN:
        espera_h = int((DAILY_COOLDOWN - (now - p["last_daily"])) // 3600)
        await update.message.reply_text(f"⏳ Ya reclamaste tu daily. Vuelve en {espera_h} h.")
        return
    base = random.randint(30, 80)
    bonus_msg = ""
    if random.random() < 0.10 and "decoracion" not in p["items"]:
        p["items"].append("decoracion")
        bonus_msg = " + 🎨 decoración"
    p["gold"] += base
    p["last_daily"] = now
    save_data()
    await update.message.reply_text(f"📆 Daily reclamado: +{base} oro{bonus_msg}.")

# ========= Apuestas =========
async def apuesta(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /apuesta <cantidad>")
        return
    try:
        amount = int(context.args[0])
    except:
        await update.message.reply_text("❌ Cantidad inválida.")
        return

    ok, msg = can_bet(p, amount)
    if not ok:
        await update.message.reply_text(f"❌ {msg}")
        return

    roll = random.randint(1, 6)
    if roll >= 5:
        p["gold"] += amount
        p["bets_won"] += 1
        save_data()
        await update.message.reply_text(f"🎲 Sacaste {roll}. ¡Ganaste! +{amount} oro.")
    else:
        loss = apply_shield_loss_reduction(p, amount)
        p["gold"] -= loss
        p["bets_lost"] += 1
        save_data()
        if loss < amount:
            await update.message.reply_text(f"🎲 Sacaste {roll}. Perdiste {loss} oro (escudo activo).")
        else:
            await update.message.reply_text(f"🎲 Sacaste {roll}. Perdiste {loss} oro.")

async def ruleta(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /ruleta <cantidad>")
        return
    try:
        amount = int(context.args[0])
    except:
        await update.message.reply_text("❌ Cantidad inválida.")
        return

    ok, msg = can_bet(p, amount)
    if not ok:
        await update.message.reply_text(f"❌ {msg}")
        return

    outcomes = [
        (0, 0.50),
        (2, 0.35),
        (3, 0.10),
        (5, 0.05)
    ]
    r = random.random()
    acc = 0
    mult = 0
    for m, prob in outcomes:
        acc += prob
        if r <= acc:
            mult = m
            break

    if mult == 0:
        loss = apply_shield_loss_reduction(p, amount)
        p["gold"] -= loss
        p["bets_lost"] += 1
        save_data()
        msg = f"🎡 Ruleta: perdiste {loss} oro."
        if loss < amount:
            msg += " (escudo activo)"
        await update.message.reply_text(msg)
    else:
        gain = amount * (mult - 1)
        p["gold"] += gain
        p["bets_won"] += 1
        save_data()
        await update.message.reply_text(f"🎡 Ruleta: ¡x{mult}! Ganaste +{gain} oro.")

async def duelo(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /duelo @usuario <cantidad>")
        return

    target_id = None
    target_username = None
    if update.message.entities:
        for entity in update.message.entities:
            if entity.type == "mention":
                target_username = update.message.text[entity.offset:entity.offset+entity.length].replace("@", "")
                break
    for tid, data in players.items():
        if data.get("username") == target_username:
            target_id = tid
            break
    if not target_id:
        await update.message.reply_text("❌ Debes mencionar al oponente: /duelo @usuario <cantidad>")
        return

    try:
        amount = int(context.args[-1])
    except:
        await update.message.reply_text("❌ Cantidad inválida.")
        return

    ok, msg = can_bet(p, amount)
    if not ok:
        await update.message.reply_text(f"❌ {msg}")
        return

    opp = players[target_id]
    ok2, _ = can_bet(opp, amount)
    if not ok2:
        await update.message.reply_text(f"❌ El oponente no puede apostar esa cantidad.")
        return

    winner_uid = uid if random.random() < 0.5 else target_id
    loser_uid = target_id if winner_uid == uid else uid
    winner = players[winner_uid]
    loser = players[loser_uid]

    loss = apply_shield_loss_reduction(loser, amount)
    loser["gold"] -= loss
    winner["gold"] += amount
    save_data()
    wname = display_name(winner, winner_uid)
    lname = display_name(loser, loser_uid)
    await update.message.reply_text(f"⚔️ Duelo: {wname} ganó. {lname} pierde {loss} oro.")

# ========= Tienda =========
async def tienda(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    lines = ["🛒 Tienda:"]
    for name, info in SHOP.items():
        lines.append(f"• {name} — {info['price']} oro ({info['desc']})")
    lines.append("\nUsa: /comprar <objeto>")
    await update.message.reply_text("\n".join(lines))

async def comprar(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /comprar <espada|mascota|casa|decoracion|ticket|escudo|pocion_suerte|amuleto_mision|ladron|operativo|pacificador>")
        return
    item = context.args[0].lower()
    if item not in SHOP:
        await update.message.reply_text("❌ Ese objeto no existe en la tienda.")
        return

    if SHOP[item]["type"] == "perm" and item in p["items"]:
        await update.message.reply_text("ℹ️ Ya tienes ese objeto.")
        return

    price = SHOP[item]["price"]
    if p["gold"] < price:
        await update.message.reply_text(f"❌ No tienes suficiente oro (necesitas {price}).")
        return

    p["gold"] -= price
    t = SHOP[item]["type"]
    if t == "perm":
        p["items"].append(item)
        save_data()
        await update.message.reply_text(f"✅ Compraste {item}. {SHOP[item]['desc']}")
    elif t == "buff":
        duration = SHOP[item]["duration"]
        expires = time.time() + duration
        p["buffs"][item] = {"expires": expires}
        save_data()
        horas = int(duration // 3600)
        await update.message.reply_text(f"✅ Compraste {item}. Dura {horas} h. {SHOP[item]['desc']}")
    elif t == "single":
        add_single(p, item, 1)
        save_data()
        await update.message.reply_text(f"✅ Compraste {item} (uso único). {SHOP[item]['desc']}")
    else:
        save_data()
        await update.message.reply_text("⚠️ Tipo de objeto no reconocido.")

# =========(f"🌾 Has farmeado {gained} oro. Total (cartera): {p['gold']}")

async def stats(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    now = time.time()
    activos = []
    for k, v in list(p.get("buffs", {}).items()):
        if v.get("expires") and v["expires"] <= now:
            del p["buffs"][k]
        else:
            activos.append(k)

    items = ", ".join(p["items"]) if p["items"] else "Ninguno"
    singles = ", ".join([f"{k} x{v}" for k, v in p.get("singles", {}).items()]) if p.get("singles") else "Ninguno"
    buffs = ", ".join(activos) if activos else "Ninguno"
    inact = round(inactivity_hours(p), 2)

    save_data()
    await update.message.reply_text(
        f"📊 Cartera: {p['gold']} | Banco: {p['bank']}\n"
        f"💝 Corazones: {p['hearts']} | 🎁 Regalos: {p['gifts']}\n"
        f"🛒 Objetos: {items}\n"
        f"✨ Buffs activos: {buffs}\n"
        f"🎟️ Consumibles: {singles}\n"
        f"🔨 Trabajos: {p['work_count']}\n"
        f"🎲 Apuestas: {p['bets_won']} ganadas / {p['bets_lost']} perdidas\n"
        f"⌛ Inactividad: {inact} h"
    )

async def top(update: Update, context):
    ranking = sorted(players.items(), key=lambda x: x[1]["gold"], reverse=True)
    msg = "🏆 Ranking (cartera de oro):\n"
    for i, (uid, data) in enumerate(ranking[:10], start=1):
        name = display_name(data, uid)
        msg += f"{i}. {name} — {data['gold']} oro\n"
    await update.message.reply_text(msg)

async def work_top(update: Update, context):
    ranking = sorted(players.items(), key=lambda x: x[1].get("work_count", 0), reverse=True)
    msg = "🔨 Ranking de trabajos:\n"
    for i, (uid, data) in enumerate(ranking[:10], start=1):
        name = display_name(data, uid)
        msg += f"{i}. {name} — {data.get('work_count', 0)} trabajos\n"
    await update.message.reply_text(msg)

async def gift_top(update: Update, context):
    ranking = sorted(players.items(), key=lambda x: x[1]["gifts"], reverse=True)
    msg = "🎖️ Ranking de regalos:\n"
    for i, (uid, data) in enumerate(ranking[:10], start=1):
        name = display_name(data, uid)
        msg += f"{i}. {name} — {data['gifts']} regalos enviados\n"
    await update.message.reply_text(msg)

# ========= Regalos (corazones, oro, objetos) =========
async def buy_heart(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)
    if p["gold"] < 50:
        await update.message.reply_text("❌ No tienes suficiente oro (necesitas 50).")
        return
    p["gold"] -= 50
    p["hearts"] += 1
    save_data()
    await update.message.reply_text("💝 Compraste un corazón por 50 oro.")

async def gift(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)
    if p["hearts"] < 1:
        await update.message.reply_text("❌ No tienes corazones para regalar.")
        return

    target_id = None
    target_username = None
    if update.message.entities:
        for entity in update.message.entities:
            if entity.type == "mention":
                target_username = update.message.text[entity.offset:entity.offset+entity.length].replace("@", "")
                break
    for tid, data in players.items():
        if data.get("username") == target_username:
            target_id = tid
            break
    if not target_id:
        await update.message.reply_text("Uso: /gift @usuario")
        return

    p["hearts"] -= 1
    players[target_id]["hearts"] += 1
    p["gifts"] += 1
    save_data()
    await update.message.reply_text(f"🎁 Regalaste un corazón a @{target_username}.")

async def gift_gold(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /gift_gold @usuario <cantidad>")
        return

    target_id = None
    target_username = None
    if update.message.entities:
        for entity in update.message.entities:
            if entity.type == "mention":
                target_username = update.message.text[entity.offset:entity.offset+entity.length].replace("@", "")
                break

    try:
        amount = int(context.args[-1])
    except:
        await update.message.reply_text("❌ Cantidad inválida.")
        return

    if amount <= 0 or p["gold"] < amount:
        await update.message.reply_text("❌ No tienes suficiente oro en cartera.")
        return

    for tid, data in players.items():
        if data.get("username") == target_username:
            target_id = tid
            break

    if not target_id:
        await update.message.reply_text("❌ Debes mencionar a un usuario válido.")
        return

    p["gold"] -= amount
    players[target_id]["gold"] += amount
    save_data()
    await update.message.reply_text(f"💛 Transferiste {amount} oro a @{target_username}.")

async def gift_item(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /gift_item @usuario <objeto>")
        return

    target_id = None
    target_username = None
    item = context.args[-1].lower()

    if item not in SHOP:
        await update.message.reply_text("❌ Ese objeto no existe en la tienda.")
        return

    if SHOP[item]["type"] == "buff":
        await update.message.reply_text("❌ No puedes regalar buffs activos.")
        return

    if update.message.entities:
        for entity in update.message.entities:
            if entity.type == "mention":
                target_username = update.message.text[entity.offset:entity.offset+entity.length].replace("@", "")
                break
    for tid, data in players.items():
        if data.get("username") == target_username:
            target_id = tid
            break
    if not target_id:
        await update.message.reply_text("❌ Debes mencionar a un usuario válido.")
        return

    t = SHOP[item]["type"]
    if t == "perm":
        if item not in p["items"]:
            await update.message.reply_text("❌ No tienes ese objeto permanente.")
            return
        if item in players[target_id]["items"]:
            await update.message.reply_text("ℹ️ El receptor ya tiene ese objeto.")
            return
        p["items"].remove(item)
        players[target_id]["items"].append(item)
    elif t == "single":
        if p.get("singles", {}).get(item, 0) < 1:
            await update.message.reply_text("❌ No tienes ese consumible.")
            return
        p["singles"][item] -= 1
        if p["singles"][item] <= 0:
            del p["singles"][item]
        players[target_id].setdefault("singles", {})
        players[target_id]["singles"][item] = players[target_id]["singles"].get(item, 0) + 1
    else:
        await update.message.reply_text("⚠️ Tipo de objeto no transferible.")
        return

    save_data()
    await update.message.reply_text(f"🎁 Regalaste '{item}' a @{target_username}.")

# ========= Banco =========
async def depositar(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /depositar <cantidad>")
        return
    try:
        amount = int(context.args[0])
    except:
        await update.message.reply_text("❌ Cantidad inválida.")
        return
    if amount <= 0:
        await update.message.reply_text("❌ La cantidad debe ser mayor que 0.")
        return
    if p["gold"] < amount:
        await update.message.reply_text("❌ No tienes suficiente oro en cartera.")
        return

    p["gold"] -= amount
    p["bank"] += amount
    save_data()
    await update.message.reply_text(f"🏦 Depositaste {amount} oro. Cartera: {p['gold']} | Banco: {p['bank']}")

async def retirar(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    if not context.args:
        await update.message.reply_text("Uso: /retirar <cantidad>")
        return
    try:
        amount = int(context.args[0])
    except:
        await update.message.reply_text("❌ Cantidad inválida.")
        return
    if amount <= 0:
        await update.message.reply_text("❌ La cantidad debe ser mayor que 0.")
        return
    if p["bank"] < amount:
        await update.message.reply_text("❌ No tienes suficiente oro en el banco.")
        return

    p["bank"] -= amount
    p["gold"] += amount
    save_data()
    await update.message.reply_text(f"🏦 Retiraste {amount} oro. Cartera: {p['gold']} | Banco: {p['bank']}")

# ========= Trabajos y pasivos =========
async def trabajo(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    now = time.time()
    if now - p["last_work"] < WORK_COOLDOWN:
        await update.message.reply_text("⏳ Debes esperar 10 minutos antes de trabajar otra vez.")
        return
    if not context.args:
        await update.message.reply_text("Uso: /trabajo <minero|pescador|agricultor|hacker>")
        return
    oficio = context.args[0].lower()

    recompensa = 0
    if oficio == "minero":
        recompensa = random.randint(25, 40)
    elif oficio == "pescador":
        if random.random() < 0.15:
            p["last_work"] = now
            save_data()
            await update.message.reply_text("🎣 No pescaste nada esta vez.")
            return
        recompensa = random.randint(20, 35)
    elif oficio == "agricultor":
        recompensa = 30
    elif oficio == "hacker":
        if random.random() < 0.10:
            p["last_work"] = now
            save_data()
            await update.message.reply_text("💻 Tu hackeo falló, no ganaste nada.")
            return
        recompensa = random.randint(15, 60)
    else:
        await update.message.reply_text("❌ Oficio no válido.")
        return

    bonus = 0
    if "mascota" in p["items"]:
        bonus += 3
    if buff_active(p, "pocion_suerte"):
        recompensa = int(recompensa * 1.5)

    p["gold"] += recompensa + bonus
    p["last_work"] = now
    p["work_count"] += 1
    save_data()
    await update.message.reply_text(f"🔨 Trabajaste como {oficio} y ganaste {recompensa+bonus} oro.")

async def cobrar(update: Update, context):
    uid = ensure_player(update.effective_user)
    p = players[uid]
    touch_activity(p)

    now = time.time()
    if "casa" not in p["items"]:
        await update.message.reply_text("❌ No tienes una casa para generar oro.")
        return
    if now - p["last_house"] < HOUSE_COOLDOWN:
        espera = int(HOUSE_COOLDOWN - (now - p["last_house"]))
        await update.message.reply_text(f"⏳ Debes esperar {espera} s para cobrar de tu casa.")
        return
    p["gold"] += 20
    p["last_house"] = now
    save_data()
    await update.message.reply_text("🏠 Cobraste 20 oro de tu casa.")

# ========= Misiones y daily =========
async def mision(update: Update, context):
    uid = ensure_player(update.effective_user); p = players[uid]; touch_activity(p)
    now = time.time()
    if now - p["last_mission"] < MISSION_COOLDOWN:
        await update.message.reply_text("⏳ Espera antes de otra misión."); return
    oro = random.randint(10,50); extras=[]
    if random.random()<0.25: p["hearts"]+=1; extras.append("💝 +1 corazón")
    if random.random()<0.10 and "decoracion" not in p["items"]: p["items"].append("decoracion"); extras.append("🎨 +1 decoración")
    if use_single(p,"amuleto_mision"): oro*=2; extras.append("🔶 Oro duplicado")
    p["gold"]+=oro; p["last_mission"]=now; save_data()
    await update.message.reply_text(f"🎯 Misión: +{oro} oro {' | '.join(extras)}")

async def daily(update: Update, context):
    uid = ensure_player(update.effective_user); p = players[uid]; touch_activity(p)
    now = time.time()
    if now - p["last_daily"] < DAILY_COOLDOWN:
        await update.message.reply_text("⏳ Ya reclamaste el daily."); return
    oro = random.randint(30,80); msg=""
    if random.random()<0.10 and "decoracion" not in p["items"]: p["items"].append("decoracion"); msg=" + 🎨 decoración"
    p["gold"]+=oro; p["last_daily"]=now; save_data()
    await update.message.reply_text(f"📆 Daily: +{oro} oro{msg}")

# ========= Apuestas =========
# ... (apuesta, ruleta, duelo)

# ========= Tienda =========
# ... (tienda, comprar)

# ========= Acciones sociales =========
# ... (ladron, operativo, pacificador)

# ========= Saqueo por inactividad =========
# ... (saquear)

# ========= Comandos secretos =========
# ... (Marianne, MariannePlus)

# ========= Main =========
def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help))
    app.add_handler(CommandHandler("whoami", whoami))
    app.add_handler(CommandHandler("farm", farm))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("depositar", depositar))
    app.add_handler(CommandHandler("retirar", retirar))
    app.add_handler(CommandHandler("trabajo", trabajo))
    app.add_handler(CommandHandler("cobrar", cobrar))
    app.add_handler(CommandHandler("mision", mision))
    app.add_handler(CommandHandler("daily", daily))
    # añade aquí los demás handlers: apuesta, ruleta, duelo, tienda, comprar, gift, gift_gold, gift_item, ladron, operativo, pacificador, saquear, Marianne, MariannePlus
    app.run_polling()

if __name__ == "__main__":
    main()
