import asyncio
import json
import os
import random

from aiohttp import web, WSMsgType

MAKS = 6
DUNYA = 6
ALF = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
odalar = {}


class Oda:
    def __init__(self, kod, otomatik):
        self.kod = kod
        self.otomatik = otomatik
        self.oyuncular = {}
        self.host = 0
        self.sonid = 0
        self.dunya = random.randrange(DUNYA)
        self.basladi = False
        self.sayac = 10
        self.bloklar = {}
        self.sandiklar = {}
        self.saat = None
        self.gizli = False
        self.surum = ""

def uyumlu(a, b):
    return not a or not b or a.split(".")[:2] == b.split(".")[:2]


def temiz(d):
    ad = str(d.get("ad", "Oyuncu")).strip()[:16] or "Oyuncu"
    try:
        pk = [int(x) for x in d.get("pk", [])][:12]
    except (TypeError, ValueError):
        pk = []
    while len(pk) < 12:
        pk.append(0)
    return ad, pk, str(d.get("v", ""))[:12]


async def gonder(ws, obj):
    try:
        await ws.send_str(json.dumps(obj, separators=(",", ":")))
    except Exception:
        pass


def sayim(o):
    if o.otomatik and not o.basladi and len(o.oyuncular) >= 2:
        return o.sayac
    return -1


def roster(o):
    return {"t": "roster", "host": o.host, "dunya": o.dunya, "bas": o.basladi, "sayim": sayim(o),
            "o": {str(i): {"ad": p["ad"], "pk": p["pk"]} for i, p in o.oyuncular.items()}}


async def yayin(o, obj, haric=0):
    for i, p in list(o.oyuncular.items()):
        if i != haric:
            await gonder(p["ws"], obj)


def yeni_oda(otomatik):
    while True:
        kod = "".join(random.choice(ALF) for _ in range(5))
        if kod not in odalar:
            break
    o = Oda(kod, otomatik)
    odalar[kod] = o
    return o


def temiz(d):
    ad = str(d.get("ad", "Oyuncu")).strip()[:16] or "Oyuncu"
    try:
        pk = [int(x) for x in d.get("pk", [])][:9]
    except (TypeError, ValueError):
        pk = []
    while len(pk) < 9:
        pk.append(0)
    return ad, pk


async def tekrar(ws, o):
    bl = [[x, y, z, t] for (x, y, z), t in o.bloklar.items()]
    for i in range(0, len(bl), 400):
        await gonder(ws, {"t": "tekrar", "bl": bl[i:i + 400]})
    sd = [[x, y, z, v[0], v[1]] for (x, y, z), v in o.sandiklar.items()]
    for i in range(0, len(sd), 20):
        await gonder(ws, {"t": "tekrar", "sd": sd[i:i + 20]})
    if o.saat:
        await gonder(ws, {"t": "tekrar", "s": o.saat[0], "g": o.saat[1]})


async def gir(ws, b, o, ad, pk):
    if len(o.oyuncular) >= MAKS:
        await gonder(ws, {"t": "hata", "neden": "Oda dolu (en fazla 6 kişi)"})
        return
    for p in o.oyuncular.values():
        if p["ad"].lower() == ad.lower():
            await gonder(ws, {"t": "hata", "neden": "Bu isimde biri odada zaten var"})
            return
    o.sonid += 1
    i = o.sonid
    o.oyuncular[i] = {"ws": ws, "ad": ad, "pk": pk}
    if o.host == 0:
        o.host = i
    b["oda"] = o
    b["id"] = i
    await gonder(ws, {"t": "ok", "id": i, "kod": o.kod, "host": o.host, "dunya": o.dunya, "bas": o.basladi})
    if o.basladi:
        await gonder(ws, {"t": "basla", "dunya": o.dunya})
        await tekrar(ws, o)
    await yayin(o, roster(o))


async def ayril(b):
    o = b["oda"]
    i = b["id"]
    b["oda"] = None
    b["id"] = 0
    if not o or i not in o.oyuncular:
        return
    del o.oyuncular[i]
    if not o.oyuncular:
        odalar.pop(o.kod, None)
        return
    if o.host == i:
        o.host = min(o.oyuncular)
    if len(o.oyuncular) < 2:
        o.sayac = 10
    await yayin(o, roster(o))


async def baslat(o):
    if o.basladi:
        return
    o.basladi = True
    await yayin(o, {"t": "basla", "dunya": o.dunya})
    await yayin(o, roster(o))


async def isle(ws, b, d):
    t = d.get("t")
    o = b["oda"]
    if t == "g" and o:
        m = d.get("m")
        if not isinstance(m, dict):
            return
        m["f"] = b["id"]
        k = m.get("k")
        try:
            if k == "b" and len(o.bloklar) < 80000:
                o.bloklar[(int(m["x"]), int(m["y"]), int(m["z"]))] = int(m["t"])
            elif k == "s":
                o.sandiklar[(int(m["x"]), int(m["y"]), int(m["z"]))] = (m["i"], m["n"])
            elif k == "t":
                o.saat = (float(m["s"]), int(m["g"]))
        except (KeyError, TypeError, ValueError):
            return
        await yayin(o, {"t": "m", "m": m}, haric=b["id"])
    elif t == "liste":
        L = [{"kod": x.kod, "ad": x.oyuncular[x.host]["ad"], "n": len(x.oyuncular), "mx": MAKS,
              "dn": x.dunya, "bas": x.basladi}
             for x in odalar.values() if x.host in x.oyuncular and not x.gizli][:30]
        await gonder(ws, {"t": "liste", "o": L})
    elif t in ("oda_kur", "katil", "hizli") and not o:
        ad, pk, v = temiz(d)
        if t == "katil":
            hedef = odalar.get(str(d.get("kod", "")).strip().upper())
            if not hedef:
                await gonder(ws, {"t": "hata", "neden": "Böyle bir oda yok (kod yanlış ya da oda kapandı)"})
                return
        elif t == "oda_kur":
            hedef = yeni_oda(False)
            hedef.gizli = bool(d.get("gizli"))
        else:
            aday = [x for x in odalar.values() if x.otomatik and len(x.oyuncular) < MAKS and uyumlu(x.surum, v)]
            aday.sort(key=lambda x: (x.basladi, -len(x.oyuncular)))
            hedef = aday[0] if aday else yeni_oda(True)
        if not uyumlu(hedef.surum, v):
            await gonder(ws, {"t": "hata", "neden": "Sürüm uyuşmuyor (odada %s, sende %s). Güncelle." % (hedef.surum, v)})
            return
        if not hedef.surum:
            hedef.surum = v
        await gir(ws, b, hedef, ad, pk)
    


async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=1 << 20)
    await ws.prepare(request)
    b = {"oda": None, "id": 0}
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    d = json.loads(msg.data)
                except ValueError:
                    continue
                if isinstance(d, dict):
                    await isle(ws, b, d)
    finally:
        await ayril(b)
    return ws


async def saglik(request):
    return web.Response(text="NOVA relay calisiyor. Oda sayisi: %d" % len(odalar))


async def ticker():
    while True:
        await asyncio.sleep(1)
        for o in list(odalar.values()):
            if not o.otomatik or o.basladi:
                continue
            n = len(o.oyuncular)
            if n < 2:
                o.sayac = 10
                continue
            if n >= MAKS:
                o.sayac = min(o.sayac, 3)
            o.sayac -= 1
            if o.sayac <= 0:
                await baslat(o)
            else:
                await yayin(o, {"t": "sayim", "n": o.sayac})


async def baslangic(app):
    app["tick"] = asyncio.create_task(ticker())


if __name__ == "__main__":
    app = web.Application()
    app.router.add_get("/", saglik)
    app.router.add_get("/ws", ws_handler)
    app.on_startup.append(baslangic)
    web.run_app(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
