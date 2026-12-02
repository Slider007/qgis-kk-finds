"""Логика без QGIS: латинские названия, перечни Красных книг, разбор ответов iNaturalist и GBIF."""
import datetime
import json
import os
import re
import unicodedata

HERE = os.path.dirname(__file__)

# Перечни ККК: старая редакция действует по 31.12.2026, новая — с 01.01.2027
EDITIONS = [("kk2017", "№ 1028 и № 1029 (до 31.12.2026)"), ("kk2027", "№ 695 и № 696 (с 01.01.2027)")]
NEW_EDITION_FROM = datetime.date(2027, 1, 1)

ANIMALS = ("birds", "mammals", "reptiles", "amphibians", "fish", "insects", "invertebrates")
GROUP_RU = {"plants": "растения", "fungi": "грибы и лишайники", "birds": "птицы", "mammals": "млекопитающие",
            "reptiles": "пресмыкающиеся", "amphibians": "земноводные", "fish": "рыбы и миноги",
            "insects": "насекомые", "invertebrates": "другие беспозвоночные"}
# классы животных (латынь из перечней, iNaturalist и GBIF) → группа модуля
ANIMAL_CLASS = {"aves": "birds", "mammalia": "mammals", "reptilia": "reptiles", "amphibia": "amphibians",
                "actinopterygii": "fish", "petromyzoni": "fish", "petromyzontes": "fish", "petromyzonti": "fish",
                "petromyzontida": "fish", "cephalaspidomorphi": "fish", "chondrichthyes": "fish",
                "elasmobranchii": "fish", "insecta": "insects"}
INAT_ICONIC = {"Plantae": "plants", "Fungi": "fungi", "Aves": "birds", "Mammalia": "mammals",
               "Reptilia": "reptiles", "Amphibia": "amphibians", "Actinopterygii": "fish", "Insecta": "insects",
               "Arachnida": "invertebrates", "Mollusca": "invertebrates", "Animalia": "invertebrates"}

INAT_DATASET = "50c9509d-22c7-4a22-a47d-8c48425ef4a7"   # iNaturalist Research-grade в GBIF
INFRA_MARK = re.compile(r"^(subsp|ssp|var|subvar|f|forma|morpha|natio)\.?$", re.I)
PARTICLES = {"de", "ex", "et", "van", "von", "der", "den", "du", "la", "le", "in", "non", "auct", "sensu",
             "s", "l", "str", "lat", "nom", "cf", "aff", "sp", "spp", "emend", "al", "d"}
HOMOGLYPHS = str.maketrans("аеорсухкмтёАВЕКМНОРСТХ", "aeopcyxkmtëABEKMHOPCTX")   # кириллица в латыни (ГАРАНТ)
SHIFT_M = 1000          # точность хуже — координаты сдвинуты (iNaturalist прячет точку в пределах ~20 км)
GBIF_BAD = {"ZERO_COORDINATE", "COORDINATE_INVALID", "COORDINATE_OUT_OF_RANGE", "PRESUMED_SWAPPED_COORDINATE",
            "PRESUMED_NEGATED_LATITUDE", "PRESUMED_NEGATED_LONGITUDE", "COUNTRY_COORDINATE_MISMATCH",
            "COORDINATE_UNCERTAINTY_METERS_INVALID"}


def ascii_lower(s):
    s = unicodedata.normalize("NFKD", s.replace("ë", "e").replace("æ", "ae").replace("œ", "oe"))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def latin_names(text):
    """Основное название и синонимы из строки «Genus species автор, год [син.; A. syn]».

    Возвращает названия без автора: «Genus species» или «Genus species infra»; гибрид — «Genus × species».
    Сокращенный род («A. nigrum») берется из предыдущего названия.
    """
    text = " ".join(text.replace(" ", " ").replace("\xa0", " ").split()).translate(HOMOGLYPHS)
    text = re.sub(r"(?<=\S)\(", " (", text)   # «rossettiana(C. Massal.)»
    text = re.sub(r"(?<=[a-zë])\s+[xх?]\s+(?=[a-zë])", " × ", text)      # «Paeonia x litvinskjae»
    text = re.sub(r"(^|[\s\[;])[xх]\s+(?=[A-Z])", r"\1× ", text)        # «x Genus species»
    main, _, syn = text.partition("[")
    out, genus = [], None
    for part in [main] + syn.rstrip("] ").split(";"):
        words = re.sub(r"\([A-Z][a-zë]+\)", " ", part).replace("×", " × ").split()   # подрод в скобках
        while words and words[0] != "×" and not re.match(r"^([A-Z][a-zë-]+|[A-Z][a-z]?\.)$", words[0]):
            words.pop(0)
        if len(words) < 2:
            continue
        ghyb = words[0] == "×" if words else False   # гибридный род: «× Sorbocotoneaster»
        words = words[1:] if ghyb else words
        if len(words) < 2:
            continue
        g = ("× " if ghyb else "") + words.pop(0)
        if g.endswith("."):
            if not genus or not genus.startswith(g[:-1]):
                continue
            g = genus
        hybrid = bool(words) and words[0] == "×"
        if hybrid:
            words.pop(0)
        if not words or not re.fullmatch(r"[a-zë][a-zë-]+", words[0]) or words[0] in PARTICLES:
            continue
        name = [g, "×" if hybrid else None, words[0]]
        rest = words[1:]
        # подвид: «subsp. X» где угодно после эпитета (и после автора), иначе третье слово со строчной
        infra = next((rest[i + 1].lower() for i, w in enumerate(rest[:-1])   # «subsp. Woronowii» (№ 1028)
                      if INFRA_MARK.match(w) and re.fullmatch(r"[A-Za-zë][a-zë-]{2,}", rest[i + 1])), None)
        if infra is None and rest and re.fullmatch(r"[a-zë][a-zë-]{2,}", rest[0]) and rest[0] not in PARTICLES:
            infra = rest[0]
        if infra:
            name.append(infra)
        genus = genus or g
        out.append(" ".join(w for w in name if w))
    return out


def key(name):
    """Ключ сравнения: латиница в нижнем регистре без диакритики и знака гибрида."""
    return " ".join(w for w in ascii_lower(name).split() if w != "×")


def edition_for(day=None):
    return "kk2027" if (day or datetime.date.today()) >= NEW_EDITION_FROM else "kk2017"


class RedBook:
    """Перечни из redbook.json и поиск вида по латинскому названию."""

    def __init__(self, path=os.path.join(HERE, "redbook.json")):
        with open(path, encoding="utf-8") as fh:
            self.data = json.load(fh)
        self.index = {}
        for lst in ("kk2017", "kk2027", "rf"):
            for rec in self.data[lst]:
                for nm in [rec["lat"]] + rec.get("syn", []) + rec.get("acc", []):
                    self.index.setdefault(key(nm), []).append((lst, rec))
        self.by_species = {}
        for k, recs in self.index.items():
            w = k.split()
            # в перечне подвид животного (Gavia arctica arctica) — наблюдение до вида тоже показываем;
            # у растений нет: охраняется подвид, а не вид (Quercus robur pedunculiflora)
            if len(w) > 2:
                animal = [x for x in recs if x[1]["group"] in ANIMALS]
                if animal:
                    self.by_species.setdefault(" ".join(w[:2]), []).extend(animal)

    def find(self, *names):
        """{'kk2017': rec, 'kk2027': rec, 'rf': rec} для первого найденного названия (rec — запись перечня)."""
        for nm in names:
            if not nm:
                continue
            for parsed in latin_names(nm)[:1] or [nm]:
                k = key(parsed)
                w = k.split()
                # точное совпадение, затем вид для подвида и подвид для вида — по каждому перечню свое
                hits = (self.index.get(k, []) + (self.index.get(" ".join(w[:2]), []) if len(w) > 2 else [])
                        + self.by_species.get(k, []))
                if hits:
                    out = {}
                    for lst, rec in hits:
                        out.setdefault(lst, rec)
                    return out
        return {}


def group_of(kingdom=None, cls=None, iconic=None):
    """Группа наблюдения по царству и классу (GBIF) или «иконному» таксону (iNaturalist)."""
    if iconic:
        return INAT_ICONIC.get(iconic)
    k = (kingdom or "").lower()
    if k == "plantae":
        return "plants"
    if k == "fungi":
        return "fungi"
    if k == "animalia":
        return ANIMAL_CLASS.get((cls or "").lower(), "invertebrates")
    return None


def inat_record(o):
    """Наблюдение iNaturalist (/v1/observations) → словарь полей модуля; None — без координат или таксона."""
    t = o.get("taxon") or {}
    gj = o.get("geojson") or {}
    if not t.get("name") or gj.get("type") != "Point":
        return None
    acc = o.get("positional_accuracy") or o.get("public_positional_accuracy")
    shifted = bool(o.get("obscured") or o.get("geoprivacy") in ("obscured", "private")
                   or o.get("taxon_geoprivacy") in ("obscured", "private") or (acc or 0) > SHIFT_M)
    return {"source": "iNaturalist", "id": str(o["id"]), "lat_name": t["name"],
            "ru_name": t.get("preferred_common_name"), "group": group_of(iconic=t.get("iconic_taxon_name")),
            "date": o.get("observed_on"), "acc_m": acc, "obscured": shifted,
            "url": o.get("uri") or "https://www.inaturalist.org/observations/%s" % o["id"],
            "lon": gj["coordinates"][0], "lat": gj["coordinates"][1], "names": [t["name"]]}


def gbif_record(o):
    """Находка GBIF (/v1/occurrence/search) → словарь полей модуля."""
    if o.get("decimalLatitude") is None or o.get("decimalLongitude") is None:
        return None
    names = [o.get("species"), o.get("acceptedScientificName"), o.get("scientificName")]
    lat_name = next((n for n in names if n), None)
    if not lat_name:
        return None
    acc = o.get("coordinateUncertaintyInMeters")
    # informationWithheld бывает и про имя сборщика, и «точность увеличена до 81 м» — решает точность, а без нее
    # любое сокрытие/обобщение считается сдвигом
    hidden = acc is None and (o.get("informationWithheld") or o.get("dataGeneralizations"))
    shifted = bool((acc or 0) > SHIFT_M or hidden or GBIF_BAD.intersection(o.get("issues") or []))
    date = (o.get("eventDate") or "")[:10] or (str(o["year"]) if o.get("year") else None)
    return {"source": "GBIF", "id": str(o["key"]), "lat_name": (latin_names(lat_name) or [lat_name])[0],
            "ru_name": None, "group": group_of(o.get("kingdom"), o.get("class")), "date": date,
            "acc_m": acc, "obscured": shifted, "url": "https://www.gbif.org/occurrence/%s" % o["key"],
            "lon": o["decimalLongitude"], "lat": o["decimalLatitude"], "names": [n for n in names if n],
            "dataset": o.get("datasetKey")}


def apply_redbook(rec, book, edition):
    """Дописывает к находке категории ККК и ККРФ и группу/название из перечня. True — вид в перечнях."""
    hit = book.find(*rec["names"])
    kk, rf = hit.get(edition), hit.get("rf")
    rec["kk_cat"] = kk["cat"] if kk else None
    rec["rf_cat"] = rf["cat"] if rf else None
    ref = kk or rf
    # в перечне вид записан другим названием (синоним) — показать, каким
    rec["note"] = ("в перечне: " + ref["lat"]) if ref and key(ref["lat"]) != key(rec["lat_name"]) else None
    if ref:
        rec["ru_name"] = ref.get("ru") or rec["ru_name"]
        rec["group"] = ref.get("group") or rec["group"]
    return bool(ref)
