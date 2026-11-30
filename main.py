"""
Server Spotify untuk Wibuku (membungkus library SpotifyScraper, github.com/AliAkhtari78/SpotifyScraper).
Jalankan lokal : pip install -r requirements.txt && uvicorn main:app --host 0.0.0.0 --port 8000
Environment    : SPOTIFY_SP_DC (opsional, cookie akunmu -> aktifkan lirik/kredit/canvas/transkrip/akun)
                 SS_KEY        (opsional tapi disarankan, kunci rahasia; isi sama di Pengaturan web)
"""
import dataclasses, datetime, inspect, os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from spotify_scraper import AsyncSpotifyClient

SP_DC = os.getenv("SPOTIFY_SP_DC") or None
KEY = os.getenv("SS_KEY") or None
AUTH_ONLY = {"lyrics", "transcript", "credits", "canvas", "account", "premium"}
BATCH = {"tracks": "get_tracks", "albums": "get_albums", "artists": "get_artists",
         "playlists": "get_playlists", "episodes": "get_episodes", "shows": "get_shows"}

app = FastAPI(title="Wibuku Spotify Server")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])
CLIENTS = {}


def build(locale, cache):
    kw = {}
    if SP_DC:
        kw["cookies"] = SP_DC
    if locale:
        kw["locale"] = locale
    if cache:
        from spotify_scraper import CacheConfig, FileCache
        kw["cache"] = CacheConfig(store=FileCache())
    return AsyncSpotifyClient(**kw)


async def client_for(locale):
    key = locale or ""
    if key not in CLIENTS:
        try:
            c = build(locale, True)       # dengan response cache bila tersedia
        except Exception:
            c = build(locale, False)
        await c.__aenter__()
        CLIENTS[key] = c
    return CLIENTS[key]


@app.on_event("shutdown")
async def shutdown():
    for c in CLIENTS.values():
        try:
            await c.__aexit__(None, None, None)
        except Exception:
            pass


def ser(o):
    if o is None or isinstance(o, (str, int, float, bool)):
        return o
    if hasattr(o, "to_dict"):
        return ser(o.to_dict())
    if isinstance(o, dict):
        return {str(k): ser(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [ser(x) for x in o]
    if isinstance(o, (datetime.date, datetime.datetime)):
        return o.isoformat()
    if dataclasses.is_dataclass(o):
        return ser(dataclasses.asdict(o))
    if hasattr(o, "__dict__"):
        return ser(vars(o))
    return str(o)


async def run(fn, *a, **k):
    r = fn(*a, **k)
    if inspect.isawaitable(r):
        r = await r
    return r


async def dispatch(c, m, v, n, types, limit):
    if m == "track":        return await run(c.get_track, v)
    if m == "album":        return await run(c.get_album, v)
    if m == "artist":       return await run(c.get_artist, v)
    if m == "playlist":     return await run(c.get_playlist, v, max_tracks=n)
    if m == "episode":      return await run(c.get_episode, v)
    if m == "show":         return await run(c.get_show, v, max_episodes=n)
    if m == "search":
        if types:
            return await run(c.search, v, types=tuple(types.split(",")), limit=limit)
        return await run(c.search, v, limit=limit)
    if m == "charts":       return await run(c.list_charts)
    if m == "chart":        return await run(c.get_chart, v, max_tracks=n)
    if m == "colors":
        try:
            return await run(c.get_colors, v)
        except Exception:
            return await run(c.get_colors, await run(c.get_track, v))
    if m == "related":      return await run(c.get_related_artists, v)
    if m == "discography":  return await run(c.get_discography, v)
    if m == "similar":      return await run(c.get_similar_albums, v)
    if m == "canvas":       return await run(c.get_canvas, v)
    if m == "credits":      return await run(c.get_credits, v)
    if m == "user":         return await run(c.get_user, v)
    if m == "lyrics":       return await run(c.get_lyrics, v)
    if m == "transcript":   return await run(c.get_transcript, v)
    if m == "events":       return await run(c.get_artist_events, v)
    if m == "account":      return await run(c.get_account)
    if m == "premium":      return {"is_premium": await run(c.is_premium)}
    if m in BATCH:          return await run(getattr(c, BATCH[m]), [x for x in v.split(",") if x])
    raise HTTPException(404, "metode tidak dikenal: " + m)


@app.get("/")
async def root():
    return {"name": "Wibuku Spotify Server", "cookie_aktif": bool(SP_DC), "kunci_aktif": bool(KEY),
            "metode": ["track", "album", "artist", "playlist", "episode", "show", "search", "charts", "chart",
                       "colors", "related", "discography", "similar", "canvas*", "credits*", "user", "lyrics*",
                       "transcript*", "events", "account*", "premium*"] + list(BATCH),
            "catatan": "* butuh SPOTIFY_SP_DC"}


@app.get("/api/{method}")
async def api(method: str, v: str = "", n: int = 100, types: str = "", limit: int = 20, locale: str = "", k: str = ""):
    if KEY and k != KEY:
        raise HTTPException(403, "kunci salah")
    if method in AUTH_ONLY and not SP_DC:
        raise HTTPException(401, "fitur ini butuh SPOTIFY_SP_DC di server")
    try:
        c = await client_for(locale)
        return ser(await dispatch(c, method, v, n, types, limit))
    except HTTPException:
        raise
    except Exception as e:
        name = type(e).__name__
        code = 401 if "Auth" in name else 404 if "NotFound" in name else 400 if "URL" in name else 502
        raise HTTPException(code, f"{name}: {e}")
