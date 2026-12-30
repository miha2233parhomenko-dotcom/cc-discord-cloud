import os
import asyncio
import json
import discord
import websockets
from deep_translator import GoogleTranslator

TOKEN = os.environ.get("DISCORD_TOKEN", "")
PORT = int(os.environ.get("PORT", 8080))

# Инициализируем переводчики (Авто -> Русский)
translator_to_ru = GoogleTranslator(source='auto', target='ru')

TRANSLIT_MAP = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo',
    'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
    'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D', 'Е': 'E', 'Ё': 'Yo',
    'Ж': 'Zh', 'З': 'Z', 'И': 'I', 'Й': 'Y', 'К': 'K', 'Л': 'L', 'М': 'M',
    'Н': 'N', 'О': 'O', 'П': 'P', 'Р': 'R', 'С': 'S', 'Т': 'T', 'У': 'U',
    'Ф': 'F', 'Х': 'Kh', 'Ц': 'Ts', 'Ч': 'Ch', 'Ш': 'Sh', 'Щ': 'Shch',
    'Ъ': '', 'Ы': 'Y', 'Ь': '', 'Э': 'E', 'Ю': 'Yu', 'Я': 'Ya'
}

def to_cc(text):
    return "".join(TRANSLIT_MAP.get(ch, ch) for ch in str(text))

def translate_text(text):
    text = str(text).strip()
    if not text or text.startswith(("http://", "https://")):
        return text
    # Если есть префикс "!raw ", отправляем оригинал без перевода
    if text.startswith("!raw "):
        return text[5:]
    try:
        return translator_to_ru.translate(text)
    except Exception:
        return text

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True

client = discord.Client(intents=intents)
connected_clients = set()
webhook_cache = {}

def get_guilds_data():
    data = []
    for guild in client.guilds:
        channels = []
        for ch in guild.text_channels:
            if ch.permissions_for(guild.me).read_messages:
                channels.append({"id": str(ch.id), "name": to_cc(ch.name)})
        if channels:
            data.append({"id": str(guild.id), "name": to_cc(guild.name), "channels": channels})
    return data

async def broadcast(payload):
    if connected_clients:
        msg = json.dumps(payload, ensure_ascii=False)
        await asyncio.gather(*(ws.send(msg) for ws in connected_clients), return_exceptions=True)

async def get_or_create_webhook(channel):
    if channel.id in webhook_cache:
        return webhook_cache[channel.id]
    webhooks = await channel.webhooks()
    for wh in webhooks:
        if wh.user == client.user:
            webhook_cache[channel.id] = wh
            return wh
    wh = await channel.create_webhook(name="CCBridge")
    webhook_cache[channel.id] = wh
    return wh

@client.event
async def on_ready():
    print(f"Бот успешно запущен в облаке как {client.user}")

@client.event
async def on_message(message):
    if message.author == client.user or message.webhook_id is not None:
        return

    content = message.content
    if not content and message.attachments:
        content = "[Attachment]"
    else:
        # Переводим входящее сообщение на русский (в асинхронном потоке, чтобы не тормозить бота)
        content = await asyncio.to_thread(translate_text, content)

    await broadcast({
        "type": "new_message",
        "channel_id": str(message.channel.id),
        "author": to_cc(message.author.display_name),
        "content": to_cc(content)
    })

async def ws_handler(websocket):
    connected_clients.add(websocket)
    try:
        await websocket.send(json.dumps({"type": "init", "guilds": get_guilds_data()}, ensure_ascii=False))
        
        async for raw_msg in websocket:
            data = json.loads(raw_msg)
            if data["type"] == "get_history":
                channel = client.get_channel(int(data["channel_id"]))
                if channel:
                    msgs = []
                    async for m in channel.history(limit=20):
                        text = m.content or ("[Attachment]" if m.attachments else "")
                        msgs.append({
                            "author": to_cc(m.author.display_name),
                            "content": to_cc(text)
                        })
                    msgs.reverse()
                    await websocket.send(json.dumps({
                        "type": "history",
                        "channel_id": str(channel.id),
                        "messages": msgs
                    }, ensure_ascii=False))

            elif data["type"] == "send":
                channel = client.get_channel(int(data["channel_id"]))
                raw_content = data.get("content", "").strip()
                username = data.get("username", "Minecraft").strip()
                if channel and raw_content:
                    # Переводим английские слова из Minecraft на русский перед отправкой в Discord
                    translated_content = await asyncio.to_thread(translate_text, raw_content)
                    try:
                        wh = await get_or_create_webhook(channel)
                        avatar_url = f"https://minotar.net{username}/128.png"
                        await wh.send(content=translated_content, username=username, avatar_url=avatar_url)
                    except Exception:
                        await channel.send(f"**{username}:** {translated_content}")
    finally:
        connected_clients.remove(websocket)

async def main():
    if not TOKEN:
        raise ValueError("Ошибка: не задана переменная окружения DISCORD_TOKEN!")
    async with websockets.serve(ws_handler, "0.0.0.0", PORT):
        await client.start(TOKEN)

if __name__ == "__main__":
    asyncio.run(main())
