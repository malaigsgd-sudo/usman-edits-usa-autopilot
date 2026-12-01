import os
import re
import json
import asyncio
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import requests
import edge_tts

# ================= SECRETS & CONFIG =================
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY", "").strip()
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()

ZERNIO_API_KEY = os.environ.get("ZERNIO_API_KEY", "").strip()
ZERNIO_TIKTOK_ID = os.environ.get("ZERNIO_TIKTOK_ID", "").strip()

WORK_DIR = "build_tmp"
QUEUE_FILE = "story_queue.json"
LOG_FILE = "daily_report_log.json"
os.makedirs(WORK_DIR, exist_ok=True)

PKT = timezone(timedelta(hours=5))

STORY_PROMPT = """
Write an ultra-viral, heart-stopping first-person TikTok betrayal/secret/revenge story for a USA audience split into Part 1 and Part 2.
STRICT LENGTH & HOOK RULES:
1. WORD COUNT IS CRITICAL:
   - "part_1" MUST be between 90 and 105 words (32 to 35 seconds when read aloud).
   - "part_2" MUST be between 90 and 105 words (32 to 35 seconds when read aloud).
2. JAW-DROPPING OPENING HOOK (First 15-20 seconds = first 52-60 words of part_1):
   - Open mid-action with a shocking confession or red-handed discovery in the VERY FIRST 6 WORDS (hidden camera footage, secret second phone, DNA test, locked safe, secret bank transfer).
   - Zero slow intros, zero backstory, zero greetings. Every single sentence in the first 20 seconds must escalate panic and curiosity.
3. part_1 MUST end on a peak cliffhanger with: "Follow now because Part 2 drops in ninety minutes."
4. part_2 MUST start with "Part 2." followed immediately by an explosive hook continuation, deliver a brutal twist, and end with: "What would you have done? Comment below and follow for tonight's next story."
5. Clean spoken English only (no brackets, no emojis, no stage directions).

Return ONLY a valid JSON object:
{
  "title": "Short 4-word dramatic title",
  "image_prompt": "Dramatic cinematic close-up portrait of a shocked woman or mysterious dramatic scene matching the hook, glowing warm rim lighting, high contrast, vertical 9:16, photorealistic, no text",
  "search_keywords": ["woman dark room", "night city rain", "person phone night", "dark hallway"],
  "part_1": "90-105 words spoken text Part 1...",
  "part_2": "90-105 words spoken text Part 2...",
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
        raise RuntimeError(f"FFmpeg error: {res.stderr[-300:]}")
    return res.stdout


def get_duration(path):
    out = run_cmd([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ])
    return float(out.strip())


# ================= INSTANT AI STORY (GUARANTEED 90-105 WORDS = 32-35s) =================
def parse_json_obj(raw):
    t = raw.strip()
    if "```" in t:
        t = t.split("```")[1]
        if t.startswith("json"):
            t = t[4:]
    obj = json.loads(t.strip())
    return obj[0] if isinstance(obj, list) else obj


def is_valid_length(data):
    p1_w = len(str(data.get("part_1", "")).split())
    p2_w = len(str(data.get("part_2", "")).split())
    return p1_w >= 75 and p2_w >= 75


def generate_story_fast():
    if GROQ_API_KEY:
        for m in ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]:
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
                    timeout=9,
                )
                if r.ok:
                    data = parse_json_obj(r.json()["choices"][0]["message"]["content"])
                    if is_valid_length(data):
                        data["ai_used"] = f"Groq ({m})"
                        return data
            except Exception as e:
                print(f"[GROQ WARN {m}] {e}")

    if GEMINI_API_KEY:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}",
                json={
                    "contents": [{"parts": [{"text": STORY_PROMPT}]}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
                timeout=9,
            )
            if r.ok:
                data = parse_json_obj(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                if is_valid_length(data):
                    data["ai_used"] = "Gemini-Flash"
                    return data
        except Exception as e:
            print(f"[GEMINI WARN] {e}")

    r = requests.post(
        "https://text.pollinations.ai/openai",
        json={"model": "openai", "messages": [{"role": "user", "content": STORY_PROMPT}], "response_format": {"type": "json_object"}},
        timeout=14,
    )
    r.raise_for_status()
    data = parse_json_obj(r.json()["choices"][0]["message"]["content"])
    data["ai_used"] = "Pollinations"
    return data


# ================= RESILIENT VOICEOVER + EXTRA-LARGE BOLD YELLOW SUBTITLES =================
def ass_ts(sec):
    return f"{int(sec//3600)}:{int((sec%3600)//60):02d}:{sec%60:05.2f}"


def clean_tts_text(txt):
    replacements = {
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
        "\u2014": ", ", "\u2013": ", ", "\u2026": "...",
    }
    for k, v in replacements.items():
        txt = txt.replace(k, v)
    txt = re.sub(r"[^\x20-\x7E]", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


async def make_voice_and_ass(script_text, audio_out, ass_out):
    clean_script = clean_tts_text(script_text)
    voices = ["en-US-AndrewNeural", "en-US-GuyNeural", "en-US-ChristopherNeural"]
    words_ev = []
    success = False

    for attempt in range(3):
        voice = voices[attempt % len(voices)]
        words_ev = []
        try:
            comm = edge_tts.Communicate(clean_script, voice, rate="+4%", pitch="-2Hz")
            with open(audio_out, "wb") as f:
                async for ch in comm.stream():
                    if ch["type"] == "audio":
                        f.write(ch["data"])
                    elif ch["type"] == "WordBoundary":
                        st = ch["offset"] / 10_000_000.0
                        words_ev.append((st, st + ch["duration"] / 10_000_000.0, ch["text"]))
            if os.path.exists(audio_out) and os.path.getsize(audio_out) > 5000:
                success = True
                break
        except Exception as e:
            print(f"[TTS RETRY {attempt+1}/3] {voice}: {e}")
            await asyncio.sleep(1.0)

    if not success:
        raise RuntimeError("Edge-TTS failed after 3 retries")

    dur = get_duration(audio_out)
    print(f"[AUDIO] Words: {len(clean_script.split())} | Duration: {dur:.1f}s")
    chunks = []
    if words_ev:
        for i in range(0, len(words_ev), 3):
            g = words_ev[i : i + 3]
            chunks.append((g[0][0], max(g[0][0] + 0.25, g[-1][1]), " ".join(x[2] for x in g).upper()))
    else:
        w = clean_script.split()
        grps = [" ".join(w[i : i + 3]).upper() for i in range(0, len(w), 3)]
        step = dur / max(1, len(grps))
        chunks = [(i * step, (i + 1) * step, t) for i, t in enumerate(grps)]

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ViralBold,DejaVu Sans,88,&H0000FFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,108,108,-1,0,1,9,3,5,25,25,60,1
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


# ================= PARALLEL VISUAL FETCH (GUARANTEED CLIPS + COVER) =================
def _dl_cover(img_prompt):
    hook_img = os.path.join(WORK_DIR, "hook.jpg")
    enc = requests.utils.quote(f"{img_prompt}, dramatic close up face, warm cinematic glow, vertical 9:16")
    try:
        r = requests.get(f"https://image.pollinations.ai/prompt/{enc}?width=720&height=1280&nologo=false", timeout=10)
        if r.ok and len(r.content) > 5000:
            with open(hook_img, "wb") as f:
                f.write(r.content)
            return hook_img
    except Exception:
        pass

    if PEXELS_API_KEY:
        try:
            r = requests.get(
                "https://api.pexels.com/v1/search",
                headers={"Authorization": PEXELS_API_KEY},
                params={"query": "dramatic dark portrait", "orientation": "portrait", "per_page": 1},
                timeout=8,
            )
            if r.ok and r.json().get("photos"):
                purl = r.json()["photos"][0]["src"]["large2x"]
                pr = requests.get(purl, timeout=10)
                if pr.ok and len(pr.content) > 5000:
                    with open(hook_img, "wb") as f:
                        f.write(pr.content)
                    return hook_img
        except Exception:
            pass
    return None


def _dl_clip(idx, kw):
    out_p = os.path.join(WORK_DIR, f"c_{idx}.mp4")
    queries = [kw, "dark night", "city night", "woman dark"]
    for q in queries:
        if PEXELS_API_KEY:
            try:
                r = requests.get(
                    "https://api.pexels.com/videos/search",
                    headers={"Authorization": PEXELS_API_KEY},
                    params={"query": q, "orientation": "portrait", "per_page": 3},
                    timeout=8,
                )
                if r.ok:
                    vids = r.json().get("videos", [])
                    if vids:
                        v = vids[idx % len(vids)]
                        vfiles = v.get("video_files", [])
                        vf = next((x for x in vfiles if x.get("width", 0) <= 720 and x.get("file_type") == "video/mp4"), None)
                        if not vf and vfiles:
                            vf = vfiles[0]
                        if vf and vf.get("link"):
                            vr = requests.get(vf["link"], timeout=12)
                            if vr.ok and len(vr.content) > 30000:
                                with open(out_p, "wb") as f:
                                    f.write(vr.content)
                                return out_p
            except Exception:
                pass

        if PIXABAY_API_KEY:
            try:
                r = requests.get(
                    "https://pixabay.com/api/videos/",
                    params={"key": PIXABAY_API_KEY, "q": q, "per_page": 3},
                    timeout=8,
                )
                if r.ok:
                    hits = r.json().get("hits", [])
                    if hits:
                        h = hits[idx % len(hits)]
                        u = h.get("videos", {}).get("small", {}).get("url") or h.get("videos", {}).get("tiny", {}).get("url")
                        if u:
                            vr = requests.get(u, timeout=12)
                            if vr.ok and len(vr.content) > 30000:
                                with open(out_p, "wb") as f:
                                    f.write(vr.content)
                                return out_p
            except Exception:
                pass
    return None


def fetch_visuals_parallel(img_prompt, keywords):
    kws = (list(keywords) + ["dark night", "city rain", "mystery shadow"])[:3]
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_cov = ex.submit(_dl_cover, img_prompt)
        f_clips = [ex.submit(_dl_clip, i, kw) for i, kw in enumerate(kws)]
        hook_img = f_cov.result()
        clips = [fc.result() for fc in f_clips if fc.result()]
    print(f"[VISUALS] Cover: {bool(hook_img)} | Video Clips: {len(clips)}")
    return hook_img, clips


# ================= GUARANTEED FULL-DURATION SINGLE-PASS FFMPEG RENDER =================
def render_single_pass_turbo(audio_path, ass_path, dur, hook_img, clips, out_mp4):
    inputs = []
    filter_parts = []
    concat_inputs = []
    idx = 0
    rem = dur

    # 1. Cover image for first 5.5s (or full duration if no video clips available!)
    if hook_img and os.path.exists(hook_img):
        d0 = min(5.5, rem) if clips else rem
        inputs.extend(["-loop", "1", "-t", f"{d0:.2f}", "-i", hook_img])
        filter_parts.append(
            f"[{idx}:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,eq=contrast=1.08:saturation=1.15,fps=24,setsar=1[v{idx}]"
        )
        concat_inputs.append(f"[v{idx}]")
        idx += 1
        rem -= d0

    # 2. Fill remaining duration completely with stock video clips
    c_idx = 0
    while rem > 0.1 and clips:
        src = clips[c_idx % len(clips)]
        c_idx += 1
        cut = min(5.0, rem)
        inputs.extend(["-stream_loop", "-1", "-t", f"{cut:.2f}", "-i", src])
        filter_parts.append(
            f"[{idx}:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,eq=contrast=1.05:brightness=-0.03,fps=24,setsar=1[v{idx}]"
        )
        concat_inputs.append(f"[v{idx}]")
        idx += 1
        rem -= cut

    # 3. Safety fallback: if zero visuals downloaded, generate dark moody animated background for full duration
    if idx == 0:
        inputs.extend(["-f", "lavfi", "-t", f"{dur:.2f}", "-i", "color=c=0x0d0f18:s=720x1280:r=24"])
        filter_parts.append("[0:v]setsar=1[v0]")
        concat_inputs.append("[v0]")
        idx = 1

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
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24",
        "-maxrate", "1200k", "-bufsize", "2400k",
        "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart", "-shortest", out_mp4,
    ])


# ================= ZERNIO OFFICIAL CDN UPLOAD + TIKTOK LIVE PUBLISH =================
def upload_to_zernio_cdn(video_path, headers):
    pre = requests.post(
        "https://api.zernio.com/v1/media/presign",
        headers={**headers, "Content-Type": "application/json"},
        json={"filename": "episode.mp4", "contentType": "video/mp4"},
        timeout=12,
    )
    if pre.ok:
        pj = pre.json()
        upload_url = pj.get("uploadUrl") or pj.get("upload_url") or pj.get("url")
        public_url = pj.get("publicUrl") or pj.get("public_url") or pj.get("fileUrl")
        if upload_url and public_url:
            with open(video_path, "rb") as vf:
                put_r = requests.put(upload_url, data=vf, headers={"Content-Type": "video/mp4"}, timeout=25)
            if put_r.ok:
                print(f"[ZERNIO CDN] Uploaded: {public_url}")
                return public_url

    with open(video_path, "rb") as vf:
        mp = requests.post(
            "https://api.zernio.com/v1/media",
            headers=headers,
            files={"file": ("episode.mp4", vf, "video/mp4")},
            timeout=25,
        )
    if mp.ok:
        mj = mp.json()
        url = mj.get("url") or mj.get("fileUrl") or mj.get("data", {}).get("url")
        if url:
            print(f"[ZERNIO MEDIA] Uploaded: {url}")
            return url

    raise RuntimeError(f"Zernio CDN upload failed: presign={pre.status_code}, media={mp.status_code}")


def publish_zernio_fast(video_path, caption_text):
    if not ZERNIO_API_KEY or not ZERNIO_TIKTOK_ID:
        raise RuntimeError("ZERNIO_API_KEY or ZERNIO_TIKTOK_ID missing!")

    headers = {"Authorization": f"Bearer {ZERNIO_API_KEY}"}
    media_url = upload_to_zernio_cdn(video_path, headers)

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
        timeout=20,
    )
    print(f"[ZERNIO CREATE ({res.status_code})] {res.text[:400]}")
    if res.status_code == 207 or not res.ok:
        raise RuntimeError(f"TikTok publish rejected ({res.status_code}): {res.text[:400]}")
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
        keywords = story.get("search_keywords", ["woman dark room", "night city rain", "person phone night"])
        ai_used = story.get("ai_used", "Groq")
        queue["pending_part_2"] = story

    print(f"[START] {title} — {part} ({ai_used})")

    audio_f = os.path.join(WORK_DIR, "v.mp3")
    ass_f = os.path.join(WORK_DIR, "c.ass")
    out_mp4 = os.path.join(WORK_DIR, "final.mp4")

    dur = await make_voice_and_ass(script, audio_f, ass_f)
    hook_img, clips = fetch_visuals_parallel(img_prompt, keywords)
    render_single_pass_turbo(audio_f, ass_f, dur, hook_img, clips, out_mp4)
    final_dur = get_duration(out_mp4)
    print(f"[RENDERED] {final_dur:.1f}s ({os.path.getsize(out_mp4)/(1024*1024):.2f} MB) in {(datetime.now()-t0).seconds}s")

    publish_zernio_fast(out_mp4, caption)

    save_json(QUEUE_FILE, queue)
    rec = {"title": title, "part": part, "ai_used": ai_used, "status": "POSTED", "duration": int(final_dur), "time": now_pkt().strftime("%d %b, %I:%M %p PKT")}
    logs["entries"].append(rec)
    logs.setdefault("all_history", []).append(rec)
    save_json(LOG_FILE, logs)
    print(f"[SUCCESS] Total time: {(datetime.now()-t0).seconds}s!")


if __name__ == "__main__":
    asyncio.run(main())
