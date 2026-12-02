"""Собирает kk_finds/redbook.json — перечни видов Красных книг из текстов нормативов (ГАРАНТ, _НОРМАТИВЫ/_txt).

Запуск: python3 tools/build_redbook.py [папка с текстами]
  kk2017 — ККК, действует до 31.12.2026: постановления губернатора КК от 22.12.2017 № 1028 (растения и грибы,
           прил. 1) и № 1029 (животные, прил. 1), категория — графа «Красная книга КК 2017»;
  kk2027 — ККК с 01.01.2027: постановления от 07.11.2025 № 695 и № 696 (прил. 1), категория «редкость, угроза, меры»;
  rf     — ККРФ: приказы Минприроды от 23.05.2023 № 320 (растения и грибы) и от 24.03.2020 № 162 (животные).
"""
import glob
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kk_finds"))
from core import ANIMAL_CLASS, ANIMALS, HOMOGLYPHS, latin_names  # noqa: E402

if len(sys.argv) < 2:
    sys.exit("Укажите папку с текстами перечней: python3 tools/build_redbook.py <папка>")
TXT = sys.argv[1]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kk_finds", "redbook.json")
STATUS = re.compile(r"^(\d[АБаб]?)[,\s]*([А-ЯA-Z]{2})$")
STATUS_LOOSE = re.compile(r"^\d?[АБВабв]?[,\s]*[А-ЯA-Z]{2}$")   # «КК 2007» бывает без цифры: «Б, УИ»
FUNGI = re.compile(r"mycota|грибы|lichen|лишайн", re.I)


def read(mask):
    path = glob.glob(os.path.join(TXT, mask))
    if len(path) != 1:
        sys.exit("Не найден (или не один) файл %s в %s" % (mask, TXT))
    text = open(path[0], encoding="utf-8").read().replace(" ", " ").replace("\xa0", " ")
    return text.split("\n")


def part1(lines):
    """Только приложение 1 (перечень занесенных таксонов)."""
    start = next(i for i, l in enumerate(lines) if re.match(r"\s*Перечень\s+(таксонов|объектов)", l))
    end = next((i for i, l in enumerate(lines) if i > start and re.match(r"\s*Приложение\s+(N\s*)?2\b", l)),
               len(lines))
    return lines[start:end]


def clean(s):
    return " ".join(s.split()).strip(" ,")


def group_line(line, group, animals):
    """Группа по заголовку раздела («Класс Птицы - Aves», «Отдел ... Ascomycota»)."""
    if animals:
        m = re.search(r"Класс\s.*?[-–]\s*(?:Classis\s+)?([A-Za-z]+)", line)
        return ANIMAL_CLASS.get(m.group(1).lower(), "invertebrates") if m else group
    if re.search(r"Отдел|Phyl+um|ГРИБЫ|ЛИШАЙНИКИ|Lichenes|Divisio", line):
        return "fungi" if FUNGI.search(line) else "plants"
    return group


# опечатки текстов ГАРАНТ: исходная латынь → исправленная (по другим перечням)
# явные опечатки в латыни (слово → верное; по соседнему перечню или справочнику). Исходное написание остается синонимом
TYPOS = {"Pantera": "Panthera", "truncates": "truncatus", "polyxna": "polyxena", "Tadoma": "Tadorna",
         "Omssus": "Orussus", "lucema": "lucerna", "Pamopes": "Parnopes", "ariosi": "ariasi",
         "handtirschi": "handlirschi", "simplicicomis": "simplicicornis", "discicoltis": "discicollis",
         "holocericea": "holosericea", "omata": "ornata", "amoldii": "arnoldii", "acuticomis": "acuticornis",
         "bechsteini": "bechsteinii", "Antropoides": "Anthropoides", "Barhastella": "Barbastella",
         "lulreola": "lutreola", "lgoskii": "igoskii", "Diospyrus": "Diospyros", "Hippurus": "Hippuris",
         "Erytronium": "Erythronium", "Dolichorriza": "Dolichorrhiza", "Saturea": "Satureja",
         "arientina": "arietina", "gamospala": "gamosepala", "vassilczekoi": "vassilczenkoi",
         "Mesoptichia": "Mesoptychia", "Zeryntha": "Zerynthia"}
CAT = str.maketrans("ABCEHKMOPTXY", "АВСЕНКМОРТХУ")   # латинские двойники в категориях → кириллица
FIXES = {"Xylocopa Gerstaecker, 1872": "Xylocopa valga Gerstaecker, 1872",   # № 696, 328; в № 1029 — valga
         "Gypsfulvus (Hablizl, 1783)": "Gyps fulvus (Hablizl, 1783)"}         # № 696, 466
FAILED = []


def rec(n, lat, ru, group, cat, src):
    lat = FIXES.get(lat.strip(), lat).replace("^(x )", "× ")   # № 320: знак гибрида верхним индексом
    fixed = " ".join(TYPOS.get(w, w) for w in lat.split())
    names = latin_names(fixed)
    if names and fixed != lat:
        names += [nm for nm in latin_names(lat)[:1] if nm not in names]
    if not names:   # опечатка в тексте: видовой эпитет с прописной («Athous Igoskii»)
        w = lat.split()
        names = latin_names(" ".join(w[:1] + [w[1].lower()] + w[2:])) if len(w) > 1 else []
    if not names:
        FAILED.append("%s № %s: %r" % (src, n, lat))
        return None
    syn = [nm for nm in dict.fromkeys(names[1:]) if nm != names[0]]
    return {"n": int(n), "lat": names[0], "syn": syn, "ru": clean(ru), "group": group,
            "cat": clean(cat).upper().translate(CAT)}


def p1028():
    """№ 1028: каждая графа — отдельная строка: номер, латынь (1–2 строки), русское, «КК 2007», «КК 2017»."""
    lines = part1(read("*№ 1028 *"))
    group, out = "plants", []
    heads = [i for i, l in enumerate(lines) if re.fullmatch(r"\d{1,3}", l.strip()) and i + 1 < len(lines)
             and not re.match(r"(Phyl+um|Phullum|Classi[cs]|Subclassis|Ordo|Fam\.)\s", lines[i + 1].strip())
             and re.match(r"(×\s*|[xх]\s+)?[A-Z][a-zë-]+\s+(×\s*|[xх]\s+)?[a-zëA-Z]",
                          lines[i + 1].strip().translate(HOMOGLYPHS))]
    for k, i in enumerate(heads):
        for l in lines[(heads[k - 1] if k else 0):i]:
            group = group_line(l, group, False)
        block = [l.strip() for l in lines[i + 1:(heads[k + 1] if k + 1 < len(heads) else len(lines))]]
        j, lat, ru = 0, [], []
        while j < len(block) and block[j] and not re.match(r"[БГДЁЖЗИЙЛПФЦЧШЩЪЫЬЭЮЯ]|[А-ЯЁ][а-яё]", block[j]):
            lat.append(block[j])
            j += 1
        while j < len(block) and block[j] and not STATUS_LOOSE.match(block[j]):
            ru.append(block[j])
            j += 1
        # после русского названия — «КК 2007» (бывает пустой), затем «КК 2017»
        rest = [b for b in block[j:j + 3]]
        cat = rest[1] if len(rest) > 1 and STATUS.match(rest[1]) else (rest[0] if rest and STATUS.match(rest[0]) else "")
        m = STATUS.match(cat)
        if not m:
            sys.exit("1028: не разобрана категория у %s: %r" % (lat, block[:8]))
        out.append(rec(lines[i].strip(), " ".join(lat), " ".join(ru), group, m.group(1) + " " + m.group(2), "1028"))
    return out


def tabs(lines, src, animals, cols):
    """Таблица с табуляцией: cols(cells) → (номер, латынь, русское, категория)."""
    group, out = ("invertebrates" if animals else "plants"), []
    lines = list(lines)
    for i, l in enumerate(lines):   # строка таблицы, перенесенная внутри графы: склеить со следующей
        while re.match(r"\d{1,4}\.?\t", l) and l.count("\t") < 4 and i + 1 < len(lines):
            l = lines[i] = l + " " + lines.pop(i + 1)
    for l in lines:
        cells = [c.strip() for c in l.split("\t")]
        if len(cells) > 1 and cells[1].isdigit():   # строка с номерами граф
            continue
        if re.match(r"\t-\s", l) and out:   # № 162: подстрока вида — подвид («P. p. orientalis») или популяция
            name, cat = cells[1].lstrip("- ").strip(), clean(", ".join(c for c in cells[2:5] if c))
            parent = out[-1]
            ru, sep, lat = name.rpartition(" - ")
            if sep and re.match(r"[A-Z]", lat):
                g, sp = parent["lat"].split()[:2]
                w = lat.split()
                w = [g if i == 0 and x.endswith(".") else sp if i == 1 and x.endswith(".") else x
                     for i, x in enumerate(w)]
                r = rec(parent["n"], " ".join(w), ru, parent["group"], cat, src)
                if r:
                    out.append(r)
                    continue
            if cat and cat not in parent["cat"]:   # популяции: категории через «;»
                parent["cat"] = "; ".join(c for c in (parent["cat"], cat) if c)
            continue
        if not re.fullmatch(r"\d{1,4}\.?", cells[0]):
            group = group_line(l, group, animals)
            continue
        n, lat, ru, cat = cols(cells)
        r = rec(n.rstrip("."), lat, ru, group, cat, src)
        if r:
            out.append(r)
    return out


def p320():
    group, out = "plants", []
    for l in part1(read("*№ 320 *")):
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        if len(cells) >= 3 and re.fullmatch(r"\d+\.", cells[0]):
            ru, _, lat = cells[1].partition(" - ")
            out.append(rec(cells[0][:-1], lat, ru, group, ", ".join(cells[2:]), "320"))
        else:
            group = group_line(l, group, False)
    return out


KINGDOM = {"plants": "Plantae", "fungi": "Fungi"}
# названия, под которыми вид записан в iNaturalist, если GBIF их не связывает
MANUAL_ACC = {"Allancastria caucasica": ["Zerynthia caucasica"],
              "Helleborus caucasicus": ["Helleborus orientalis"]}   # iNat и GBIF называют его orientalis (2026-12-02)
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_raw", "gbif_match.json")


def gbif_accepted(data):
    """Принятые названия GBIF для названий перечней («acc»): iNaturalist и GBIF пишут вид по современной
    таксономии (Allancastria caucasica → Zerynthia caucasica). Кэш — tools/_raw/gbif_match.json."""
    cache = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
    todo = {(nm, KINGDOM.get(r["group"], "Animalia")) for k in ("kk2017", "kk2027", "rf") for r in data[k]
            for nm in [r["lat"]] + r["syn"]}
    todo = [t for t in todo if "|".join(t) not in cache]

    def match(t):
        q = urllib.parse.urlencode({"name": t[0].replace("× ", "").replace(" ×", ""), "kingdom": t[1], "strict": "true"})
        req = urllib.request.Request("https://api.gbif.org/v1/species/match?" + q,
                                     headers={"User-Agent": "AltanEco-QGIS-kk_finds-build/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
        ok = d.get("matchType") == "EXACT" and d.get("status") in ("SYNONYM", "HOMOTYPIC_SYNONYM",
                                                                    "HETEROTYPIC_SYNONYM", "PROPARTE_SYNONYM")
        return "|".join(t), (d.get("species") if ok and d.get("rank") == "SPECIES" else
                             (d.get("canonicalName") or "") if ok and d.get("acceptedUsageKey") else "")

    with ThreadPoolExecutor(8) as ex:
        for k, v in ex.map(match, todo):
            cache[k] = v
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(cache, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    n = 0
    for k in ("kk2017", "kk2027", "rf"):
        for r in data[k]:
            kingdom = KINGDOM.get(r["group"], "Animalia")
            own = {x.lower() for x in [r["lat"]] + r["syn"]}
            # только перенос в другой род с тем же эпитетом (Larus genei → Chroicocephalus genei); если GBIF
            # объединяет виды (Buxus colchica → B. sempervirens), обычный вид стал бы «краснокнижным»
            acc = [a for a in dict.fromkeys(cache.get(nm + "|" + kingdom) for nm in [r["lat"]] + r["syn"])
                   if a and a.lower() not in own and len(a.split()) > 1
                   and any(a.split()[1][:5] == nm.split()[1][:5] for nm in [r["lat"]] + r["syn"])]
            # у растений подвид, сведенный GBIF в вид (Pinus brutia pityusa → Pinus brutia), — не синоним вида
            if r["group"] not in ANIMALS:
                lumped = {" ".join(nm.split()[:2]) for nm in [r["lat"]] + r["syn"] if len(nm.split()) > 2}
                acc = [a for a in acc if a not in lumped]
            acc += [a for a in MANUAL_ACC.get(r["lat"], []) if a not in acc]
            if acc:
                r["acc"] = acc
                n += 1
    print("принятых названий GBIF добавлено:", n)


def main():
    kk2027 = lambda c: (c[0], c[2], c[1], ", ".join(c[3:6]))   # № 695/696: №, русское, латынь, редкость, угроза, меры
    data = {
        "_about": "Перечни видов Красных книг для модуля «Краснокнижные находки». Собрано tools/build_redbook.py. "
                  "lat — название без автора, syn — синонимы из перечня, acc — принятое название GBIF (если в перечне "
                  "синоним), cat — категория, group — группа модуля.",
        "sources": {
            "kk2017": "Постановления губернатора КК от 22.12.2017 № 1028 (ред. 27.11.2024) и № 1029 "
                      "(ред. 05.02.2025), прил. 1; действуют до 31.12.2026",
            "kk2027": "Постановления губернатора КК от 07.11.2025 № 695 (ред. 26.11.2026) и № 696 "
                      "(ред. 23.07.2026), прил. 1; действуют с 01.01.2027",
            "rf": "Приказы Минприроды России от 23.05.2023 № 320 и от 24.03.2020 № 162 (ред. 28.05.2026)",
        },
        "kk2017": p1028() + tabs(part1(read("*№ 1029 *")), "1029", True, lambda c: (c[0], c[1], c[2], c[4])),
        "kk2027": tabs(part1(read("*№ 695 *")), "695", False, kk2027)
                  + tabs(part1(read("*№ 696 *")), "696", True, kk2027),
        "rf": p320() + tabs(part1(read("*№ 162 *")), "162", True,
                            lambda c: (c[0], c[1].rpartition(" - ")[2], c[1].rpartition(" - ")[0], ", ".join(c[2:5]))),
    }
    for k in ("kk2017", "kk2027", "rf"):
        data[k] = [r for r in data[k] if r]
        for r in data[k]:   # вид без категории, а у подвидов она есть (№ 162: Panthera pardus) — категории подвидов
            if not r["cat"]:
                r["cat"] = "; ".join(dict.fromkeys(x["cat"] for x in data[k] if x["n"] == r["n"] and x is not r
                                                   and x["group"] == r["group"] and x["cat"]))
    if FAILED:
        sys.exit("Не разобраны названия:\n" + "\n".join(FAILED))
    gbif_accepted(data)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=0)
    for k in ("kk2017", "kk2027", "rf"):
        groups = {}
        for r in data[k]:
            groups[r["group"]] = groups.get(r["group"], 0) + 1
        print(k, len(data[k]), groups)


if __name__ == "__main__":
    main()
