import os
import re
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

# Comma-separated TikTok usernames for the daily analytics report (e.g. "osmaneditsofficial,funnysquadofficial3")
TIKTOK_USERNAMES = os.environ.get("TIKTOK_USERNAMES", "osmaneditsofficial").strip()

MODE = os.environ.get("RUN_MODE", "upload").strip().lower()

WORK_DIR = "build_tmp"
QUEUE_FILE = "story_queue.json"
LOG_FILE = "daily_report_log.json"
os.makedirs(WORK_DIR, exist_ok=True)

PKT = timezone(timedelta(hours=5))

STORY_PROMPT = """
Write a viral, ultra-gripping first-person TikTok drama/betrayal/revenge story for a USA audience split into Part 1 and Part 2.
RULES:
1. FIRST WORD HOOK: Start mid-action with a shocking discovery in the very first sentence (first 15-20 seconds = 48-55 words must be pure suspense).
2. part_1: 80-90 words (~30s spoken), ends on a cliffhanger: "Follow now because Part 2 drops in ninety minutes."
3. part_2: 80-90 words (~30s spoken), starts with "Part 2." + immediate hook, shocking twist, ends with: "What would you have done? Comment below and follow for tonight's next story."
4. Clean spoken English only (no brackets/emojis).

Return ONLY a JSON object:
{
  "title": "Short 4-word dramatic title",
  "image_prompt": "Dramatic cinematic close-up portrait of a shocked woman or mysterious dramatic scene matching the hook, glowing warm rim lighting, high contrast, vertical 9:16, photorealistic, no text",
  "search_keywords": ["woman shocked dark room", "mysterious hallway night", "man looking at phone dark", "rain window city night"],
  "part_1": "Spoken text Part 1...",
  "part_2": "Spoken text Part 2...",
  "caption_p1": "Viral USA TikTok caption Part 1 #storytime #redditstories #fyp #viral #part1 #usa",
  "caption_p2": "Viral USA TikTok caption Part 2 #storytime #redditstories #fyp #viral #part2 #usa"
}
"""


def now_pkt():
    return datetime.now(PKT)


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
        raise RuntimeError(f"FFmpeg error: {res.stderr[-350:]}")
    return res.stdout


def get_duration(path):
    out = run_cmd([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ])
    return float(out.strip())


# ================= EXACT SCREENSHOT WHAPI.CLOUD ANALYTICS REPORT =================
def send_whapi_message(text_body):
    if not WHAPI_TOKEN or not WHATSAPP_PHONE:
        print("[WHAPI] Missing WHAPI_TOKEN or WHATSAPP_PHONE")
        return False
    clean_phone = "".join(ch for ch in WHATSAPP_PHONE if ch.isdigit())
    try:
        r = requests.post(
            "https://gate.whapi.cloud/messages/text",
            headers={"Authorization": f"Bearer {WHAPI_TOKEN}", "Content-Type": "application/json"},
            json={"to": f"{clean_phone}@s.whatsapp.net", "body": text_body},
            timeout=20,
        )
        print(f"[WHAPI] Status: {r.status_code}")
        return r.ok
    except Exception as e:
        print(f"[WHAPI ERROR] {e}")
        return False


def scrape_tiktok_public_stats(username):
    """Fetches Followers, Likes, Videos count and all public posts (views + exact PKT timestamp)."""
    uname = username.lstrip("@").strip()
    url = f"https://www.tiktok.com/@{uname}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    stats = {"followers": 0, "likes": 0, "videos": 0, "posts": []}
    try:
        r = requests.get(url, headers=headers, timeout=20)
        if not r.ok:
            return stats
        html = r.text
        m = re.search(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">(.*?)</script>', html)
        if not m:
            return stats
        data = json.loads(m.group(1))
        scope = data.get("__DEFAULT_SCOPE__", {})
        user_detail = scope.get("webapp.user-detail", {}).get("userInfo", {})
        ustats = user_detail.get("stats", {})
        stats["followers"] = int(ustats.get("followerCount", 0))
        stats["likes"] = int(ustats.get("heartCount", 0))
        stats["videos"] = int(ustats.get("videoCount", 0))

        # Extract video items if embedded in initial hydration payload
        item_module = scope.get("webapp.video-detail") or {}
        raw_items = re.findall(r'"id":"(\d{15,22})".*?"createTime":"?(\d{9,12})"?.*?"playCount":(\d+)', html)
        seen_ids = set()
        extracted = []
        for vid_id, ctime, pcount in raw_items:
            if vid_id in seen_ids:
                continue
            seen_ids.add(vid_id)
            dt_pkt = datetime.fromtimestamp(int(ctime), tz=timezone.utc).astimezone(PKT)
            extracted.append({
                "ts": int(ctime),
                "views": int(pcount),
                "time_str": dt_pkt.strftime("%d %b, %I:%M %p PKT"),
            })
        extracted.sort(key=lambda x: x["ts"])
        stats["posts"] = extracted
    except Exception as e:
        print(f"[TIKTOK STATS WARN @{uname}] {e}")
    return stats


def fetch_zernio_posts_fallback():
    if not ZERNIO_API_KEY or not ZERNIO_TIKTOK_ID:
        return []
    try:
        r = requests.get(
            f"https://api.zernio.com/v1/posts?accountId={ZERNIO_TIKTOK_ID}&limit=100",
            headers={"Authorization": f"Bearer {ZERNIO_API_KEY}"},
            timeout=15,
        )
        if r.ok:
            d = r.json()
            items = d if isinstance(d, list) else (d.get("data") or d.get("posts") or [])
            out = []
            for p in items:
                m = p.get("metrics") or p.get("analytics") or {}
                v = int(m.get("views") or p.get("views") or 0)
                raw_dt = p.get("publishedAt") or p.get("createdAt") or ""
                try:
                    dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00")).astimezone(PKT)
                    ts = int(dt.timestamp())
                    t_str = dt.strftime("%d %b, %I:%M %p PKT")
                except Exception:
                    ts = 0
                    t_str = raw_dt[:16]
                out.append({"ts": ts, "views": v, "time_str": t_str})
            out.sort(key=lambda x: x["ts"])
            return out
    except Exception:
        pass
    return []


def send_daily_report():
    dt_now = now_pkt()
    date_line = dt_now.strftime("%d %b %Y (%A)")
    time_line = dt_now.strftime("%I:%M %p PKT")

    usernames = [u.strip().lstrip("@") for u in TIKTOK_USERNAMES.split(",") if u.strip()]
    if not usernames:
        usernames = ["osmaneditsofficial"]

    lines = [
        "TIKTOK UK/USA ANALYTICS REPORT",
        f"Date: {date_line}",
        f"Time: {time_line}",
        "========================================",
        "",
    ]

    for idx, uname in enumerate(usernames, 1):
        st = scrape_tiktok_public_stats(uname)
        posts = st["posts"]
        if not posts and idx == 1:
            posts = fetch_zernio_posts_fallback()

        vid_count = st["videos"] if st["videos"] > 0 else len(posts)
        lines.append(f"{idx}. ACCOUNT {idx} (@{uname})")
        lines.append(f"Followers: {st['followers']:,} | Likes: {st['likes']:,} | Videos: {vid_count}")
        lines.append("")

        if posts:
            for p_idx, p in enumerate(posts, 1):
                lines.append(f"  Post {p_idx}: {p['views']:,} Views ({p['time_str']})")
        else:
            logs = load_json(LOG_FILE, {"all_history": []}).get("all_history", [])
            for p_idx, item in enumerate(logs, 1):
                lines.append(f"  Post {p_idx}: 0 Views ({item.get('time', '')})")

        lines.append(f"  Profile: https://www.tiktok.com/@{uname}")
        lines.append("")
        lines.append("----------------------------------------")
        lines.append("")

    report_text = "\n".join(lines).strip()
    print(report_text)
    send_whapi_message(report_text)


# ================= FAST AI STORY (GROQ #1 + GEMINI BACKUP) =================
def parse_json_obj(raw):
    t = raw.strip()
    if t.startswith("```"):
        t = t.split("```")[1]
        if t.startswith("json"):
            t = t[4:]
    obj = json.loads(t.strip())
    return obj[0] if isinstance(obj, list) else obj


def generate_story_fast():
    if GROQ_API_KEY:
        for m in ["llama-3.1-8b-instant", "openai/gpt-oss-120b"]:
            try:
                r = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                    json={
                        "model": m,
                        "messages": [{"role": "user", "content": STORY_PROMPT}],
                        "response_format": {"type": "json_object"},
                        "temperature": 0.9,
                    },
                    timeout=15,
                )
                if r.ok:
                    data = parse_json_obj(r.json()["choices"][0]["message"]["content"])
                    data["ai_used"] = f"Groq ({m})"
                    return data
            except Exception:
                pass

    if GEMINI_API_KEY:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3-flash-preview:generateContent?key={GEMINI_API_KEY}",
                json={
                    "contents": [{"parts": [{"text": STORY_PROMPT}]}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
                timeout=15,
            )
            if r.ok:
                data = parse_json_obj(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                data["ai_used"] = "Gemini"
                return data
        except Exception:
            pass

    r = requests.post(
        "https://text.pollinations.ai/openai",
        json={"model": "openai", "messages": [{"role": "user", "content": STORY_PROMPT}], "response_format": {"type": "json_object"}},
        timeout=20,
    )
    r.raise_for_status()
    data = parse_json_obj(r.json()["choices"][0]["message"]["content"])
    data["ai_used"] = "Pollinations"
    return data


# ================= EXACT VIRAL BOLD YELLOW SUBTITLES (MATCHING OLD VIRAL VIDEOS) =================
def ass_ts(sec):
    return f"{int(sec//3600)}:{int((sec%3600)//60):02d}:{sec%60:05.2f}"


async def make_voice_and_ass(script_text, audio_out, ass_out):
    comm = edge_tts.Communicate(script_text, "en-US-AndrewNeural", rate="+6%", pitch="-2Hz")
    words_ev = []
    with open(audio_out, "wb") as f:
        async for ch in comm.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                st = ch["offset"] / 10_000_000.0
                words_ev.append((st, st + ch["duration"] / 10_000_000.0, ch["text"]))

    dur = get_duration(audio_out)
    chunks = []
    if words_ev:
        for i in range(0, len(words_ev), 3):
            g = words_ev[i : i + 3]
            chunks.append((g[0][0], max(g[0][0] + 0.25, g[-1][1]), " ".join(x[2] for x in g).upper()))
    else:
        w = script_text.split()
        grps = [" ".join(w[i : i + 3]).upper() for i in range(0, len(w), 3)]
        step = dur / max(1, len(grps))
        chunks = [(i * step, (i + 1) * step, t) for i, t in enumerate(grps)]

    # Exact thick heavy yellow captions (&H0000FFFF = bright pure yellow, Outline=11 thick black stroke, Fontsize=114)
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ViralBold,DejaVu Sans,114,&H0000FFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,104,105,-1,0,1,11,3,5,45,45,80,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for st, en, txt in chunks:
        clean_txt = re.sub(r"[^\w\s']", "", txt).strip()
        ws = clean_txt.split()
        if len(ws) >= 3:
            m = (len(ws) + 1) // 2
            clean_txt = " ".join(ws[:m]) + r"\N" + " ".join(ws[m:])
        lines.append(f"Dialogue: 0,{ass_ts(st)},{ass_ts(en)},ViralBold,,0,0,0,,{clean_txt}")

    with open(ass_out, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(lines) + "\n")
    return dur


# ================= GUARANTEED AI COVER IMAGE + BRIGHT DRAMATIC CLIPS =================
def fetch_visuals_fast(img_prompt, keywords):
    hook_img = os.path.join(WORK_DIR, "hook.jpg")
    got_ai_cover = False
    enc = requests.utils.quote(f"{img_prompt}, dramatic close up face, warm cinematic glow, 8k, vertical 9:16")

    # Retry up to 2 times so every video gets the signature Pollinations.ai dramatic cover frame
    for attempt in range(2):
        try:
            r = requests.get(
                f"https://image.pollinations.ai/prompt/{enc}?width=1080&height=1920&nologo=false&seed={100+attempt}",
                timeout=18,
            )
            if r.ok and len(r.content) > 8000:
                with open(hook_img, "wb") as f:
                    f.write(r.content)
                got_ai_cover = True
                break
        except Exception:
            pass

    if not got_ai_cover:
        hook_img = None

    clips = []
    for kw in keywords[:4]:
        if len(clips) >= 3:
            break
        if PEXELS_API_KEY:
            try:
                r = requests.get(
                    "https://api.pexels.com/videos/search",
                    headers={"Authorization": PEXELS_API_KEY},
                    params={"query": kw, "orientation": "portrait", "per_page": 2},
                    timeout=10,
                )
                if r.ok:
                    for v in r.json().get("videos", []):
                        vf = next((x for x in v.get("video_files", []) if x.get("width", 0) <= 1080 and x.get("file_type") == "video/mp4"), None)
                        if vf and vf.get("link"):
                            p = os.path.join(WORK_DIR, f"c_{len(clips)}.mp4")
                            vr = requests.get(vf["link"], timeout=15)
                            if vr.ok and len(vr.content) > 40000:
                                with open(p, "wb") as f:
                                    f.write(vr.content)
                                clips.append(p)
                                break
            except Exception:
                pass
        if len(clips) < 3 and PIXABAY_API_KEY:
            try:
                r = requests.get(
                    "https://pixabay.com/api/videos/",
                    params={"key": PIXABAY_API_KEY, "q": kw, "per_page": 2},
                    timeout=10,
                )
                if r.ok:
                    for h in r.json().get("hits", []):
                        u = h.get("videos", {}).get("small", {}).get("url") or h.get("videos", {}).get("medium", {}).get("url")
                        if u:
                            p = os.path.join(WORK_DIR, f"c_{len(clips)}.mp4")
                            vr = requests.get(u, timeout=15)
                            if vr.ok and len(vr.content) > 40000:
                                with open(p, "wb") as f:
                                    f.write(vr.content)
                                clips.append(p)
                                break
            except Exception:
                pass
    return hook_img, clips


# ================= SINGLE-PASS TURBO FFMPEG RENDER =================
def render_single_pass_turbo(audio_path, ass_path, dur, hook_img, clips, out_mp4):
    inputs = []
    filter_parts = []
    concat_inputs = []
    idx = 0
    rem = dur

    # First 5.5s: Bright, vibrant Pollinations AI cover frame (never darkened so thumbnail pops like old viral videos!)
    if hook_img and os.path.exists(hook_img):
        d0 = min(5.5, rem)
        inputs.extend(["-loop", "1", "-t", f"{d0:.2f}", "-i", hook_img])
        filter_parts.append(
            f"[{idx}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=contrast=1.08:saturation=1.15,fps=24,setsar=1[v{idx}]"
        )
        concat_inputs.append(f"[v{idx}]")
        idx += 1
        rem -= d0

    c_idx = 0
    while rem > 0.2 and clips:
        src = clips[c_idx % len(clips)]
        c_idx += 1
        cut = min(4.5, rem)
        inputs.extend(["-stream_loop", "-1", "-t", f"{cut:.2f}", "-i", src])
        filter_parts.append(
            f"[{idx}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=contrast=1.05:brightness=-0.03,fps=24,setsar=1[v{idx}]"
        )
        concat_inputs.append(f"[v{idx}]")
        idx += 1
        rem -= cut

    if idx == 0:
        raise RuntimeError("No visuals downloaded!")

    audio_idx = idx
    inputs.extend(["-i", audio_path])
    ass_esc = os.path.abspath(ass_path).replace("\\", "/").replace(":", "\\:")

    filter_complex = (
        ";".join(filter_parts)
        + f";{''.join(concat_inputs)}concat=n={idx}:v=1:a=0[bg];[bg]ass='{ass_esc}'[outv]"
    )

    run_cmd([
        "ffmpeg", "-y", *inputs,
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", f"{audio_idx}:a",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "29",
        "-maxrate", "850k", "-bufsize", "1700k",
        "-c:a", "aac", "-b:a", "64k",
        "-movflags", "+faststart", "-shortest", out_mp4,
    ])


# ================= ZERNIO DIRECT PUBLISH =================
def publish_zernio_fast(video_path, caption_text):
    if not ZERNIO_API_KEY or not ZERNIO_TIKTOK_ID:
        raise RuntimeError("ZERNIO_API_KEY or ZERNIO_TIKTOK_ID missing!")

    headers = {"Authorization": f"Bearer {ZERNIO_API_KEY}"}
    media_url = None

    try:
        pre = requests.post(
            "https://api.zernio.com/v1/media/presign",
            headers={**headers, "Content-Type": "application/json"},
            json={"filename": "episode.mp4", "contentType": "video/mp4"},
            timeout=10,
        )
        if pre.ok:
            pj = pre.json()
            u_url = pj.get("uploadUrl") or pj.get("upload_url") or pj.get("url")
            p_url = pj.get("publicUrl") or pj.get("public_url") or pj.get("fileUrl")
            if u_url and p_url:
                with open(video_path, "rb") as vf:
                    if requests.put(u_url, data=vf, headers={"Content-Type": "video/mp4"}, timeout=25).ok:
                        media_url = p_url
    except Exception:
        pass

    if not media_url:
        with open(video_path, "rb") as vf:
            tr = requests.post("https://tmpfiles.org/api/v1/upload", files={"file": vf}, timeout=25)
        tr.raise_for_status()
        media_url = tr.json()["data"]["url"].replace("tmpfiles.org/", "tmpfiles.org/dl/")

    post_body = {
        "content": caption_text,
        "publishNow": True,
        "mediaItems": [{"type": "video", "url": media_url}],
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
        timeout=25,
    )
    print(f"[ZERNIO RESPONSE ({res.status_code})] {res.text[:400]}")
    if not res.ok:
        raise RuntimeError(f"Zernio post failed ({res.status_code}): {res.text[:250]}")
    return res.json()


# ================= MAIN RUNNER =================
async def main():
    t0 = datetime.now()
    queue = load_json(QUEUE_FILE, {"pending_part_2": None})
    logs = load_json(LOG_FILE, {"entries": [], "all_history": []})

    if queue.get("pending_part_2"):
        job = queue["pending_part_2"]
        part, title, script, caption = "Part 2", job["title"], job["part_2"], job["caption_p2"]
        img_prompt, keywords, ai_used = job["image_prompt"], job["search_keywords"], job.get("ai_used", "Groq")
        queue["pending_part_2"] = None
    else:
        story = generate_story_fast()
        part, title, script, caption = "Part 1", story["title"], story["part_1"], story["caption_p1"]
        img_prompt = story["image_prompt"]
        keywords = story.get("search_keywords", ["woman shocked dark room", "mysterious hallway night", "rain window city night"])
        ai_used = story.get("ai_used", "Groq")
        queue["pending_part_2"] = story

    print(f"[START] {title} — {part} ({ai_used})")

    audio_f = os.path.join(WORK_DIR, "v.mp3")
    ass_f = os.path.join(WORK_DIR, "c.ass")
    out_mp4 = os.path.join(WORK_DIR, "final.mp4")

    dur = await make_voice_and_ass(script, audio_f, ass_f)
    hook_img, clips = fetch_visuals_fast(img_prompt, keywords)
    render_single_pass_turbo(audio_f, ass_f, dur, hook_img, clips, out_mp4)
    print(f"[RENDERED] {os.path.getsize(out_mp4)/(1024*1024):.2f} MB in {(datetime.now()-t0).seconds}s")

    publish_zernio_fast(out_mp4, caption)

    save_json(QUEUE_FILE, queue)
    rec = {"title": title, "part": part, "ai_used": ai_used, "status": "POSTED", "duration": int(dur), "time": now_pkt().strftime("%d %b, %I:%M %p PKT")}
    logs["entries"].append(rec)
    logs.setdefault("all_history", []).append(rec)
    save_json(LOG_FILE, logs)
    print(f"[SUCCESS] Total time: {(datetime.now()-t0).seconds}s!")


if __name__ == "__main__":
    if MODE == "report":
        send_daily_report()
    else:
        asyncio.run(main())
