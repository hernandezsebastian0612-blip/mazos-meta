"""Genera meta.json con partidas de los últimos 7 días de jugadores de clanes destacados."""
import json, datetime, getpass, gzip, hashlib, os, time, urllib.error, urllib.request, urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

# En GitHub se usa el proxy de RoyaleAPI porque la IP cambia
API = os.environ.get("CR_API", "https://api.clashroyale.com/v1")
MAX_JUGADORES = 3000
DIAS = 7
HISTORIAL = "historial.json.gz"
ATAQUE = {"Hog Rider","Giant","Golem","Lava Hound","Balloon","Royal Giant","Electro Giant",
          "Goblin Giant","X-Bow","Mortar","Miner","Goblin Barrel","Graveyard","Ram Rider",
          "Battle Ram","Wall Breakers","Royal Hogs","Three Musketeers","Elixir Golem",
          "Goblin Drill","Skeleton Barrel"}
ESTILOS = ["Contraataque","Defensivo","Full push","Ciclo rápido","Asedio","Aéreo"]

def pedir(clave, ruta):
    req = urllib.request.Request(API + ruta, headers={"Authorization": "Bearer " + clave})
    for intento in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or intento == 3:   # 429: demasiadas consultas
                raise
            time.sleep(5 * (intento + 1))

def buscar_jugadores(clave):
    etiquetas = []
    for clan in pedir(clave, "/locations/global/rankings/clanwars?limit=100")["items"]:
        ruta = "/clans/" + urllib.parse.quote(clan["tag"]) + "/members"
        etiquetas += [m["tag"] for m in pedir(clave, ruta)["items"]]
        if len(etiquetas) >= MAX_JUGADORES:
            break
    return etiquetas[:MAX_JUGADORES]

def leer_mazo(jugador):
    """8 pares [nombre, forma] ordenados. Forma: 0 normal, 1 evolución, 2 héroe."""
    mazo = []
    for c in jugador.get("cards", []):
        bits = c.get("evolutionLevel", 0)
        mazo.append([c["name"], 2 if bits & 2 else 1 if bits & 1 else 0])
    return sorted(mazo)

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
        mx, my = leer_mazo(x), leer_mazo(y)
        if len(mx) != 8 or len(my) != 8 or x.get("crowns") == y.get("crowns"):
            continue
        texto = b["battleTime"] + "".join(sorted((x["tag"], y["tag"])))
        unica = hashlib.sha1(texto.encode()).hexdigest()[:16]
        yield unica, [b["battleTime"][:8], mx, my, x["crowns"] > y["crowns"]]

def estilo(mazo, elixir):
    n = set(mazo)
    if n & {"X-Bow", "Mortar"}: return "Asedio"
    if n & {"Lava Hound", "Balloon"}: return "Aéreo"
    if n & {"Golem", "Giant", "Electro Giant", "Goblin Giant", "Elixir Golem"}: return "Full push"
    if sum(elixir.get(c, 4) for c in mazo) / 8 <= 3.2: return "Ciclo rápido"
    if n & {"P.E.K.K.A", "Mega Knight", "Battle Ram", "Ram Rider"}: return "Contraataque"
    return "Defensivo"

def calcular(partidas, elixir):
    total = defaultdict(lambda: [0, 0])                        # mazo: [victorias, partidas]
    formas = defaultdict(Counter)                              # mazo: combinaciones usadas
    contra = defaultdict(lambda: defaultdict(lambda: [0, 0, None]))
    for _, mx, my, gano in partidas:
        for mio, rival, g in ((mx, my, gano), (my, mx, not gano)):
            mazo = tuple(c for c, _ in mio)
            total[mazo][0] += g
            total[mazo][1] += 1
            formas[mazo][tuple(f for _, f in mio)] += 1
            for carta in ATAQUE.intersection(c for c, _ in rival):
                dato = contra[mazo][carta]
                dato[0] += not g
                dato[1] += 1
                if not g or dato[2] is None:
                    dato[2] = rival

    # (victorias+5)/(partidas+10) evita premiar muestras pequeñas
    def puntaje(m): return (total[m][0] + 5) / (total[m][1] + 10)

    def ficha(m):
        rivales = [(c, d) for c, d in contra[m].items() if d[1] >= 5 and d[0] * 2 > d[1]]
        rivales.sort(key=lambda t: (t[1][0] / t[1][1], t[1][1]), reverse=True)
        return {
            "cartas": list(m), "formas": list(formas[m].most_common(1)[0][0]),
            "victorias": total[m][0], "partidas": total[m][1],
            "rivales": [{"carta": c, "gana": round(d[0] * 100 / d[1]), "partidas": d[1],
                         "mazo": [n for n, _ in d[2]], "formas": [f for _, f in d[2]]}
                        for c, d in rivales[:2]]
        }

    # Meta: exige 100 partidas; baja el mínimo solo si hay menos de 10 mazos
    for minimo in (100, 50, 20):
        aptos = [m for m in total if total[m][1] >= minimo]
        if len(aptos) >= 10:
            break
    mejores = sorted(aptos, key=puntaje, reverse=True)[:20]

    por_estilo = {}
    for e in ESTILOS:
        propios = [m for m in total if total[m][1] >= 15 and estilo(m, elixir) == e]
        por_estilo[e] = [ficha(m) for m in sorted(propios, key=puntaje, reverse=True)[:12]]
    return [ficha(m) for m in mejores], por_estilo

def main():
    clave = (os.environ.get("CR_KEY") or getpass.getpass("Pega tu clave (no se verá) y presiona Enter: ")).strip()
    catalogo = pedir(clave, "/cards")
    with open("cartas.json", "w", encoding="utf-8") as f:
        json.dump(catalogo, f, ensure_ascii=False)
    elixir = {c["name"]: c.get("elixirCost", 4) for c in catalogo["items"]}
    jugadores = buscar_jugadores(clave)

    try:
        with gzip.open(HISTORIAL, "rt", encoding="utf-8") as f:
            vistas = json.load(f)
    except (OSError, ValueError):
        vistas = {}

    def registro(tag):
        try:
            return pedir(clave, "/players/" + urllib.parse.quote(tag) + "/battlelog")
        except Exception:
            return []

    with ThreadPoolExecutor(max_workers=4) as grupo:
        for n, reg in enumerate(grupo.map(registro, jugadores), 1):
            vistas.update(partidas_validas(reg))
            if n % 250 == 0:
                print(f"{n}/{len(jugadores)} jugadores, {len(vistas)} partidas", flush=True)

    hoy = datetime.date.today()
    limite = (hoy - datetime.timedelta(days=DIAS)).strftime("%Y%m%d")
    vistas = {k: v for k, v in vistas.items() if v[0] >= limite}
    with gzip.open(HISTORIAL, "wt", encoding="utf-8") as f:
        json.dump(vistas, f)

    mazos, estrategias = calcular(vistas.values(), elixir)
    if not mazos:
        raise SystemExit("Sin datos suficientes: se conserva el meta.json anterior.")
    with open("meta.json", "w", encoding="utf-8") as f:
        json.dump({"fecha": hoy.isoformat(), "partidas": len(vistas),
                   "mazos": mazos, "estrategias": estrategias}, f, ensure_ascii=False)
    print(f"Listo: {len(mazos)} mazos de {len(vistas)} partidas")
    for e, lista in estrategias.items():
        print(f"  {e}: {len(lista)} mazos")

if __name__ == "__main__":
    main()
