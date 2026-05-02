import os
import asyncio
import time
from pyrogram import Client, filters
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
import yt_dlp

# ==========================================
# ENTER YOUR TELEGRAM API CREDENTIALS HERE
# ==========================================
API_ID = 37403263
API_HASH = "52b4604b0bedc24cde5e816d5081057d"
BOT_TOKEN = "8748702858:AAGUMaAFS-AN3FUpZkMAm-ujDG0_eVBEqWA"
# ==========================================

app = Client("youtube_dl_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)

active_tasks = {}  

def format_bytes(size):
    if not size: return "0 B"
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size < 1024.0: return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} TB"

def make_progress_bar(current, total):
    if total == 0: return "[░░░░░░░░░░] 0%"
    percent = current / total
    filled = int(percent * 10)
    bar = '█' * filled + '░' * (10 - filled)
    return f"`[{bar}]` {percent*100:.1f}%"

async def progress_updater(status_msg: Message, task_id: int):
    last_text = ""
    while task_id in active_tasks:
        task = active_tasks[task_id]
        if task.get('cancel'):
            break
            
        current = task.get('current', 0)
        total = task.get('total', 1)
        status_type = task.get('status', 'Processing')
        
        if total > 0:
            bar = make_progress_bar(current, total)
            text = (f"**{status_type}**\n\n"
                    f"{bar}\n"
                    f"**Progress:** {format_bytes(current)} / {format_bytes(total)}")
        else:
            text = f"**{status_type}**\n\nSize: {format_bytes(current)} (Total unknown)"

        if text != last_text:
            try:
                await status_msg.edit_text(
                    text,
                    reply_markup=InlineKeyboardMarkup(
                        [[InlineKeyboardButton("❌ Cancel", callback_data=f"cancel_{task_id}")]]
                    )
                )
                last_text = text
            except Exception:
                pass
                
        await asyncio.sleep(2.5)

class CancelledError(Exception):
    pass

def yt_dlp_monitor(d, task_id):
    if task_id in active_tasks and active_tasks[task_id].get('cancel'):
        raise CancelledError("Download Cancelled")
        
    if d['status'] == 'downloading':
        downloaded = d.get('downloaded_bytes', 0)
        total = d.get('total_bytes') or d.get('total_bytes_estimate', 0)
        if task_id in active_tasks:
            active_tasks[task_id]['status'] = "📥 Downloading Video..."
            active_tasks[task_id]['current'] = downloaded
            active_tasks[task_id]['total'] = total

async def download_task(url, file_path, task_id, format_str='best'):
    def run_ytdlp():
        ydl_opts = {
            'format': format_str,
            'merge_output_format': 'mp4',
            'outtmpl': file_path,
            'writethumbnail': True,
            'noplaylist': True,
            'quiet': True,
            'postprocessor_args': ['-threads', '1'],
            'progress_hooks': [lambda d: yt_dlp_monitor(d, task_id)]
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            if ydl_opts.get('merge_output_format'):
                filename = filename.rsplit('.', 1)[0] + '.' + ydl_opts['merge_output_format']
            return filename, info
            
    return await asyncio.to_thread(run_ytdlp)

@app.on_callback_query(filters.regex(r"^cancel_(\d+)$"))
async def cancel_cb(client, callback_query: CallbackQuery):
    task_id = int(callback_query.matches[0].group(1))
    if task_id in active_tasks:
        active_tasks[task_id]['cancel'] = True
        await callback_query.answer("Cancelling task...", show_alert=True)
        try:
            await callback_query.message.edit_text("❌ **Task Cancelled by User**")
        except:
            pass
    else:
        await callback_query.answer("Task not found or already finished.", show_alert=True)

@app.on_message(filters.command("start"))
async def start_cmd(client: Client, message: Message):
    await message.reply_text("👋 **Welcome!** Send me any YouTube link to download with live progress.")

@app.on_message(filters.text & filters.regex(r"(?i)(https?://)?(www\.)?(youtube\.com|youtu\.be|youtube\.com/shorts/)"))
async def handle_yt(client: Client, message: Message):
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("1080p", callback_data="dl_1080"),
            InlineKeyboardButton("720p", callback_data="dl_720")
        ],
        [
            InlineKeyboardButton("480p", callback_data="dl_480"),
            InlineKeyboardButton("360p", callback_data="dl_360")
        ],
        [
            InlineKeyboardButton("🎵 Audio Only", callback_data="dl_audio")
        ]
    ])
    await message.reply_text("Select Video Quality:", reply_markup=keyboard, quote=True)

@app.on_callback_query(filters.regex(r"^dl_(.+)$"))
async def quality_cb(client, callback_query: CallbackQuery):
    quality = callback_query.matches[0].group(1)
    
    original_message = callback_query.message.reply_to_message
    if not original_message or not original_message.text:
        await callback_query.answer("Error: Couldn't find the original link.", show_alert=True)
        return
        
    url = original_message.text
    
    if quality == "audio":
        format_str = "bestaudio/best"
    elif quality == "1080":
        format_str = "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
    elif quality == "720":
        format_str = "bestvideo[height<=720]+bestaudio/best[height<=720]/best"
    elif quality == "480":
        format_str = "bestvideo[height<=480]+bestaudio/best[height<=480]/best"
    elif quality == "360":
        format_str = "bestvideo[height<=360]+bestaudio/best[height<=360]/best"
    else:
        format_str = "best"
        
    await callback_query.answer()
    
    status_msg = await callback_query.message.edit_text("⏳ Processing link...")
    task_id = original_message.id
    message = original_message
    
    if not os.path.exists("downloads"):
        os.makedirs("downloads")
        
    base_name = f"downloads/{message.chat.id}_{message.id}"
    file_path = f"{base_name}.%(ext)s"
    
    active_tasks[task_id] = {'status': '⏳ Initializing...', 'current': 0, 'total': 0, 'cancel': False}
    updater_task = asyncio.create_task(progress_updater(status_msg, task_id))
    
    video_file = None
    thumb_file = None
    upload_task = None
    
    try:
        video_file, info = await download_task(url, file_path, task_id, format_str)
        
        if active_tasks[task_id].get('cancel'):
            raise CancelledError("Cancelled")
            
        duration = info.get('duration', 0)
        width = info.get('width', 0)
        height = info.get('height', 0)
        title = info.get('title', 'Video')
        
        # Look for thumbnail
        for ext in ['jpg', 'webp', 'png']:
            possible_thumb = video_file.rsplit('.', 1)[0] + '.' + ext
            if os.path.exists(possible_thumb):
                thumb_file = possible_thumb
                if ext == 'webp':
                    try:
                        from PIL import Image
                        im = Image.open(thumb_file).convert("RGB")
                        jpg_thumb = video_file.rsplit('.', 1)[0] + '.jpg'
                        im.save(jpg_thumb, "JPEG")
                        thumb_file = jpg_thumb
                    except Exception as e:
                        print("Pillow conversion failed:", e)
                break
                
        active_tasks[task_id]['status'] = "📤 Uploading to Telegram..."
        active_tasks[task_id]['current'] = 0
        active_tasks[task_id]['total'] = os.path.getsize(video_file) if os.path.exists(video_file) else 0

        async def upload_progress(current, total):
            if task_id in active_tasks:
                active_tasks[task_id]['current'] = current
                active_tasks[task_id]['total'] = total

        if quality == "audio":
            upload_task = asyncio.create_task(
                message.reply_audio(
                    audio=video_file,
                    caption=f"**{title}**\n\nDownloaded by @Dhiraj67",
                    duration=duration,
                    thumb=thumb_file,
                    progress=upload_progress
                )
            )
        else:
            upload_task = asyncio.create_task(
                message.reply_video(
                    video=video_file,
                    caption=f"**{title}**\n\nDownloaded by @Dhiraj67",
                    duration=duration,
                    width=width,
                    height=height,
                    thumb=thumb_file,
                    supports_streaming=True,
                    progress=upload_progress
                )
            )
        
        # Wait for upload to complete or cancel
        while not upload_task.done():
            if task_id in active_tasks and active_tasks[task_id].get('cancel'):
                upload_task.cancel()
                break
            await asyncio.sleep(1)
            
        if task_id in active_tasks and active_tasks[task_id].get('cancel'):
            raise CancelledError("Cancelled")
            
        await upload_task
        await status_msg.delete()
        
    except CancelledError:
        pass 
    except Exception as e:
        if not str(e).startswith("Download Cancelled"):
            if not updater_task.done():
                updater_task.cancel()
            await status_msg.edit_text(f"❌ **Error:**\n`{str(e)}`")
    finally:
        if task_id in active_tasks:
            del active_tasks[task_id]
        if not updater_task.done():
            updater_task.cancel()
            
        # Safely remove files
        try:
            if video_file and os.path.exists(video_file):
                os.remove(video_file)
            if thumb_file and os.path.exists(thumb_file):
                os.remove(thumb_file)
            # Cleanup stray files
            for ext in ['webp', 'jpg', 'part', 'ytdl', 'mp4', 'webm', 'mkv', 'm4a']:
                possible = video_file.rsplit('.', 1)[0] + '.' + ext if video_file else f"{base_name}.{ext}"
                if os.path.exists(possible):
                    os.remove(possible)
        except:
            pass

if __name__ == "__main__":
    from keep_alive import keep_alive
    keep_alive()
    print("Bot is starting...")
    app.run()
