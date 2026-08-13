import asyncio
import os

from pyrogram import Client, filters
from pyrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from pytgcalls import PyTgCalls, filters as pytgcalls_filters, idle
from pytgcalls.types import MediaStream
from pytgcalls.types.stream import StreamEnded
from yt_dlp import YoutubeDL

API_ID = int(os.getenv("API_ID"))
API_HASH = os.getenv("API_HASH")
BOT_TOKEN = os.getenv("BOT_TOKEN")
SESSION_STRING = os.getenv("SESSION_STRING")
BOT_USERNAME = os.getenv("BOT_USERNAME")

app = Client("bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)
user = Client("userbot", api_id=API_ID, api_hash=API_HASH, session_string=SESSION_STRING)
pytgcalls = PyTgCalls(user)

queues: dict[int, list[dict]] = {}
now_playing: dict[int, dict] = {}

YDL_OPTIONS = {
    "format": "bestaudio",
    "noplaylist": True,
    "quiet": True,
    "default_search": "ytsearch",
}


def get_buttons():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⏸ Pause", callback_data="pause"),
         InlineKeyboardButton("▶️ Resume", callback_data="resume")],
        [InlineKeyboardButton("⏭ Skip", callback_data="skip"),
         InlineKeyboardButton("⏹ Stop", callback_data="stop")],
        [InlineKeyboardButton("➕ Add Me To Group", url=f"https://t.me/{BOT_USERNAME}?startgroup=true")],
    ])


def extract_track(query: str) -> dict:
    with YoutubeDL(YDL_OPTIONS) as ydl:
        info = ydl.extract_info(query, download=False)
        if "entries" in info:
            info = info["entries"][0]
        return {"url": info["url"], "title": info.get("title", "Unknown Title")}


async def start_playback(chat_id: int, track: dict):
    now_playing[chat_id] = track
    await pytgcalls.play(chat_id, MediaStream(track["url"], video_flags=MediaStream.Flags.IGNORE))


async def play_next(chat_id: int):
    queue = queues.get(chat_id) or []
    if queue:
        track = queue.pop(0)
        await start_playback(chat_id, track)
        return track
    now_playing.pop(chat_id, None)
    await pytgcalls.leave_call(chat_id)
    return None


@app.on_message(filters.command("start"))
async def start(_, message: Message):
    await message.reply_text(
        f"Hi {message.from_user.first_name}!\nI'm your music bot.",
        reply_markup=get_buttons(),
    )


@app.on_message(filters.command("help"))
async def help_command(_, message: Message):
    await message.reply_text(
        "/play [song name or URL] - Play a song, or queue it if one is already playing\n"
        "/pause - Pause playback\n"
        "/resume - Resume playback\n"
        "/skip - Skip to the next song in the queue\n"
        "/queue - Show the current queue\n"
        "/stop - Stop playback and clear the queue"
    )


@app.on_message(filters.command("play"))
async def play(_, message: Message):
    query = " ".join(message.command[1:])
    if not query:
        return await message.reply("Please provide a song name or YouTube URL.")

    status = await message.reply(f'Searching for "{query}"...')
    try:
        track = await asyncio.to_thread(extract_track, query)
    except Exception as e:
        return await status.edit(f"Couldn't find that track: {e}")

    chat_id = message.chat.id
    if chat_id in now_playing:
        queues.setdefault(chat_id, []).append(track)
        await status.edit(f"Added to queue (#{len(queues[chat_id])}): {track['title']}")
        return

    try:
        await start_playback(chat_id, track)
    except Exception as e:
        return await status.edit(f"Couldn't join the voice chat: {e}")
    await status.edit(f"Playing: {track['title']}", reply_markup=get_buttons())


@app.on_message(filters.command("pause"))
async def pause(_, message: Message):
    await pytgcalls.pause(message.chat.id)
    await message.reply("Paused", reply_markup=get_buttons())


@app.on_message(filters.command("resume"))
async def resume(_, message: Message):
    await pytgcalls.resume(message.chat.id)
    await message.reply("Resumed", reply_markup=get_buttons())


@app.on_message(filters.command("skip"))
async def skip(_, message: Message):
    track = await play_next(message.chat.id)
    if track:
        await message.reply(f"Skipped. Now playing: {track['title']}", reply_markup=get_buttons())
    else:
        await message.reply("Queue is empty. Stopped.", reply_markup=get_buttons())


@app.on_message(filters.command("queue"))
async def show_queue(_, message: Message):
    chat_id = message.chat.id
    current = now_playing.get(chat_id)
    if not current:
        return await message.reply("Nothing is playing.")
    lines = [f"Now playing: {current['title']}"]
    lines += [f"{i}. {t['title']}" for i, t in enumerate(queues.get(chat_id) or [], start=1)]
    await message.reply("\n".join(lines))


@app.on_message(filters.command("stop"))
async def stop(_, message: Message):
    chat_id = message.chat.id
    queues.pop(chat_id, None)
    now_playing.pop(chat_id, None)
    await pytgcalls.leave_call(chat_id)
    await message.reply("Stopped.", reply_markup=get_buttons())


@app.on_callback_query()
async def on_button(_, callback_query: CallbackQuery):
    chat_id = callback_query.message.chat.id
    data = callback_query.data

    if data == "pause":
        await pytgcalls.pause(chat_id)
        await callback_query.answer("Paused")
    elif data == "resume":
        await pytgcalls.resume(chat_id)
        await callback_query.answer("Resumed")
    elif data == "skip":
        track = await play_next(chat_id)
        await callback_query.answer(f"Now playing: {track['title']}" if track else "Queue is empty. Stopped.")
    elif data == "stop":
        queues.pop(chat_id, None)
        now_playing.pop(chat_id, None)
        await pytgcalls.leave_call(chat_id)
        await callback_query.answer("Stopped")


@pytgcalls.on_update(pytgcalls_filters.stream_end())
async def on_stream_end(_, update: StreamEnded):
    if update.stream_type == StreamEnded.Type.AUDIO:
        await play_next(update.chat_id)


async def main():
    await app.start()
    await user.start()
    await pytgcalls.start()
    print("Bot is running!")
    await idle()
    await app.stop()
    await user.stop()


if __name__ == "__main__":
    asyncio.run(main())
