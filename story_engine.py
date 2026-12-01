import os
import json
import asyncio
from datetime import datetime, timezone, timedelta
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

# Fix for Pillow 10+ compatibility with MoviePy 1.0.3
if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.Resampling.LANCZOS

import numpy as np
from moviepy.editor import (
    VideoFileClip,
    ImageClip,
    AudioFileClip,
    CompositeVideoClip,
    concatenate_videoclips,
)

# ================= SECRETS & CONFIG =================
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
PRIMARY_AI = os.environ.get("PRIMARY_AI", "groq").strip().lower()  # Groq is #1 Primary

PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY", "").strip()
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()

ZERNIO_API_KEY = os.environ.get("ZERNIO_API_KEY", "").strip()
ZERNIO_TIKTOK_ID = os.environ.get("ZERNIO_TIKTOK_ID", "").strip()

WHAPI_TOKEN = os.environ.get("WHAPI_TOKEN", "").strip()
WHATSAPP_PHONE = os.environ.get("WHATSAPP_PHONE", "").strip()

MODE = os.environ.get("RUN_MODE", "upload").strip().lower()

W, H = 1080, 1920
WORK_DIR = "build_tmp"
QUEUE_FILE = "story_queue.json"
LOG_FILE = "daily_report_log.json"
os.makedirs(WORK_DIR, exist_ok=True)

PKT = timezone(timedelta(hours=5))

STORY_PROMPT = """
You are an elite viral TikTok storytelling scriptwriter for a USA audience.
Write an ultra-gripping, realistic, high-retention first-person betrayal/revenge/secret story split into Part 1 and Part 2.

MANDATORY HOOK & RETENTION RULES (DO NOT VIOLATE):
1. HOOK FROM THE VERY FIRST WORD (First 15 to 20 seconds = first 48 to 58 words of part_1):
   - Start mid-action with a jaw-dropping confession, shock, or discovery in the VERY FIRST SENTENCE (e.g., "I found a second phone hidden inside my husband's toolbox at three in the morning...").
   - NEVER use greetings, slow background, or boring intros. Every single sentence in the first 20 seconds must escalate tension so viewers cannot scroll past.
2. part_1 length: 85 to 95 words total (32 to 36 seconds spoken). End right at the highest point of suspense with: "Follow now because Part 2 drops in ninety minutes."
3. part_2 length: 85 to 95 words total (32 to 36 seconds spoken). Must start with "Part 2." followed immediately by an intense 15-second hook continuation, deliver a satisfying shocking twist, and end with: "What would you have done? Comment below and follow for tonight's next story."
4. Clean natural spoken English only (no brackets, no emojis, no sound-effect tags inside part_1 or part_2).

Return ONLY valid JSON with these exact keys:
{
  "title": "Short 4-word dramatic title",
  "image_prompt": "Dark moody cinematic scene matching the exact opening hook, vertical 9:16, dramatic shadows, photorealistic, no text",
  "search_keywords": ["keyword 1", "keyword 2", "keyword 3", "keyword 4", "keyword 5", "keyword 6"],
  "part_1": "Full spoken script for Part 1...",
  "part_2": "Full spoken script for Part 2...",
  "caption_p1": "Viral USA TikTok caption for Part 1 with #storytime #redditstories #fyp #viral #part1 #usa",
  "caption_p2": "Viral USA TikTok caption for Part 2 with #storytime #redditstories #fyp #viral #part2 #usa"
}
"""


def now_pkt():
    return datetime.now(PKT)


def now_pkt_str():
    return now_pkt().strftime("%Y-%m-%d (%A) %I:%M %p PKT")


def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


# ================= WHAPI.CLOUD WHATSAPP REPORT =================
def send_whapi_message(text_body):
    if not WHAPI_TOKEN or not WHATSAPP_PHONE:
        print("[WHAPI] WHAPI_TOKEN ya WHATSAPP_PHONE missing hai; report skip.")
        return False

    clean_phone = "".join(ch for ch in WHATSAPP_PHONE if ch.isdigit())
    url = "https://gate.whapi.cloud/messages/text"
    headers = {
        "Authorization": f"Bearer {WHAPI_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload = {"to": f"{clean_phone}@s.whatsapp.net", "body": text_body}
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=25)
        print(f"[WHAPI] Status: {r.status_code}")
        return r.ok
    except Exception as e:
        print(f"[WHAPI ERROR] {e}")
        return False


def fetch_zernio_all_posts():
    """Fetches all latest and older TikTok posts + views + timestamps from Zernio API."""
    if not ZERNIO_API_KEY or not ZERNIO_TIKTOK_ID:
        return []
    headers = {"Authorization": f"Bearer {ZERNIO_API_KEY}"}
    endpoints = [
        f"https://api.zernio.com/v1/posts?account_id={ZERNIO_TIKTOK_ID}&limit=100",
        f"https://api.zernio.com/v1/accounts/{ZERNIO_TIKTOK_ID}/posts?limit=100",
    ]
    for url in endpoints:
        try:
            r = requests.get(url, headers=headers, timeout=25)
            if r.ok:
                data = r.json()
                items = data if isinstance(data, list) else (data.get("data") or data.get("posts") or [])
                if items:
                    return items
        except Exception:
            continue
    return []


def format_iso_to_pkt(iso_str):
    if not iso_str:
        return "Unknown Date/Time"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(PKT)
        return dt.strftime("%d %b %Y (%a) — %I:%M %p PKT")
    except Exception:
        return str(iso_str)


def send_daily_report():
    logs = load_json(LOG_FILE, {"entries": [], "all_history": []})
    tonight_entries = logs.get("entries", [])
    history_entries = logs.get("all_history", [])
    zernio_posts = fetch_zernio_all_posts()

    lines = [
        "📊 *USMAN EDITS OFFICIAL — FULL TIKTOK ANALYTICS REPORT*",
        f"🕒 Generated: {now_pkt_str()}",
        "━━━━━━━━━━━━━━━━━━━━",
    ]

    if zernio_posts:
        total_views = 0
        post_lines = []
        for idx, p in enumerate(zernio_posts, 1):
            metrics = p.get("metrics") or p.get("analytics") or {}
            views = int(metrics.get("views") or p.get("views") or p.get("view_count") or 0)
            total_views += views
            cap = (p.get("caption") or p.get("title") or "Untitled Post").split("#")[0].strip()[:42]
            raw_dt = p.get("published_at") or p.get("created_at") or p.get("scheduled_at") or ""
            dt_pkt = format_iso_to_pkt(raw_dt)
            post_lines.append(
                f"{idx}. 🎬 *{cap}*\n"
                f"   👁️ Views: *{views:,}* | 📅 {dt_pkt}"
            )

        lines.append(f"📦 *Total TikTok Posts:* {len(zernio_posts)}")
        lines.append(f"🔥 *Total Combined Views:* {total_views:,}")
        lines.append("━━━━━━━━━━━━━━━━━━━━")
        lines.append("*ALL POSTS (LATEST TO OLDEST):*")
        lines.extend(post_lines[:35])
    else:
        combined = history_entries if history_entries else tonight_entries
        ok_list = [e for e in combined if e.get("status") == "POSTED"]
        lines.append(f"📦 *Total Recorded Posts:* {len(ok_list)}")
        lines.append(f"🌙 *Tonight's Runs:* {len(tonight_entries)}")
        lines.append("━━━━━━━━━━━━━━━━━━━━")
        if not combined:
            lines.append("Abhi tak koi post record nahi hui.")
        else:
            for idx, item in enumerate(reversed(combined[-30:]), 1):
                icon = "✅" if item.get("status") == "POSTED" else "❌"
                views_txt = f" | 👁️ Views: {item.get('views', 0)}" if "views" in item else ""
                lines.append(
                    f"{idx}. {icon} *{item.get('title')}* ({item.get('part')}){views_txt}\n"
                    f"   📅 {item.get('time')} | ⏱ {item.get('duration')}s"
                )

    lines.append("━━━━━━━━━━━━━━━━━━━━")
    lines.append("🚀 Next USA Peak Cycle: Tonight 6:00 PM PKT")

    if send_whapi_message("\n".join(lines)):
        logs["entries"] = []
        save_json(LOG_FILE, logs)


# ================= TRIPLE AI ENGINE: GROQ #1 + GEMINI + POLLINATIONS =================
def parse_clean_json(raw_text):
    txt = raw_text.strip()
    if txt.startswith("```"):
        parts = txt.split("```")
        txt = parts[1] if len(parts) > 1 else txt
        if txt.startswith("json"):
            txt = txt[4:]
    return json.loads(txt.strip())


def call_groq_story():
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY not set")

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }

    candidate_models = ["openai/gpt-oss-120b", "llama-3.1-8b-instant", "qwen/qwen3-32b"]
    try:
        m_resp = requests.get("https://api.groq.com/openai/v1/models", headers=headers, timeout=15)
        if m_resp.ok:
            available = [
                m["id"]
                for m in m_resp.json().get("data", [])
                if not any(x in m["id"].lower() for x in ["whisper", "guard", "tts", "embed"])
            ]
            if available:
                preferred = [m for m in available if "70b" in m or "gpt" in m or "llama" in m]
                candidate_models = (preferred + available)[:5]
    except Exception:
        pass

    last_err = None
    for model_name in candidate_models:
        try:
            payload = {
                "model": model_name,
                "messages": [{"role": "user", "content": STORY_PROMPT}],
                "response_format": {"type": "json_object"},
                "temperature": 0.92,
            }
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=45,
            )
            resp.raise_for_status()
            raw = resp.json()["choices"][0]["message"]["content"]
            data = parse_clean_json(raw)
            data["ai_used"] = f"Groq ({model_name})"
            return data
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"Groq models failed: {last_err}")


def call_gemini_story():
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY not set")

    candidate_models = ["gemini-3-flash-preview", "gemini-2.5-pro", "gemini-2.0-flash"]
    try:
        m_resp = requests.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}",
            timeout=15,
        )
        if m_resp.ok:
            available = [
                m["name"].replace("models/", "")
                for m in m_resp.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])
                and ("flash" in m["name"] or "pro" in m["name"])
            ]
            if available:
                candidate_models = available[:4]
    except Exception:
        pass

    last_err = None
    for model_name in candidate_models:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
            payload = {
                "contents": [{"parts": [{"text": STORY_PROMPT}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9},
            }
            resp = requests.post(url, json=payload, timeout=45)
            resp.raise_for_status()
            raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            data = parse_clean_json(raw)
            data["ai_used"] = f"Gemini ({model_name})"
            return data
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"Gemini models failed: {last_err}")


def call_pollinations_story():
    resp = requests.post(
        "https://text.pollinations.ai/openai",
        json={
            "model": "openai",
            "messages": [{"role": "user", "content": STORY_PROMPT}],
            "response_format": {"type": "json_object"},
        },
        timeout=50,
    )
    resp.raise_for_status()
    raw = resp.json()["choices"][0]["message"]["content"]
    data = parse_clean_json(raw)
    data["ai_used"] = "Pollinations-AI"
    return data


def generate_viral_two_part_story():
    providers = (
        [call_groq_story, call_gemini_story, call_pollinations_story]
        if PRIMARY_AI == "groq"
        else [call_gemini_story, call_groq_story, call_pollinations_story]
    )
    last_err = None
    for fn in providers:
        try:
            story = fn()
            print(f"[AI SCRIPT] Generated via {story.get('ai_used')}: {story.get('title')}")
            return story
        except Exception as e:
            print(f"[AI FALLBACK] {fn.__name__} failed ({e}), trying next AI...")
            last_err = e
    raise RuntimeError(f"All AI providers failed: {last_err}")


# ================= VOICEOVER + SYNCED CAPTIONS =================
async def generate_voice_and_subtitles(script_text, out_audio_path):
    voice = "en-US-AndrewNeural"
    communicate = edge_tts.Communicate(script_text, voice, rate="+5%", pitch="-2Hz")

    word_events = []
    with open(out_audio_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                word_events.append((start_s, start_s + dur_s, chunk["text"]))

    audio = AudioFileClip(out_audio_path)
    total_dur = audio.duration
    audio.close()

    timed_chunks = []
    if word_events:
        for i in range(0, len(word_events), 3):
            grp = word_events[i : i + 3]
            st = grp[0][0]
            en = grp[-1][1]
            phrase = " ".join(w[2] for w in grp).upper()
            timed_chunks.append((st, max(st + 0.25, en), phrase))
    else:
        words = script_text.split()
        groups = [" ".join(words[i : i + 3]).upper() for i in range(0, len(words), 3)]
        step = total_dur / max(1, len(groups))
        for idx, g in enumerate(groups):
            timed_chunks.append((idx * step, (idx + 1) * step, g))

    return timed_chunks, total_dur


# ================= VISUALS: POLLINATIONS + PEXELS + PIXABAY =================
def fetch_pollinations_hook_image(image_prompt, out_path):
    encoded = requests.utils.quote(f"{image_prompt}, vertical 9:16, cinematic lighting, 8k, photorealistic")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1080&height=1920&nologo=false"
    try:
        r = requests.get(url, timeout=45)
        if r.ok and len(r.content) > 5000:
            with open(out_path, "wb") as f:
                f.write(r.content)
            im = Image.open(out_path).convert("RGB")
            im = ImageEnhance.Brightness(im).enhance(0.82)
            im.save(out_path, quality=92)
            return out_path
    except Exception as e:
        print(f"[POLLINATIONS WARN] {e}")
    return None


def fetch_pexels_and_pixabay_clips(keywords, needed=7):
    clips = []
    headers = {"Authorization": PEXELS_API_KEY} if PEXELS_API_KEY else {}

    for kw in keywords:
        if len(clips) >= needed:
            break

        if PEXELS_API_KEY:
            try:
                r = requests.get(
                    "https://api.pexels.com/videos/search",
                    headers=headers,
                    params={"query": kw, "orientation": "portrait", "per_page": 4},
                    timeout=20,
                )
                if r.ok:
                    for v in r.json().get("videos", []):
                        vfiles = v.get("video_files", [])
                        best = next((f for f in vfiles if f.get("width", 0) >= 720 and f.get("file_type") == "video/mp4"), None)
                        if not best and vfiles:
                            best = vfiles[0]
                        if best and best.get("link"):
                            out_f = os.path.join(WORK_DIR, f"px_{len(clips)}.mp4")
                            vr = requests.get(best["link"], timeout=40)
                            if vr.ok and len(vr.content) > 50000:
                                with open(out_f, "wb") as f:
                                    f.write(vr.content)
                                clips.append(out_f)
                                break
            except Exception as e:
                print(f"[PEXELS WARN] {e}")

        if len(clips) < needed and PIXABAY_API_KEY:
            try:
                r = requests.get(
                    "https://pixabay.com/api/videos/",
                    params={"key": PIXABAY_API_KEY, "q": kw, "per_page": 4},
                    timeout=20,
                )
                if r.ok:
                    for hit in r.json().get("hits", []):
                        vurl = hit.get("videos", {}).get("medium", {}).get("url")
                        if vurl:
                            out_f = os.path.join(WORK_DIR, f"pb_{len(clips)}.mp4")
                            vr = requests.get(vurl, timeout=40)
                            if vr.ok and len(vr.content) > 50000:
                                with open(out_f, "wb") as f:
                                    f.write(vr.content)
                                clips.append(out_f)
                                break
            except Exception as e:
                print(f"[PIXABAY WARN] {e}")

    return clips


# ================= VIRAL YELLOW BOLD SUBTITLE RENDERER =================
def render_yellow_caption_png(text_str):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font = None
    for fp in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]:
        if os.path.exists(fp):
            font = ImageFont.truetype(fp, 94)
            break
    if not font:
        font = ImageFont.load_default()

    words = text_str.split()
    if len(words) >= 3:
        mid = len(words) // 2
        lines = [" ".join(words[:mid]), " ".join(words[mid:])]
    else:
        lines = [text_str]

    y = int(H * 0.44)
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x = (W - tw) // 2

        for dx in range(-7, 8, 2):
            for dy in range(-7, 8, 2):
                draw.text((x + dx, y + dy), line, font=font, fill=(0, 0, 0, 255))
        draw.text((x, y), line, font=font, fill=(255, 228, 0, 255))
        y += th + 24

    return np.array(img)


def assemble_video(audio_path, timed_chunks, total_dur, hook_img_path, stock_clips, out_mp4):
    visual_segments = []
    rem = total_dur

    if hook_img_path and os.path.exists(hook_img_path):
        d0 = min(4.5, rem)
        ic = (
            ImageClip(hook_img_path)
            .resize((W, H))
            .resize(lambda t: 1.0 + 0.03 * t)
            .set_position("center")
            .set_duration(d0)
        )
        visual_segments.append(ic)
        rem -= d0

    idx = 0
    while rem > 0.15 and stock_clips:
        clip_file = stock_clips[idx % len(stock_clips)]
        idx += 1
        try:
            vc = VideoFileClip(clip_file).without_audio()
            vc = vc.resize(height=H)
            if vc.w < W:
                vc = vc.resize(width=W)
            vc = vc.crop(x_center=vc.w / 2, y_center=vc.h / 2, width=W, height=H)
            vc = vc.fl_image(lambda frame: (frame * 0.80).astype("uint8"))
            cut = min(3.2, vc.duration, rem)
            visual_segments.append(vc.subclip(0, cut))
            rem -= cut
        except Exception:
            if idx > len(stock_clips) * 3:
                break

    if not visual_segments:
        raise RuntimeError("No stock clips or AI image loaded to assemble video!")

    bg = concatenate_videoclips(visual_segments, method="compose").set_duration(total_dur)

    layers = [bg]
    for st, en, txt in timed_chunks:
        dur = max(0.2, en - st)
        arr = render_yellow_caption_png(txt)
        layers.append(ImageClip(arr).set_start(st).set_duration(dur))

    audio = AudioFileClip(audio_path)
    final = CompositeVideoClip(layers, size=(W, H)).set_audio(audio).set_duration(total_dur)
    final.write_videofile(out_mp4, fps=30, codec="libx264", audio_codec="aac", threads=4, logger=None)

    audio.close()
    final.close()
    return out_mp4


# ================= ZERNIO TIKTOK PUBLISHER =================
def publish_via_zernio(video_path, caption_text):
    if not ZERNIO_API_KEY or not ZERNIO_TIKTOK_ID:
        raise RuntimeError("ZERNIO_API_KEY or ZERNIO_TIKTOK_ID missing in GitHub Secrets!")

    headers = {"Authorization": f"Bearer {ZERNIO_API_KEY}"}

    with open(video_path, "rb") as vf:
        up = requests.post(
            "https://api.zernio.com/v1/media/upload",
            headers=headers,
            files={"file": (os.path.basename(video_path), vf, "video/mp4")},
            timeout=90,
        )
    up.raise_for_status()
    up_json = up.json()
    media_url = up_json.get("url") or up_json.get("media_url") or up_json.get("data", {}).get("url")

    post_body = {
        "account_id": ZERNIO_TIKTOK_ID,
        "platform": "tiktok",
        "caption": caption_text,
        "media_url": media_url,
        "privacy_level": "PUBLIC_TO_EVERYONE",
    }
    res = requests.post(
        "https://api.zernio.com/v1/posts",
        headers={**headers, "Content-Type": "application/json"},
        json=post_body,
        timeout=60,
    )
    res.raise_for_status()
    print(f"[ZERNIO] Posted successfully to TikTok ID {ZERNIO_TIKTOK_ID}!")
    return res.json()


# ================= 1.5-HOUR SEQUENTIAL RUNNER =================
async def run_scheduled_slot():
    queue = load_json(QUEUE_FILE, {"pending_part_2": None, "story_counter": 0})
    logs = load_json(LOG_FILE, {"entries": [], "all_history": []})

    if queue.get("pending_part_2"):
        job = queue["pending_part_2"]
        part_label = "Part 2"
        title = job["title"]
        script = job["part_2"]
        caption = job["caption_p2"]
        img_prompt = job["image_prompt"]
        keywords = job["search_keywords"]
        ai_used = job.get("ai_used", "Groq")
        queue["pending_part_2"] = None
    else:
        story = generate_viral_two_part_story()
        queue["story_counter"] = queue.get("story_counter", 0) + 1
        part_label = "Part 1"
        title = story["title"]
        script = story["part_1"]
        caption = story["caption_p1"]
        img_prompt = story["image_prompt"]
        keywords = story.get("search_keywords", ["dark street night", "rain window", "stressed man"])
        ai_used = story.get("ai_used", "Groq")
        queue["pending_part_2"] = story

    print(f"[SLOT START] {now_pkt_str()} | {title} — {part_label} (via {ai_used})")

    audio_f = os.path.join(WORK_DIR, "voice.mp3")
    hook_img_f = os.path.join(WORK_DIR, "hook.jpg")
    out_mp4 = os.path.join(WORK_DIR, "final_episode.mp4")

    try:
        chunks, dur = await generate_voice_and_subtitles(script, audio_f)
        hook_img = fetch_pollinations_hook_image(img_prompt, hook_img_f)
        stocks = fetch_pexels_and_pixabay_clips(keywords, needed=7)
        assemble_video(audio_f, chunks, dur, hook_img, stocks, out_mp4)
        publish_via_zernio(out_mp4, caption)

        save_json(QUEUE_FILE, queue)
        record = {
            "title": title,
            "part": part_label,
            "ai_used": ai_used,
            "status": "POSTED",
            "duration": int(dur),
            "time": now_pkt_str(),
        }
        logs["entries"].append(record)
        logs.setdefault("all_history", []).append(record)
        save_json(LOG_FILE, logs)
        print(f"[DONE] {title} ({part_label}) posted & queue updated!")

    except Exception as e:
        err_rec = {
            "title": title,
            "part": part_label,
            "ai_used": ai_used,
            "status": "FAILED",
            "duration": 0,
            "time": now_pkt_str(),
            "error": str(e),
        }
        logs["entries"].append(err_rec)
        logs.setdefault("all_history", []).append(err_rec)
        save_json(LOG_FILE, logs)
        raise


if __name__ == "__main__":
    if MODE == "report":
        send_daily_report()
    else:
        asyncio.run(run_scheduled_slot())
