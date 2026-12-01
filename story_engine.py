import os
import json
import asyncio
import subprocess
from datetime import datetime, timezone, timedelta
import requests
import edge_tts

# ================= SECRETS & CONFIG =================
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
PRIMARY_AI = os.environ.get("PRIMARY_AI", "groq").strip().lower()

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
   - Start mid-action with a jaw-dropping confession, shock, or discovery in the VERY FIRST SENTENCE.
   - NEVER use greetings, slow background, or boring intros. Every single sentence in the first 20 seconds must escalate tension so viewers cannot scroll past.
2. part_1 length: 85 to 95 words total (32 to 36 seconds spoken). End right at the highest point of suspense with: "Follow now because Part 2 drops in ninety minutes."
3. part_2 length: 85 to 95 words total (32 to 36 seconds spoken). Must start with "Part 2." followed immediately by an intense 15-second hook continuation, deliver a satisfying shocking twist, and end with: "What would you have done? Comment below and follow for tonight's next story."
4. Clean natural spoken English only (no brackets, no emojis, no sound-effect tags inside part_1 or part_2).

Return ONLY a single JSON object (NOT a list) with these exact keys:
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


def run_cmd(cmd):
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg error: {res.stderr[-400:]}")
    return res.stdout


def get_media_duration(file_path):
    out = run_cmd([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        file_path,
    ])
    return float(out.strip())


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
    if not ZERNIO_API_KEY or not ZERNIO_TIKTOK_ID:
        return []
    headers = {"Authorization": f"Bearer {ZERNIO_API_KEY}"}
    endpoints = [
        f"https://api.zernio.com/v1/posts?accountId={ZERNIO_TIKTOK_ID}&limit=100",
        f"https://api.zernio.com/v1/posts?account_id={ZERNIO_TIKTOK_ID}&limit=100",
        "https://api.zernio.com/v1/posts?limit=100",
    ]
    for url in endpoints:
        try:
            r = requests.get(url, headers=headers, timeout=20)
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
            cap = (p.get("content") or p.get("caption") or p.get("title") or "Untitled Post").split("#")[0].strip()[:42]
            raw_dt = p.get("publishedAt") or p.get("published_at") or p.get("createdAt") or p.get("created_at") or ""
            dt_pkt = format_iso_to_pkt(raw_dt)
            status_tag = p.get("status", "published").upper()
            post_lines.append(
                f"{idx}. 🎬 *{cap}* [{status_tag}]\n"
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
                lines.append(
                    f"{idx}. {icon} *{item.get('title')}* ({item.get('part')})\n"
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
    parsed = json.loads(txt.strip())
    if isinstance(parsed, list):
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        raise ValueError("AI response is not a JSON dict")
    return parsed


def call_groq_story():
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY not set")
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}

    candidate_models = ["llama-3.1-8b-instant", "openai/gpt-oss-120b", "qwen/qwen3-32b"]
    try:
        m_resp = requests.get("https://api.groq.com/openai/v1/models", headers=headers, timeout=15)
        if m_resp.ok:
            available = [
                m["id"]
                for m in m_resp.json().get("data", [])
                if not any(x in m["id"].lower() for x in ["whisper", "guard", "tts", "embed"])
            ]
            if available:
                preferred = [m for m in available if "70b" in m or "llama" in m or "gpt" in m]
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
                timeout=30,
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
    for model_name in ["gemini-3-flash-preview", "gemini-2.5-pro", "gemini-2.0-flash"]:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
            payload = {
                "contents": [{"parts": [{"text": STORY_PROMPT}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9},
            }
            resp = requests.post(url, json=payload, timeout=30)
            resp.raise_for_status()
            raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            data = parse_clean_json(raw)
            data["ai_used"] = f"Gemini ({model_name})"
            return data
        except Exception:
            continue
    raise RuntimeError("Gemini models failed")


def call_pollinations_story():
    resp = requests.post(
        "https://text.pollinations.ai/openai",
        json={
            "model": "openai",
            "messages": [{"role": "user", "content": STORY_PROMPT}],
            "response_format": {"type": "json_object"},
        },
        timeout=35,
    )
    resp.raise_for_status()
    data = parse_clean_json(resp.json()["choices"][0]["message"]["content"])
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
            print(f"[1/5 AI SCRIPT] Generated via {story.get('ai_used')}: {story.get('title')}")
            return story
        except Exception as e:
            print(f"[AI FALLBACK] {fn.__name__} failed ({e})")
            last_err = e
    raise RuntimeError(f"All AI providers failed: {last_err}")


# ================= VOICEOVER + ASS SUBTITLE FILE =================
def format_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


async def generate_voice_and_ass(script_text, out_audio_path, out_ass_path):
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

    total_dur = get_media_duration(out_audio_path)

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

    ass_header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ViralYellow,DejaVu Sans,88,&H0000E4FF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,5,60,60,80,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events_lines = []
    for st, en, txt in timed_chunks:
        clean_txt = txt.replace("{", "").replace("}", "").replace("\n", " ")
        words = clean_txt.split()
        if len(words) >= 3:
            mid = len(words) // 2
            clean_txt = " ".join(words[:mid]) + r"\N" + " ".join(words[mid:])
        events_lines.append(
            f"Dialogue: 0,{format_ass_time(st)},{format_ass_time(en)},ViralYellow,,0,0,0,,{clean_txt}"
        )

    with open(out_ass_path, "w", encoding="utf-8") as f:
        f.write(ass_header + "\n".join(events_lines) + "\n")

    print(f"[2/5 VOICE & CAPTIONS] Audio ready ({total_dur:.1f}s)")
    return total_dur


# ================= VISUALS: POLLINATIONS + PEXELS + PIXABAY =================
def fetch_pollinations_hook_image(image_prompt, out_path):
    encoded = requests.utils.quote(f"{image_prompt}, vertical 9:16, cinematic lighting, photorealistic")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1080&height=1920&nologo=false"
    try:
        r = requests.get(url, timeout=25)
        if r.ok and len(r.content) > 5000:
            with open(out_path, "wb") as f:
                f.write(r.content)
            return out_path
    except Exception as e:
        print(f"[POLLINATIONS WARN] {e}")
    return None


def fetch_pexels_and_pixabay_clips(keywords, needed=6):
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
                    params={"query": kw, "orientation": "portrait", "per_page": 3},
                    timeout=15,
                )
                if r.ok:
                    for v in r.json().get("videos", []):
                        vfiles = v.get("video_files", [])
                        best = next((f for f in vfiles if 720 <= f.get("width", 0) <= 1080 and f.get("file_type") == "video/mp4"), None)
                        if not best and vfiles:
                            best = vfiles[0]
                        if best and best.get("link"):
                            out_f = os.path.join(WORK_DIR, f"px_{len(clips)}.mp4")
                            vr = requests.get(best["link"], timeout=25)
                            if vr.ok and len(vr.content) > 50000:
                                with open(out_f, "wb") as f:
                                    f.write(vr.content)
                                clips.append(out_f)
                                break
            except Exception:
                pass

        if len(clips) < needed and PIXABAY_API_KEY:
            try:
                r = requests.get(
                    "https://pixabay.com/api/videos/",
                    params={"key": PIXABAY_API_KEY, "q": kw, "per_page": 3},
                    timeout=15,
                )
                if r.ok:
                    for hit in r.json().get("hits", []):
                        vurl = hit.get("videos", {}).get("medium", {}).get("url")
                        if vurl:
                            out_f = os.path.join(WORK_DIR, f"pb_{len(clips)}.mp4")
                            vr = requests.get(vurl, timeout=25)
                            if vr.ok and len(vr.content) > 50000:
                                with open(out_f, "wb") as f:
                                    f.write(vr.content)
                                clips.append(out_f)
                                break
            except Exception:
                pass

    print(f"[3/5 VISUALS] Downloaded {len(clips)} stock clips")
    return clips


# ================= ULTRA-FAST NATIVE FFMPEG ASSEMBLY (< 3.8 MB) =================
def assemble_video_ffmpeg(audio_path, ass_path, total_dur, hook_img_path, stock_clips, out_mp4):
    seg_files = []
    rem = total_dur
    seg_idx = 0

    if hook_img_path and os.path.exists(hook_img_path):
        d0 = min(4.5, rem)
        seg0 = os.path.join(WORK_DIR, f"seg_{seg_idx}.mp4")
        run_cmd([
            "ffmpeg", "-y", "-loop", "1", "-t", f"{d0:.2f}", "-i", hook_img_path,
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=brightness=-0.08,fps=24,format=yuv420p",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", seg0,
        ])
        seg_files.append(seg0)
        seg_idx += 1
        rem -= d0

    clip_cursor = 0
    while rem > 0.2 and stock_clips:
        src = stock_clips[clip_cursor % len(stock_clips)]
        clip_cursor += 1
        cut = min(3.3, rem)
        seg_out = os.path.join(WORK_DIR, f"seg_{seg_idx}.mp4")
        try:
            run_cmd([
                "ffmpeg", "-y", "-stream_loop", "-1", "-t", f"{cut:.2f}", "-i", src,
                "-an",
                "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=brightness=-0.10,fps=24,format=yuv420p",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", seg_out,
            ])
            seg_files.append(seg_out)
            seg_idx += 1
            rem -= cut
        except Exception:
            if clip_cursor > len(stock_clips) * 2:
                break

    if not seg_files:
        raise RuntimeError("No video segments created!")

    concat_txt = os.path.join(WORK_DIR, "concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        for sf in seg_files:
            f.write(f"file '{os.path.abspath(sf)}'\n")

    ass_escaped = os.path.abspath(ass_path).replace("\\", "/").replace(":", "\\:")
    run_cmd([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", concat_txt,
        "-i", audio_path,
        "-vf", f"ass='{ass_escaped}'",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
        "-maxrate", "750k", "-bufsize", "1500k",
        "-c:a", "aac", "-b:a", "64k",
        "-movflags", "+faststart",
        "-shortest", out_mp4,
    ])
    size_mb = os.path.getsize(out_mp4) / (1024 * 1024)
    print(f"[4/5 RENDER COMPLETE] Built {out_mp4} ({size_mb:.2f} MB) in fast native FFmpeg!")
    return out_mp4


# ================= ZERNIO TIKTOK PUBLISHER (MULTI-ENDPOINT + LIVE PUBLISH) =================
def upload_media_to_zernio(video_path, headers):
    # Try standard Zernio media endpoints in order
    for ep in [
        "https://api.zernio.com/v1/media/upload",
        "https://api.zernio.com/v1/media",
    ]:
        try:
            with open(video_path, "rb") as vf:
                up = requests.post(
                    ep,
                    headers=headers,
                    files={"file": (os.path.basename(video_path), vf, "video/mp4")},
                    timeout=60,
                )
            print(f"[ZERNIO UPLOAD TRY {ep}] Status: {up.status_code}")
            if up.ok:
                up_json = up.json()
                print(f"[ZERNIO UPLOAD JSON] {json.dumps(up_json)[:300]}")
                url = (
                    up_json.get("url")
                    or up_json.get("media_url")
                    or up_json.get("fileUrl")
                    or up_json.get("data", {}).get("url")
                )
                if url:
                    return url
        except Exception as e:
            print(f"[ZERNIO UPLOAD WARN {ep}] {e}")

    # Fallback: upload to tmpfiles.org to get a direct public MP4 URL for Zernio
    print("[ZERNIO FALLBACK] Uploading to temporary CDN host for direct URL...")
    with open(video_path, "rb") as vf:
        tr = requests.post("https://tmpfiles.org/api/v1/upload", files={"file": vf}, timeout=60)
    tr.raise_for_status()
    raw_url = tr.json()["data"]["url"]
    direct_url = raw_url.replace("tmpfiles.org/", "tmpfiles.org/dl/")
    print(f"[ZERNIO FALLBACK URL] {direct_url}")
    return direct_url


def publish_via_zernio(video_path, caption_text):
    if not ZERNIO_API_KEY or not ZERNIO_TIKTOK_ID:
        raise RuntimeError("ZERNIO_API_KEY or ZERNIO_TIKTOK_ID missing in GitHub Secrets!")

    headers = {"Authorization": f"Bearer {ZERNIO_API_KEY}"}
    size_mb = os.path.getsize(video_path) / (1024 * 1024)
    print(f"[5/5 ZERNIO 1/2] Uploading MP4 ({size_mb:.2f} MB)...")

    media_url = upload_media_to_zernio(video_path, headers)
    print(f"[5/5 ZERNIO 2/2] Publishing NOW to TikTok ID {ZERNIO_TIKTOK_ID}...")

    post_body = {
        "content": caption_text,
        "caption": caption_text,
        "publishNow": True,
        "status": "published",
        "media_url": media_url,
        "mediaItems": [
            {
                "type": "video",
                "url": media_url,
            }
        ],
        "platforms": [
            {
                "platform": "tiktok",
                "accountId": ZERNIO_TIKTOK_ID,
                "platformSpecificData": {
                    "privacyLevel": "PUBLIC_TO_EVERYONE",
                    "allowComment": True,
                    "allowDuet": True,
                    "allowStitch": True,
                },
            }
        ],
    }

    res = requests.post(
        "https://api.zernio.com/v1/posts",
        headers={**headers, "Content-Type": "application/json"},
        json=post_body,
        timeout=45,
    )
    print(f"[ZERNIO POST RESPONSE ({res.status_code})] {res.text[:500]}")
    if not res.ok:
        raise RuntimeError(f"Zernio post failed ({res.status_code}): {res.text[:300]}")

    print(f"[ZERNIO SUCCESS] Published live to TikTok ({ZERNIO_TIKTOK_ID})!")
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
    ass_f = os.path.join(WORK_DIR, "captions.ass")
    hook_img_f = os.path.join(WORK_DIR, "hook.jpg")
    out_mp4 = os.path.join(WORK_DIR, "final_episode.mp4")

    try:
        dur = await generate_voice_and_ass(script, audio_f, ass_f)
        hook_img = fetch_pollinations_hook_image(img_prompt, hook_img_f)
        stocks = fetch_pexels_and_pixabay_clips(keywords, needed=6)
        assemble_video_ffmpeg(audio_f, ass_f, dur, hook_img, stocks, out_mp4)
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
