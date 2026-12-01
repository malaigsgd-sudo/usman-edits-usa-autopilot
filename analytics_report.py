import os
import re
import json
from datetime import datetime, timezone, timedelta
import requests

# ================= SECRETS & CONFIG =================
WHAPI_TOKEN = os.environ.get("WHAPI_TOKEN", "").strip()
WHATSAPP_PHONE = os.environ.get("WHATSAPP_PHONE", "").strip()

ZERNIO_API_KEY = os.environ.get("ZERNIO_API_KEY", "").strip()
ZERNIO_TIKTOK_ID = os.environ.get("ZERNIO_TIKTOK_ID", "").strip()

# Comma-separated usernames (e.g. "osmaneditsofficial,funnysquadofficial3")
TIKTOK_USERNAMES = os.environ.get("TIKTOK_USERNAMES", "osmaneditsofficial").strip()
LOG_FILE = "daily_report_log.json"

PKT = timezone(timedelta(hours=5))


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


def send_whapi_message(text_body):
    if not WHAPI_TOKEN or not WHATSAPP_PHONE:
        print("[WHAPI] Missing WHAPI_TOKEN or WHATSAPP_PHONE")
        return False

    clean_phone = "".join(ch for ch in WHATSAPP_PHONE if ch.isdigit())
    try:
        r = requests.post(
            "https://gate.whapi.cloud/messages/text",
            headers={
                "Authorization": f"Bearer {WHAPI_TOKEN}",
                "Content-Type": "application/json",
            },
            json={
                "to": f"{clean_phone}@s.whatsapp.net",
                "body": text_body,
            },
            timeout=20,
        )
        print(f"[WHAPI] Status: {r.status_code} | Response: {r.text[:200]}")
        return r.ok
    except Exception as e:
        print(f"[WHAPI ERROR] {e}")
        return False


def scrape_tiktok_public_stats(username):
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
        m = re.search(
            r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">(.*?)</script>',
            html,
        )
        if m:
            data = json.loads(m.group(1))
            scope = data.get("__DEFAULT_SCOPE__", {})
            ustats = scope.get("webapp.user-detail", {}).get("userInfo", {}).get("stats", {})
            stats["followers"] = int(ustats.get("followerCount", 0))
            stats["likes"] = int(ustats.get("heartCount", 0))
            stats["videos"] = int(ustats.get("videoCount", 0))

        raw_items = re.findall(
            r'"id":"(\d{15,22})".*?"createTime":"?(\d{9,12})"?.*?"playCount":(\d+)',
            html,
        )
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
        print(f"[TIKTOK SCRAPE WARN @{uname}] {e}")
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


def build_and_send_report():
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
            if logs:
                for p_idx, item in enumerate(logs, 1):
                    lines.append(f"  Post {p_idx}: 0 Views ({item.get('time', '')})")
            else:
                lines.append("  No public post stats fetched yet.")

        lines.append(f"  Profile: https://www.tiktok.com/@{uname}")
        lines.append("")
        lines.append("----------------------------------------")
        lines.append("")

    report_text = "\n".join(lines).strip()
    print(report_text)
    send_whapi_message(report_text)


if __name__ == "__main__":
    build_and_send_report()
