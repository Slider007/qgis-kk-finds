"""Собирает kk_finds/ranges.gpkg — места обитания (произрастания) видов Красной книги КК
с сайта «Красная книга Краснодарского края» (https://redbook.krasnodar.ru/redbook).

Запуск: python3 tools/build_ranges.py
Сайт открывается только с российских адресов. Если отсюда недоступен — через компьютер
в России по ssh (Windows, PowerShell): RB_SSH=<имя хоста> python3 tools/build_ranges.py
Нужен ogr2ogr (берется из QGIS в /Applications). Контуры упрощаются с допуском 0,0002° (~20 м):
исходные контуры — квадраты сетки ~10 км, точность от этого не меняется, а файл в 2,5 раза меньше.
"""
import base64
import glob
import json
import os
import subprocess
import sys
import urllib.request

SITE = "https://redbook.krasnodar.ru"
HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "_raw")
OUT = os.path.join(HERE, "..", "kk_finds", "ranges.gpkg")

# классы данных сайта и нужные поля (alias → наше имя)
SPECIES = {
    "animals": ("6331b57c736b542a20487bc2", {
        "prop_792e37ff2c9348919db200e7b59fb36f": "n",
        "prop_61c73cbf0c444b0fbcacbea180705247": "ru",
        "prop_804a85fd5f5a482f8470f4af94adc58a": "lat",
        "prop_68db7f5cce1c4d9e8f508d84325140e4": "cls",
        "prop_0907b2909aa547fc9b6b567677337fd1": "kk2017",
    }),
    "plants": ("6331b5a5736b542a20487bc3", {
        "prop_ec3b35422dfc422fb36379bde61ba795": "n",
        "prop_da8fa5271ff74750a3e1796c2a1a042d": "ru",
        "prop_90748b906c7d4da193f887ff6325c7ff": "lat",
        "prop_85bc80b21a884acf9b4f7da864009b53": "cls",
        "prop_9ad1a9f2266545b6a5e6f63f02498e2e": "kk2017",
    }),
}
HABITATS = {   # класс: (геометрия, наименование, ссылка на вид, тип места)
    "animals": ("63323629736b542a20487bc4", "prop_c3868d6681d14431bb5ae5a1f6bf9f51",
                "prop_a15e16821dde45c793885f0ea6a5202f", "prop_935adc89b60d4514ac6401f30937cbed",
                "prop_d5664649959c4a13b21563069c2a0674"),
    "plants": ("63323e4d736b542a20487bc5", "prop_13cbb76d1dde4df99ab73ff24b6ffe75",
               "prop_a305a143f2374ac1b769af8580230219", "prop_afaa7016a8f24d5da37d6c5e833eac62",
               "prop_aaf8b67b534b4f65a44c2b9244b88d23"),
}


def call(path, body):
    """POST к API сайта с гостевым токеном. Токен не выходит за пределы запроса: при работе через ssh
    он получается на удаленной машине и не попадает ни в аргументы команды, ни в сообщения об ошибках."""
    data = json.dumps(body, ensure_ascii=False).encode()
    auth = SITE + "/v1/AuthenticationApi/authenticateGuest"
    host = os.environ.get("RB_SSH")
    if not host:
        with urllib.request.urlopen(urllib.request.Request(auth, data=b"{}", method="POST",
                                    headers={"Content-Type": "application/json"}), timeout=60) as r:
            token = json.load(r)["token"]
        req = urllib.request.Request(SITE + path, data=data, method="POST",
                                     headers={"Content-Type": "application/json; charset=utf-8",
                                              "Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)
    ps = ("$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
          "$t=(Invoke-RestMethod -Method POST -Uri '%s' -ContentType 'application/json' -Body '{}').token; "
          "$b=[Convert]::FromBase64String('%s'); "
          "$r=Invoke-WebRequest -Uri '%s%s' -Method POST -Headers @{Authorization=('Bearer '+$t)} -UseBasicParsing "
          "-ContentType 'application/json; charset=utf-8' -Body $b; "
          "[Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())") % (auth, base64.b64encode(data).decode(),
                                                                              SITE, path)
    res = subprocess.run(["ssh", "-o", "BatchMode=yes", "--", host, "powershell -NoProfile -Command \"%s\"" % ps],
                         capture_output=True, timeout=900)
    if res.returncode:
        sys.exit("Сайт не ответил через %s (код %d)." % (host, res.returncode))
    return json.loads(res.stdout.decode("utf-8"))


def load(cls, aliases):
    """Все записи класса данных сайта (кэш в tools/_raw)."""
    path = os.path.join(RAW, cls + ".json")
    if not os.path.exists(path):
        d = call("/v1/DataApi/%s/data/" % cls, {"skip": 0, "take": 10000, "aliases": aliases})
        if d["totalCount"] != len(d["items"]):
            sys.exit("%s: получено %d из %d" % (cls, len(d["items"]), d["totalCount"]))
        os.makedirs(RAW, exist_ok=True)
        json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return json.load(open(path, encoding="utf-8"))["items"]


def props(item):
    out = {p["alias"]: p.get("value") for p in item["ownProperties"]}
    for p in item.get("linkedProperties", []):
        out[p["alias"]] = [v.get("value") for v in p["values"]], [v.get("instanceId") for v in p["values"]]
    return out


def text(v):
    if isinstance(v, tuple):   # ссылка на справочник: список значений
        v = "; ".join(x for x in v[0] if x)
    return " ".join(str(v).split()) if v not in (None, "") else None


def main():
    feats = []
    for kind in ("plants", "animals"):
        cls, fields = SPECIES[kind]
        species = {}
        for it in load(cls, list(fields)):
            p = props(it)
            species[it["id"]] = {name: text(p.get(a)) for a, name in fields.items()}
        hcls, geom, name, sp, tip = HABITATS[kind]
        n = 0
        for it in load(hcls, [geom, name, sp, tip]):
            p = props(it)
            g = p.get(geom)
            ids = p.get(sp, ([], []))[1]
            if not g or not ids or ids[0] not in species:
                continue
            g = dict(g)
            g.pop("crs", None)
            s = species[ids[0]]
            feats.append({"type": "Feature", "geometry": g, "properties": {
                "kind": kind, "n": s["n"], "ru_name": s["ru"], "lat_name": s["lat"], "taxon_class": s["cls"],
                "kk2017": s["kk2017"], "name": text(p.get(name)), "rng_type": text(p.get(tip))}})
            n += 1
        print(kind, "видов", len(species), "контуров", n)
    tmp = os.path.join(RAW, "ranges.geojson")
    json.dump({"type": "FeatureCollection", "features": feats}, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    ogr = sorted(glob.glob("/Applications/QGIS*.app/Contents/MacOS/ogr2ogr")
                 + glob.glob("/Applications/QGIS*.app/Contents/MacOS/bin/ogr2ogr"))
    if not ogr:
        sys.exit("Не найден ogr2ogr: нужен QGIS в /Applications.")
    new = OUT + ".new"   # старый файл заменяется только после удачной сборки
    if os.path.exists(new):
        os.remove(new)
    res = ogr[-1].split("/Contents/")[0] + "/Contents/Resources"
    env = dict(os.environ)
    for k, sub in (("PROJ_DATA", "proj"), ("GDAL_DATA", "gdal")):
        env[k] = next((d for d in (res + "/qgis/" + sub, res + "/" + sub) if os.path.isdir(d)), "")
    subprocess.run([ogr[-1], "-f", "GPKG", new, tmp, "-nln", "ranges", "-a_srs", "EPSG:4326",
                    "-nlt", "MULTIPOLYGON", "-simplify", "0.0002", "-lco", "SPATIAL_INDEX=YES", "-dsco", "VERSION=1.2"], check=True, env=env)
    os.replace(new, OUT)
    print(os.path.relpath(OUT), os.path.getsize(OUT) // 1024, "КБ")


if __name__ == "__main__":
    main()
