"""Genera meta.json con partidas recientes de jugadores de clanes destacados.
Uso: python actualizar_meta.py   (necesita una clave autorizada para tu IP)"""
import json, datetime, getpass, os, urllib.request, urllib.parse
from collections import defaultdict

# En GitHub se usa el proxy de RoyaleAPI porque la IP cambia
API = os.environ.get("CR_API", "https://api.clashroyale.com/v1")
MAX_JUGADORES = 600
MIN_PARTIDAS = 8
ATAQUE = {"Hog Rider","Giant","Golem","Lava Hound","Balloon","Royal Giant","Electro Giant",
          "Goblin Giant","X-Bow","Mortar","Miner","Goblin Barrel","Graveyard","Ram Rider",
          "Battle Ram","Wall Breakers","Royal Hogs","Three Musketeers","Elixir Golem",
          "Goblin Drill","Skeleton Barrel"}

def pedir(clave, ruta):
    req = urllib.request.Request(API + ruta, headers={"Authorization": "Bearer " + clave})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def buscar_jugadores(clave):
    etiquetas = []
    for clan in pedir(clave, "/locations/global/rankings/clanwars?limit=30")["items"]:
        ruta = "/clans/" + urllib.parse.quote(clan["tag"]) + "/members"
        etiquetas += [m["tag"] for m in pedir(clave, ruta)["items"]]
        if len(etiquetas) >= MAX_JUGADORES:
            break
    return etiquetas[:MAX_JUGADORES]

def partidas_validas(registro):
    for b in registro:
        if b.get("type") not in ("PvP", "pathOfLegend"):
            continue
        if b.get("deckSelection", "collection") != "collection":
            continue
        a, o = b.get("team", []), b.get("opponent", [])
        if len(a) != 1 or len(o) != 1:
            continue
        x, y = a[0], o[0]
        mx = tuple(sorted(c["name"] for c in x.get("cards", [])))
        my = tuple(sorted(c["name"] for c in y.get("cards", [])))
        if len(mx) != 8 or len(my) != 8 or x.get("crowns") == y.get("crowns"):
            continue
        clave_unica = (b["battleTime"], tuple(sorted((x["tag"], y["tag"]))))
        yield clave_unica, mx, my, x["crowns"] > y["crowns"]

def calcular(partidas):
    total = defaultdict(lambda: [0, 0])                       # mazo: [victorias, partidas]
    contra = defaultdict(lambda: defaultdict(lambda: [0, 0, None]))  # mazo: carta rival: [derrotas, partidas, ejemplo]
    for mx, my, gano in partidas:
        for mazo, rival, g in ((mx, my, gano), (my, mx, not gano)):
            total[mazo][0] += g
            total[mazo][1] += 1
            for carta in ATAQUE.intersection(rival):
                dato = contra[mazo][carta]
                dato[0] += not g
                dato[1] += 1
                if not g or dato[2] is None:
                    dato[2] = rival

    # Se ordena por (victorias+5)/(partidas+10) para no premiar muestras pequeñas
    mejores = sorted((m for m in total if total[m][1] >= MIN_PARTIDAS),
                     key=lambda m: (total[m][0] + 5) / (total[m][1] + 10), reverse=True)[:15]
    salida = []
    for m in mejores:
        rivales = [(c, d) for c, d in contra[m].items() if d[1] >= 3 and d[0] * 2 > d[1]]
        rivales.sort(key=lambda t: (t[1][0] / t[1][1], t[1][1]), reverse=True)
        salida.append({
            "cartas": list(m), "victorias": total[m][0], "partidas": total[m][1],
            "rivales": [{"carta": c, "gana": round(d[0] * 100 / d[1]), "partidas": d[1],
                         "mazo": list(d[2])} for c, d in rivales[:2]]
        })
    return salida

def main():
    clave = (os.environ.get("CR_KEY") or getpass.getpass("Pega tu clave (no se verá) y presiona Enter: ")).strip()
    jugadores = buscar_jugadores(clave)
    vistas = {}
    for n, tag in enumerate(jugadores, 1):
        try:
            registro = pedir(clave, "/players/" + urllib.parse.quote(tag) + "/battlelog")
        except Exception as e:
            print("Saltado", tag, e)
            continue
        for unica, mx, my, gano in partidas_validas(registro):
            vistas[unica] = (mx, my, gano)
        if n % 50 == 0:
            print(f"{n}/{len(jugadores)} jugadores, {len(vistas)} partidas")
    mazos = calcular(vistas.values())
    if not mazos:
        raise SystemExit("Sin datos suficientes: se conserva el meta.json anterior.")
    with open("meta.json", "w", encoding="utf-8") as f:
        json.dump({"fecha": datetime.date.today().isoformat(), "partidas": len(vistas),
                   "mazos": mazos}, f, ensure_ascii=False)
    print(f"Listo: {len(mazos)} mazos de {len(vistas)} partidas en meta.json")

if __name__ == "__main__":
    main()
