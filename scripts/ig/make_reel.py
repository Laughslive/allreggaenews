"""Builds one Instagram Reel for @allreggaenews.

Picks the biggest reggae/dancehall story from the last 36 hours that hasn't
been posted yet (stories covered by more outlets win; newer coverage since the
last post comes first). Crime, court and death stories are skipped.

Frame 1: headline over a free Wikimedia Commons scene photo (scripts/ig/photos.json)
         when one fits the story, otherwise a branded lion card.
Frame 2: a short AI summary (written by Cloudflare Workers AI through the
         allf1news timer's /summarize), or a "Reported by" fallback.
Frame 3: "Full story / Link in bio / allreggaenews.com".

Writes public/ig/<post_id>/reel.mp4 + cover.jpg + manifest.json and
public/ig/latest.json (the Cloudflare timer reads it at post time).
State lives in ig/state.json. Prints the post id, or SKIP.
"""
import argparse, datetime, hashlib, io, json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = "https://allreggaenews.com"
TIMER = "https://allf1news-hourly-timer.mhandleyesq.workers.dev"
UA = "AllReggaeNewsBot/1.0 (https://allreggaenews.com; Allreggaenews@protonmail.com)"
RW, RH = 1080, 1920
PHOTO_BOX = (0, 300, 1080, 1110)
BLACK, INK, MUTED = (0, 0, 0), (244, 244, 240), (163, 163, 163)
YELLOW, GREEN, RED = (254, 209, 0), (0, 177, 79), (239, 51, 64)
F_DISPLAY = os.path.join(HERE, "BowlbyOne-Regular.ttf")
F_HEAVY = os.path.join(HERE, "ArchivoBlack-Regular.ttf")
FD = "/usr/share/fonts/truetype/dejavu/"
F_BOLD, F_REG = FD + "DejaVuSans-Bold.ttf", FD + "DejaVuSans.ttf"
LICENSE_URL = {"CC BY 2.0": "creativecommons.org/licenses/by/2.0", "CC BY-SA 2.0": "creativecommons.org/licenses/by-sa/2.0",
               "CC BY 4.0": "creativecommons.org/licenses/by/4.0", "CC BY-SA 4.0": "creativecommons.org/licenses/by-sa/4.0"}

# A story must mention one of these to count as reggae/dancehall news.
SCENE = ["reggae", "dancehall", "riddim*", "dub", "dubplate*", "ska", "rocksteady", "lovers rock", "roots reggae", "rasta*",
         "jamaica", "jamaican", "kingston", "sumfest", "rebel salute", "sound system*", "soundclash*", "sound clash*"]
ARTISTS = ["buju banton", "burning spear", "sizzla", "beenie man", "bounty killer", "shaggy", "sean paul", "koffee", "popcaan",
           "shenseea", "spice", "vybz kartel", "skillibeng", "chronixx", "protoje", "lila ike", "lila iké", "jah9", "damian marley",
           "stephen marley", "ziggy marley", "julian marley", "skip marley", "bob marley", "marley", "capleton", "jada kingdom",
           "valiant", "masicka", "alkaline", "govana", "intence", "jahshii", "cecile", "mr. vegas", "nigy boy", "romain virgo",
           "kabaka pyramid", "busy signal", "bugle", "i-wayne", "spragga benz", "lutan fyah", "tarrus riley", "christopher martin",
           "etana", "queen ifrica", "tanya stephens", "barrington levy", "maxi priest", "ub40", "soja", "rebelution", "stick figure",
           "steel pulse", "third world", "inner circle", "toots", "alpha blondy", "gentleman", "groundation", "anthony b",
           "mavado", "aidonia", "i-octane", "dexta daps", "teejay", "rygin king", "chronic law", "najeeriii", "stalk ashley",
           "jah cure", "richie spice", "morgan heritage", "mortimer", "naomi cowan", "sevana", "jesse royal", "agent sasco",
           "lee scratch perry", "sly and robbie", "king jammy", "steely & clevie", "beres hammond", "freddie mcgregor",
           "marcia griffiths", "luciano", "junior reid", "half pint", "yellowman", "shabba ranks", "super cat", "elephant man",
           "konshens", "ding dong", "tommy lee sparta", "demarco", "jamal", "kranium", "tifa", "ishawna", "lady saw", "minister marion hall"]
# Stories about these are left for people to cover, not auto-posted.
SENSITIVE = ["prison*", "jail*", "murder*", "kill*", "shot", "shoot*", "stab*", "arrest*", "charged", "charge", "charges", "court*",
             "trial", "lawsuit*", "sued", "sues", "suing", "bail", "bond", "police", "cops", "dies", "died", "death*", "dead",
             "funeral*", "rip", "r.i.p", "passed away", "cancer", "hospital*", "abuse*", "assault*", "rape*", "gun*", "firearm*",
             "tax evad*", "deport*", "extradit*", "sentenc*", "convict*", "crash*", "accident*", "beef", "diss", "disses", "feud*",
             "cheat*", "divorce*", "baby mother", "threat*", "slam*", "calls out", "clap* back", "rumou*", "rumor*", "drama", "dispute*", "bad blood"]
EVERGREEN = ["every major song", "history, producer", "how to", "explained", "best albums of", "top 10", "top 100", "quiz"]

# Words that pick a scene photo; anything else gets the branded lion card.
PHOTO_WORDS = [
    ("sound", ["sound system*", "soundsystem*", "clash", "clashes", "selector*", "dub", "dubplate*"]),
    ("stage", ["tour", "tours", "touring", "concert*", "festival*", "show", "shows", "live", "perform*", "stage", "sumfest",
               "rebel salute", "sting", "headline*", "lineup", "line-up", "dates", "gig", "gigs"]),
    ("studio", ["riddim*", "producer*", "studio*", "album*", "ep", "mixtape*", "record label", "collab*"]),
    ("music", ["single*", "song*", "track*", "chune*", "vinyl", "drop", "drops", "release*", "video*", "remix*", "lp"]),
    ("jamaica", ["jamaica*", "kingston", "government", "minister*", "award*", "honour*", "honor*", "national*", "independence"]),
]
SOURCE_RANK = ["Jamaica Observer", "Jamaica Gleaner", "DancehallMag", "Daily Reggae", "World A Reggae", "Reggae Festival Guide",
               "IRIE Magazine", "Jamworld876", "The Pier"]


def font(p, s):
    return ImageFont.truetype(p, s)


def wrap(d, text, f, maxw):
    lines, line = [], ""
    for w in text.split():
        t = (line + " " + w).strip()
        if d.textlength(t, font=f) <= maxw:
            line = t
        else:
            if line:
                lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def fit(d, text, path, maxw, max_lines, start, smallest):
    size = start
    while True:
        f = font(path, size)
        lines = wrap(d, text, f, maxw)
        if len(lines) <= max_lines or size <= smallest:
            if len(lines) > max_lines:
                lines = lines[:max_lines]
                while d.textlength(lines[-1] + "…", font=f) > maxw and " " in lines[-1]:
                    lines[-1] = lines[-1].rsplit(" ", 1)[0]
                lines[-1] += "…"
            return f, size, lines
        size -= 2


def stripes(d, y, h=12):
    """The site's yellow/green/red masthead stripes."""
    d.rectangle([0, y, RW, y + h - 1], fill=YELLOW)
    d.rectangle([0, y + h, RW, y + 2 * h - 1], fill=GREEN)
    d.rectangle([0, y + 2 * h, RW, y + 3 * h - 1], fill=RED)


def brand(d, x, y, size=50, center=False):
    f = font(F_DISPLAY, size)
    parts = (("ALL ", YELLOW), ("REGGAE ", GREEN), ("NEWS", RED))
    if center:
        x = (RW - sum(d.textlength(t, font=f) for t, _ in parts)) / 2
    for word, col in parts:
        d.text((x, y), word, font=f, fill=col)
        x += d.textlength(word, font=f)


def frame_top(d, label):
    stripes(d, 0)
    brand(d, 60, 96, 50)
    fl = font(F_HEAVY, 28)
    lw = d.textlength(label, font=fl) + 40
    d.rectangle([RW - 60 - lw, 100, RW - 60, 150], fill=YELLOW)
    d.text((RW - 60 - lw + 20, 108), label, font=fl, fill=BLACK)


def cover_crop(img, w, h, focus_y=0.5):
    s = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    left = (img.width - w) // 2
    top = int((img.height - h) * focus_y)
    return img.crop((left, top, left + w, top + h))


def credit_text(p):
    return f"Photo: {p['author']}, {p['license']} (cropped)" if p else ""


# ---------- photos ----------
def load_photo(p, photo_dir):
    os.makedirs(photo_dir, exist_ok=True)
    key = hashlib.sha1(p["file"].encode()).hexdigest()[:16]
    path = os.path.join(photo_dir, key + ".jpg")
    if not os.path.exists(path):
        url = "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(p["file"].replace(" ", "_")) + "?width=1600"
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=40) as r:
                    data = r.read()
                im = Image.open(io.BytesIO(data)).convert("RGB")
                im.save(path, quality=92)
                break
            except Exception as e:
                print(f"photo download failed ({attempt+1}/3): {p['file']}: {e}", file=sys.stderr)
                time.sleep(3)
        else:
            return None
    return Image.open(path).convert("RGB")


def lion_card():
    """Stand-in for a photo: the lion on black with the flag colours behind it."""
    x0, y0, x1, y1 = PHOTO_BOX
    w, h = x1 - x0, y1 - y0
    img = Image.new("RGB", (w, h), (12, 12, 12))
    d = ImageDraw.Draw(img)
    band = h // 3
    for i, col in enumerate((RED, YELLOW, GREEN)):
        d.polygon([(0, h - band * (i + 1) - 140), (w, h - band * (i + 1) + 60), (w, h - band * i + 60), (0, h - band * i - 140)],
                  fill=tuple(int(c * 0.22) for c in col))
    lion = Image.open(os.path.join(HERE, "lion.png")).convert("RGBA")
    lw = int(w * 0.62)
    lion = lion.resize((lw, int(lion.height * lw / lion.width)), Image.LANCZOS)
    img.paste(lion, ((w - lion.width) // 2, (h - lion.height) // 2), lion)
    return img


# ---------- story picking ----------
def plain(t):
    return (t.lower().replace("é", "e").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"'))


def has_any(text, words):
    """Whole-word match; a word ending in * also matches longer words (perform* = performs, performing)."""
    t = " " + plain(text) + " "
    for w in words:
        stem = w.rstrip("*")
        tail = "" if w.endswith("*") else r"(?![a-z])"
        if re.search(r"(?<![a-z])" + re.escape(stem) + tail, t):
            return True
    return False


def artist_of(text):
    t = plain(text)
    best, pos = None, 10**9
    for a in ARTISTS:
        m = re.search(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", t)
        if m and m.start() < pos:
            best, pos = a, m.start()
    return best


# Instagram accounts tagged on a Reel only when that artist is named in the post (checked on Instagram, Dec 2026).
IG_ACCOUNTS = {
    "buju banton": "bujubanton", "beenie man": "kingbeenieman", "bounty killer": "grunggaadzilla", "shaggy": "direalshaggy",
    "sean paul": "duttypaul", "koffee": "originalkoffee", "popcaan": "popcaanmusic", "shenseea": "shenseea",
    "vybz kartel": "vybzkartel", "skillibeng": "skillibeng", "chronixx": "chronixxmusic", "protoje": "protoje",
    "lila ike": "lilaike", "lila iké": "lilaike", "damian marley": "damianmarley", "stephen marley": "stephenmarley",
    "ziggy marley": "ziggymarley", "skip marley": "skipmarley", "bob marley": "bobmarley", "kabaka pyramid": "kabakapyramid",
    "mavado": "mavadogully", "dexta daps": "dextadaps", "morgan heritage": "morganheritage", "agent sasco": "agentsasco",
    "capleton": "capletonmusic", "etana": "etanastrongone", "stick figure": "stickfiguremusic", "tyla": "tyla",
    "iration": "iration", "matisyahu": "matisyahu", "the expendables": "theexpendables", "bumpin uglies": "bumpinugliesmusic",
    "the slackers": "theslackersband",
}
MAX_IG_TAGS = 5
OWN_ACCOUNTS = {"allf1_news", "allreggaenews", "livereggaemusic1", "laughslive1", "mikeleecomedy1"}
EXTRA_HASHTAGS = ["#ReggaeMusic", "#Jamaica", "#Afrobeats", "#Dancehallmusic"]

EVENT_HASHTAGS = [(r"sumfest", "#ReggaeSumfest"), (r"rebel salute", "#RebelSalute"), (r"grammy", "#Grammys"),
                  (r"reggae month", "#ReggaeMonth"), (r"\bsting\b", "#Sting"), (r"carnival", "#Carnival"),
                  (r"cali roots", "#CaliRoots"), (r"rototom", "#Rototom"), (r"\bmobo\b", "#MOBOAwards")]
TOPIC_HASHTAGS = [(r"\b(album|ep|single|song|track|riddim|video|release[sd]?|drops?|premieres?)\b", "#NewMusic"),
                  (r"\b(tour|concert|festival|show|performs?|performance|live)\b", "#LiveMusic"),
                  (r"\bdancehall\b", "#Dancehall"), (r"\bafrobeats?\b", "#Afrobeats"), (r"\bsoca\b", "#Soca"),
                  (r"\b(dub|sound ?system)\b", "#DubMusic"), (r"\b(jamaica|jamaican|kingston)\b", "#Jamaica")]
GENERAL_HASHTAGS = ["#Reggae", "#ReggaeNews", "#ReggaeMusic", "#Dancehall"]


def relevant_hashtags(*texts):
    """Five hashtags picked for this post: the artists, event and topic it's about, then #Reggae."""
    t = plain(" ".join(x or "" for x in texts))
    found = []
    for a in ARTISTS:
        m = re.search(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", t)
        if m and a != "marley":
            found.append((m.start(), "#" + re.sub(r"[^A-Za-z0-9]", "", a.title())))
    for pat, tag in EVENT_HASHTAGS:
        m = re.search(pat, t)
        if m:
            found.append((m.start(), tag))
    specific = []
    for _, tag in sorted(found):
        if tag.lower() not in [x.lower() for x in specific]:
            specific.append(tag)
    for pat, tag in TOPIC_HASHTAGS:
        if re.search(pat, t) and tag not in specific:
            specific.append(tag)
    out = specific[:3] + ["#Reggae"]
    for tag in specific[3:] + GENERAL_HASHTAGS:
        if len(out) >= 5:
            break
        if tag.lower() not in [x.lower() for x in out]:
            out.append(tag)
    return out[:5]


def ig_tags_for(*texts):
    """Accounts for the artists actually named in the post, in the order they first appear."""
    t = plain(" ".join(x or "" for x in texts))
    hits = []
    for name, handle in IG_ACCOUNTS.items():
        m = re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", t)
        if m:
            hits.append((m.start(), handle))
    out = []
    for _, h in sorted(hits):
        if h not in out:
            out.append(h)
    return [h for h in out if h not in OWN_ACCOUNTS][:MAX_IG_TAGS]  # never tag our own accounts


def five_hashtags(tags):
    """Exactly five hashtags: the given ones first, then fillers."""
    out = []
    for t in list(tags) + EXTRA_HASHTAGS:
        if t and t.lower() not in [x.lower() for x in out]:
            out.append(t)
    return out[:5]


STOP = set("the a an and or of to in on for at by with from as is are was be his her their after over into new says say".split())


def words(t):
    return {w for w in re.findall(r"[a-z0-9]+", plain(t)) if w not in STOP and len(w) > 2}


def parse_date(it):
    try:
        return datetime.datetime.fromisoformat(it["date"].replace("Z", "+00:00"))
    except Exception:
        return None


def same_story(a, b):
    o = len(a & b)
    return o >= 4 or (o >= 3 and o >= 0.6 * (min(len(a), len(b)) or 1))


def eligible(it):
    text = it["title"] + " " + (it.get("summary") or "")
    if not (has_any(text, SCENE) or artist_of(text)):
        return False
    if has_any(it["title"], SENSITIVE) or has_any(it["title"], EVERGREEN):
        return False
    return True


def pick_biggest(items, state, hours=36):
    now = datetime.datetime.now(datetime.timezone.utc)
    last_post = state.get("last_post_time")
    last_post = datetime.datetime.fromisoformat(last_post) if last_post else now - datetime.timedelta(hours=12)
    posted_ids = set(state.get("posted", []))
    posted_words = [set(w) for w in state.get("posted_words", [])]
    clusters = []
    for it in items:
        if it.get("type") != "news":
            continue
        dt = parse_date(it)
        if not dt or (now - dt).total_seconds() > hours * 3600:
            continue
        title = re.sub(r"\s+", " ", it["title"]).strip()
        if len(title) < 25:
            continue
        it = {**it, "title": title}
        if not eligible(it):
            continue
        it["_w"], it["_dt"] = words(title), dt
        for c in clusters:
            if any(same_story(it["_w"], x["_w"]) for x in c):
                c.append(it)
                break
        else:
            clusters.append([it])

    def is_posted(c):
        return any(x["id"] in posted_ids for x in c) or any(same_story(x["_w"], pw) for x in c for pw in posted_words)

    rank = {n: i for i, n in enumerate(SOURCE_RANK)}

    def score(c):
        best_rank = min(rank.get(x["source"], 50) for x in c)
        return (len({x["source"] for x in c}), -best_rank, max(x["_dt"] for x in c))

    fresh = [c for c in clusters if not is_posted(c) and max(x["_dt"] for x in c) > last_post]
    pool = fresh or [c for c in clusters if not is_posted(c)]
    if not pool:
        return None, []
    best = max(pool, key=score)
    rep = min(best, key=lambda x: (rank.get(x["source"], 50), -x["_dt"].timestamp()))
    return rep, best


def choose_photo(story, photos, state):
    """A scene photo whose words match the headline, unless it was the last one used (then the lion card)."""
    for kind, ws in PHOTO_WORDS:
        if has_any(story["title"], ws):
            p = next((x for x in photos if x["kind"] == kind), None)
            if p and p["file"] != state.get("last_photo"):
                return p
            return None
    return None


# ---------- summary ----------
def get_summary(story, cluster=()):
    tried, s = {story["link"]}, get_summary_one(story)
    for x in sorted(cluster, key=lambda x: -x["_dt"].timestamp()):
        if s or len(tried) >= 3:
            break
        if x["link"] in tried:
            continue
        tried.add(x["link"])
        s = get_summary_one({"link": x["link"], "title": story["title"]})
    return s


def get_summary_one(story):
    q = urllib.parse.urlencode({"url": story["link"], "title": story["title"], "kind": "reggae"})
    try:
        req = urllib.request.Request(f"{TIMER}/summarize?{q}", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.loads(r.read().decode())
    except Exception as e:
        print(f"summary request failed: {e}", file=sys.stderr)
        return None
    s = (j.get("summary") or "").strip()
    if not s:
        print(f"no summary: {j.get('error')}", file=sys.stderr)
        return None
    if not (40 <= len(s) <= 280) or "\n" in s:
        return None
    return s


# ---------- frames ----------
def frame1_bg(story):
    img = Image.new("RGB", (RW, RH), BLACK)
    d = ImageDraw.Draw(img)
    frame_top(d, "NEWS")
    x0, y0, x1, y1 = PHOTO_BOX
    stripes(d, y1, 10)
    margin, maxw = 60, RW - 120
    y = y1 + 80
    f, size, lines = fit(d, story["title"].upper(), F_HEAVY, maxw, 6, 70, 42)
    for ln in lines:
        d.text((margin, y), ln, font=f, fill=INK)
        y += int(size * 1.18)
    fs = font(F_BOLD, 34)
    d.text((margin, RH - 150), f"via {story['source']}", font=fs, fill=YELLOW)
    stripes(d, RH - 36)
    return img


def credit_overlay(p):
    ov = Image.new("RGBA", (RW, RH), (0, 0, 0, 0))
    if p:
        x0, y0, x1, y1 = PHOTO_BOX
        d = ImageDraw.Draw(ov)
        f = font(F_REG, 24)
        t = credit_text(p)
        tw = d.textlength(t, font=f)
        d.rectangle([RW - tw - 28, y1 - 40, RW, y1], fill=(0, 0, 0, 255))
        d.text((RW - tw - 14, y1 - 34), t, font=f, fill=MUTED)
    return ov


def frame2(story, picture, p, summary):
    img = Image.new("RGB", (RW, RH), BLACK)
    bg = cover_crop(picture, RW, RH, 0.5).filter(ImageFilter.GaussianBlur(18))
    img.paste(bg, (0, 0))
    img.paste(Image.new("RGB", (RW, RH), BLACK), (0, 0), Image.new("L", (RW, RH), 205))
    d = ImageDraw.Draw(img)
    frame_top(d, "THE STORY")
    margin, maxw = 70, RW - 140
    y = 430
    text = summary or f"Reported by {story['source']}. Full details at allreggaenews.com"
    f, size, lines = fit(d, text, F_BOLD, maxw, 9, 64 if summary else 60, 40)
    for ln in lines:
        d.text((margin, y), ln, font=f, fill=INK)
        y += int(size * 1.3)
    if summary:
        y += 40
        d.text((margin, y), f"Source: {story['source']}", font=font(F_BOLD, 36), fill=YELLOW)
    if p:
        fc = font(F_REG, 24)
        t = credit_text(p)
        d.text((RW - d.textlength(t, font=fc) - 30, RH - 90), t, font=fc, fill=MUTED)
    stripes(d, RH - 36)
    return img


def frame3():
    img = Image.new("RGB", (RW, RH), BLACK)
    d = ImageDraw.Draw(img)
    stripes(d, 0)
    stripes(d, RH - 36)
    lion = Image.open(os.path.join(HERE, "lion.png")).convert("RGBA")
    lw = 420
    lion = lion.resize((lw, int(lion.height * lw / lion.width)), Image.LANCZOS)
    img.paste(lion, ((RW - lw) // 2, 330), lion)
    brand(d, 0, 760, 92, center=True)
    for txt, fnt, col, y in (("FULL STORY", font(F_HEAVY, 80), INK, 960),
                             ("Link in bio", font(F_BOLD, 56), YELLOW, 1075),
                             ("allreggaenews.com", font(F_REG, 50), MUTED, 1165),
                             ("Follow for more reggae news", font(F_REG, 40), INK, 1330)):
        d.text(((RW - d.textlength(txt, font=fnt)) / 2, y), txt, font=fnt, fill=col)
    return img


def build_reel(out_dir, story, picture, p, summary):
    x0, y0, x1, y1 = PHOTO_BOX
    bg = os.path.join(out_dir, "f1_bg.png"); frame1_bg(story).save(bg)
    ph = os.path.join(out_dir, "f1_photo.jpg"); cover_crop(picture, (x1 - x0) * 2, (y1 - y0) * 2, p["focus"] if p else 0.5).save(ph, quality=92)
    cr = os.path.join(out_dir, "f1_credit.png"); credit_overlay(p).save(cr)
    f2 = os.path.join(out_dir, "f2.png"); frame2(story, picture, p, summary).save(f2)
    f3 = os.path.join(out_dir, "f3.png"); frame3().save(f3)
    D1, D2, D3, X = 4.0, 5.0, 2.5, 0.4
    n1 = int(D1 * 30)
    fc = (f"[1:v]zoompan=z='1+0.10*on/{n1}':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={x1-x0}x{y1-y0}:fps=30,setsar=1[z];"
          f"[0:v][z]overlay={x0}:{y0}[a0];[a0][2:v]overlay=0:0,format=yuv420p,fps=30[v1];"
          f"[3:v]format=yuv420p,fps=30[v2];[4:v]format=yuv420p,fps=30[v3];"
          f"[v1][v2]xfade=transition=fade:duration={X}:offset={D1-X}[v12];"
          f"[v12][v3]xfade=transition=fade:duration={X}:offset={D1+D2-2*X}[v]")
    mp4 = os.path.join(out_dir, "reel.mp4")
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-loop", "1", "-framerate", "30", "-t", str(D1), "-i", bg,
           "-loop", "1", "-framerate", "30", "-t", str(D1), "-i", ph,
           "-loop", "1", "-framerate", "30", "-t", str(D1), "-i", cr,
           "-loop", "1", "-framerate", "30", "-t", str(D2), "-i", f2,
           "-loop", "1", "-framerate", "30", "-t", str(D3), "-i", f3,
           "-f", "lavfi", "-t", str(D1 + D2 + D3 - 2 * X), "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-filter_complex", fc, "-map", "[v]", "-map", "5:a",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30",
           "-c:a", "aac", "-b:a", "96k", "-shortest", "-movflags", "+faststart", mp4]
    subprocess.run(cmd, check=True)
    first = Image.open(bg).convert("RGB")
    first.paste(cover_crop(picture, x1 - x0, y1 - y0, p["focus"] if p else 0.5), (x0, y0))
    ov = Image.open(cr)
    first.paste(ov, (0, 0), ov)
    first.save(os.path.join(out_dir, "cover.jpg"), quality=88)
    for f in (bg, ph, cr, f2, f3):
        os.remove(f)
    return mp4


def caption(story, cluster, p, summary):
    lines = [story["title"], ""]
    if summary:
        lines += [summary, ""]
    more = sorted({x["source"] for x in cluster} - {story["source"]})
    lines.append(f"via {story['source']}" + (f", also covered by {', '.join(more[:4])}" if more else "") + ".")
    lines += ["Full story: link in bio 👉 allreggaenews.com"]
    if p:
        lic = LICENSE_URL.get(p["license"], "")
        lines += ["", f"📷 {p['author']} via Wikimedia Commons, {p['license']} (cropped)" + (f" – {lic}" if lic else "")]
    lines += ["", " ".join(relevant_hashtags(story["title"], summary))]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--photo-dir", default=os.path.join(ROOT, ".ig-photo-cache"))
    ap.add_argument("--no-ai", action="store_true")
    ap.add_argument("--keep", type=int, default=4, help="how many old reels to keep in public/ig")
    a = ap.parse_args()

    news = json.load(open(os.path.join(ROOT, "public/data/news.json")))
    photos = json.load(open(os.path.join(HERE, "photos.json")))
    state_path = os.path.join(ROOT, "ig/state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}

    story, cluster = pick_biggest(news["items"], state)
    if not story:
        print("No unposted reggae story in the last 36 hours; not posting.", file=sys.stderr)
        print("SKIP")
        return
    print(f"Story ({len({x['source'] for x in cluster})} outlets): {story['title']}", file=sys.stderr)

    p = choose_photo(story, photos, state)
    picture = load_photo(p, a.photo_dir) if p else None
    if picture is None:
        p, picture = None, lion_card()

    summary = None if a.no_ai else get_summary(story, cluster)
    print("Frame 2:", summary or "fallback", "| picture:", p["file"] if p else "lion card", file=sys.stderr)

    now_et = datetime.datetime.now(ZoneInfo("America/New_York"))
    post_id = now_et.strftime("%Y%m%d-%H%M")
    ig_dir = os.path.join(ROOT, "public/ig")
    out_dir = os.path.join(ig_dir, post_id)
    os.makedirs(out_dir, exist_ok=True)
    build_reel(out_dir, story, picture, p, summary)

    created = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    manifest = {"id": post_id, "created": created, "type": "reel",
                "video": f"{SITE}/ig/{post_id}/reel.mp4", "cover": f"{SITE}/ig/{post_id}/cover.jpg", "images": [],
                "caption": caption(story, cluster, p, summary),
                "user_tags": [{"username": h} for h in ig_tags_for(story["title"], summary)],
                "story": {"id": story["id"], "title": story["title"], "source": story["source"], "link": story["link"],
                          "outlets": sorted({x["source"] for x in cluster}), "photo": p["file"] if p else None, "summary": summary}}
    json.dump(manifest, open(os.path.join(out_dir, "manifest.json"), "w"), ensure_ascii=False, indent=1)
    json.dump({"id": post_id, "created": created, "manifest": f"{SITE}/ig/{post_id}/manifest.json"},
              open(os.path.join(ig_dir, "latest.json"), "w"))

    # keep the repo small: only the newest few reels stay
    old = sorted(d for d in os.listdir(ig_dir) if os.path.isdir(os.path.join(ig_dir, d)))
    for d in old[:-a.keep]:
        shutil.rmtree(os.path.join(ig_dir, d))

    state["posted"] = ([x["id"] for x in cluster] + state.get("posted", []))[:800]
    state["posted_words"] = ([sorted(words(story["title"]))] + state.get("posted_words", []))[:60]
    state["last_post"], state["last_post_time"] = post_id, created
    state["last_photo"] = p["file"] if p else None
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    json.dump(state, open(state_path, "w"), ensure_ascii=False, indent=1)
    print(post_id)


if __name__ == "__main__":
    main()
