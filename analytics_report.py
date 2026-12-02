import os
import re
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import requests

WHAPI_TOKEN = os.environ.get("WHAPI_TOKEN", "").strip()
WHATSAPP_PHONE = os.environ.get("WHATSAPP_PHONE", "").strip()
ZERNIO_API_KEY = os.environ.get("ZERNIO_API_KEY", "").strip()
ZERNIO_TIKTOK_ID = os.environ.get("ZERNIO_TIKTOK_ID", "").strip()
TIKTOK_USERNAMES = os.environ.get("TIKTOK_USERNAMES", "osmaneditsofficial").strip()

PKT = timezone(timedelta(hours=5))


def now_pkt():
    return datetime.now(PKT)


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
            timeout=15,
        )
        print(f"[WHAPI] Status: {r.status_code}")
        return r.ok
    except Exception as e:
        print(f"[WHAPI ERROR] {e}")
        return False


# ================= SOURCE 1: TIKWM WITH USER_ID & SEC_UID (RETURNS REAL PLAY COUNTS) =================
def fetch_via_tikwm(uname):
    stats = {"followers": 0, "likes": 0, "videos": 0, "posts": [], "sec_uid": "", "user_id": ""}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
    }
    try:
        u_res = requests.get(
            "https://www.tikwm.com/api/user/info",
            params={"unique_id": uname},
            headers=headers,
            timeout=10,
        )
        if u_res.ok and u_res.json().get("code") == 0:
            udata = u_res.json().get("data", {})
            user_obj = udata.get("user", {})
            st = udata.get("stats", {})
            stats["followers"] = int(st.get("followerCount", 0))
            stats["likes"] = int(st.get("heartCount", 0) or st.get("heart", 0))
            stats["videos"] = int(st.get("videoCount", 0))
            stats["sec_uid"] = user_obj.get("secUid", "")
            stats["user_id"] = str(user_obj.get("id", ""))

        # Query posts using user_id / sec_uid / unique_id for highest reliability
        for param_key, param_val in [
            ("user_id", stats["user_id"]),
            ("sec_uid", stats["sec_uid"]),
            ("unique_id", uname),
        ]:
            if not param_val:
                continue
            p_res = requests.get(
                "https://www.tikwm.com/api/user/posts",
                params={param_key: param_val, "count": 50},
                headers=headers,
                timeout=12,
            )
            if p_res.ok and p_res.json().get("code") == 0:
                videos = p_res.json().get("data", {}).get("videos", [])
                if videos:
                    posts = []
                    for v in videos:
                        ctime = int(v.get("create_time", 0))
                        views = int(v.get("play_count", 0) or v.get("playCount", 0))
                        dt_pkt = datetime.fromtimestamp(ctime, tz=timezone.utc).astimezone(PKT) if ctime else now_pkt()
                        posts.append({
                            "ts": ctime,
                            "views": views,
                            "time_str": dt_pkt.strftime("%d %b, %I:%M %p PKT"),
                        })
                    posts.sort(key=lambda x: x["ts"])
                    stats["posts"] = posts
                    break
    except Exception as e:
        print(f"[TIKWM WARN @{uname}] {e}")
    return stats


# ================= SOURCE 2: DIRECT TIKTOK HTML SCRAPE =================
def fetch_via_tiktok_html(uname):
    stats = {"followers": 0, "likes": 0, "videos": 0, "posts": [], "sec_uid": ""}
    url = f"https://www.tiktok.com/@{uname}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        r = requests.get(url, headers=headers, timeout=12)
        if not r.ok:
            return stats
        html = r.text
        m = re.search(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">(.*?)</script>', html)
        if m:
            data = json.loads(m.group(1))
            scope = data.get("__DEFAULT_SCOPE__", {})
            uinfo = scope.get("webapp.user-detail", {}).get("userInfo", {})
            ustats = uinfo.get("stats", {})
            stats["followers"] = int(ustats.get("followerCount", 0))
            stats["likes"] = int(ustats.get("heartCount", 0))
            stats["videos"] = int(ustats.get("videoCount", 0))
            stats["sec_uid"] = uinfo.get("user", {}).get("secUid", "")

        raw_items = re.findall(r'"id":"(\d{15,22})".*?"createTime":"?(\d{9,12})"?.*?"playCount":(\d+)', html)
        seen = set()
        posts = []
        for vid_id, ctime, pcount in raw_items:
            if vid_id in seen:
                continue
            seen.add(vid_id)
            dt_pkt = datetime.fromtimestamp(int(ctime), tz=timezone.utc).astimezone(PKT)
            posts.append({
                "ts": int(ctime),
                "views": int(pcount),
                "time_str": dt_pkt.strftime("%d %b, %I:%M %p PKT"),
            })
        posts.sort(key=lambda x: x["ts"])
        stats["posts"] = posts
    except Exception as e:
        print(f"[HTML WARN @{uname}] {e}")
    return stats


# ================= SOURCE 3: ZERNIO DEEP ANALYTICS EXTRACTION =================
def _extract_views_from_zernio_item(p):
    # Check all nested locations where Zernio stores TikTok view counts
    candidates = [
        p.get("views"),
        p.get("playCount"),
        p.get("impressions"),
        (p.get("metrics") or {}).get("views"),
        (p.get("metrics") or {}).get("playCount"),
        (p.get("metrics") or {}).get("impressions"),
        (p.get("analytics") or {}).get("views"),
        (p.get("analytics") or {}).get("playCount"),
        (p.get("stats") or {}).get("views"),
    ]
    for plat in p.get("platforms") or []:
        if isinstance(plat, dict):
            candidates.extend([
                plat.get("views"),
                plat.get("playCount"),
                (plat.get("metrics") or {}).get("views"),
                (plat.get("analytics") or {}).get("views"),
                (plat.get("insights") or {}).get("views"),
            ])
    for val in candidates:
        if val is not None and int(val) > 0:
            return int(val)
    return 0


def fetch_via_zernio():
    if not ZERNIO_API_KEY:
        return []
    headers = {"Authorization": f"Bearer {ZERNIO_API_KEY}"}
    posts = []
    for endpoint in [
        f"https://api.zernio.com/v1/analytics/posts?accountId={ZERNIO_TIKTOK_ID}&limit=100",
        f"https://api.zernio.com/v1/analytics?accountId={ZERNIO_TIKTOK_ID}&limit=100",
        f"https://api.zernio.com/v1/posts?accountId={ZERNIO_TIKTOK_ID}&status=published&limit=100",
    ]:
        try:
            r = requests.get(endpoint, headers=headers, timeout=10)
            if not r.ok:
                continue
            d = r.json()
            items = d if isinstance(d, list) else (d.get("data") or d.get("posts") or d.get("items") or [])
            for p in items:
                views = _extract_views_from_zernio_item(p)
                raw_dt = p.get("publishedAt") or p.get("scheduledFor") or p.get("createdAt") or ""
                try:
                    dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00")).astimezone(PKT)
                    ts = int(dt.timestamp())
                    t_str = dt.strftime("%d %b, %I:%M %p PKT")
                except Exception:
                    ts = 0
                    t_str = raw_dt[:16]
                posts.append({"ts": ts, "views": views, "time_str": t_str})
            if posts:
                posts.sort(key=lambda x: x["ts"])
                return posts
        except Exception:
            pass
    return []


def collect_account_stats(username):
    uname = username.lstrip("@").strip()
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_tikwm = ex.submit(fetch_via_tikwm, uname)
        f_html = ex.submit(fetch_via_tiktok_html, uname)
        s1 = f_tikwm.result()
        s2 = f_html.result()

    followers = max(s1["followers"], s2["followers"])
    likes = max(s1["likes"], s2["likes"])
    videos = max(s1["videos"], s2["videos"])

    # Prefer TikWM/HTML posts because they contain real public play counts
    posts = s1["posts"] if len(s1["posts"]) >= len(s2["posts"]) else s2["posts"]

    # If HTML gave sec_uid and TikWM didn't get posts yet, retry TikWM posts directly with sec_uid
    if not posts and s2.get("sec_uid"):
        try:
            p_res = requests.get(
                "https://www.tikwm.com/api/user/posts",
                params={"sec_uid": s2["sec_uid"], "count": 50},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=12,
            )
            if p_res.ok and p_res.json().get("code") == 0:
                vids = p_res.json().get("data", {}).get("videos", [])
                for v in vids:
                    ctime = int(v.get("create_time", 0))
                    views = int(v.get("play_count", 0))
                    dt_pkt = datetime.fromtimestamp(ctime, tz=timezone.utc).astimezone(PKT) if ctime else now_pkt()
                    posts.append({"ts": ctime, "views": views, "time_str": dt_pkt.strftime("%d %b, %I:%M %p PKT")})
                posts.sort(key=lambda x: x["ts"])
        except Exception:
            pass

    if not posts:
        posts = fetch_via_zernio()

    return {
        "username": uname,
        "followers": followers,
        "likes": likes,
        "videos": videos if videos > 0 else len(posts),
        "posts": posts,
    }


def build_and_send_report():
    dt_now = now_pkt()
    usernames = [u.strip().lstrip("@") for u in TIKTOK_USERNAMES.split(",") if u.strip()] or ["osmaneditsofficial"]

    with ThreadPoolExecutor(max_workers=len(usernames)) as ex:
        results = list(ex.map(collect_account_stats, usernames))

    lines = [
        "TIKTOK UK/USA ANALYTICS REPORT",
        f"Date: {dt_now.strftime('%d %b %Y (%A)')}",
        f"Time: {dt_now.strftime('%I:%M %p PKT')}",
        "========================================",
        "",
    ]

    for idx, st in enumerate(results, 1):
        uname = st["username"]
        posts = st["posts"]
        total_views = sum(p["views"] for p in posts)

        lines.append(f"{idx}. ACCOUNT {idx} (@{uname})")
        lines.append(
            f"Followers: {st['followers']:,} | Likes: {st['likes']:,} | Videos: {st['videos']} | Total Views: {total_views:,}"
        )
        lines.append("")

        if posts:
            for p_idx, p in enumerate(posts, 1):
                lines.append(f"  Post {p_idx}: {p['views']:,} Views ({p['time_str']})")
        else:
            lines.append("  No public posts returned from API yet.")

        lines.append(f"  Profile: https://www.tiktok.com/@{uname}")
        lines.append("")
        lines.append("----------------------------------------")
        lines.append("")

    report_text = "\n".join(lines).strip()
    print(report_text)
    send_whapi_message(report_text)


if __name__ == "__main__":
    build_and_send_report()
