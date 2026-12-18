import csv
import datetime
import html as html_lib
import io
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

TJK_BASE = "https://www.tjk.org"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
}

TURKISH_CITIES = {
    "İstanbul", "Ankara", "İzmir", "Bursa", "Adana",
    "Şanlıurfa", "Kocaeli", "Elazığ", "Diyarbakır", "Antalya",
}


def _clean_text(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw)
    txt = html_lib.unescape(txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _norm_tr(s: str) -> str:
    """Lowercase helper that handles Turkish İ -> i without combining dot."""
    return s.replace("İ", "i").replace("I", "ı").lower().replace("\u0307", "")


def _fetch_url(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def normalize_date_str(date_str: Optional[str] = None) -> str:
    """Returns DD/MM/YYYY."""
    if not date_str:
        return datetime.date.today().strftime("%d/%m/%Y")
    date_str = date_str.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        y, m, d = date_str.split("-")
        return f"{d}/{m}/{y}"
    if re.match(r"^\d{2}\.\d{2}\.\d{4}$", date_str):
        return date_str.replace(".", "/")
    return date_str


def fetch_cities(date_str: Optional[str] = None) -> List[Dict[str, Any]]:
    """Fetches available hippodromes for the given date from TJK."""
    tarih = normalize_date_str(date_str)
    q_tarih = urllib.parse.quote(tarih, safe="")
    url = f"{TJK_BASE}/TR/YarisSever/Info/Page/GunlukYarisProgrami?QueryParameter_Tarih={q_tarih}&Era=today"
    page_html = _fetch_url(url)

    pattern = re.compile(
        r"/TR/YarisSever/Info/Sehir/GunlukYarisProgrami\?SehirId=(\d+)&amp;QueryParameter_Tarih=([^&\"']+)&amp;SehirAdi=([^&\"']+)"
    )
    seen = set()
    cities: List[Dict[str, Any]] = []
    for sehir_id, _, sehir_adi_enc in pattern.findall(page_html):
        if sehir_id in seen:
            continue
        seen.add(sehir_id)
        sehir_adi = urllib.parse.unquote(sehir_adi_enc)
        is_tr = any(tr_city.lower() in sehir_adi.lower() for tr_city in TURKISH_CITIES) or (
            "abd" not in sehir_adi.lower()
            and "avustralya" not in sehir_adi.lower()
            and "afrika" not in sehir_adi.lower()
            and "kanada" not in sehir_adi.lower()
            and "bahrain" not in sehir_adi.lower()
            and "ingiltere" not in sehir_adi.lower()
            and "fransa" not in sehir_adi.lower()
            and "karma" not in sehir_adi.lower()
        )
        cities.append({
            "sehir_id": sehir_id,
            "sehir_adi": sehir_adi,
            "is_turkey": is_tr,
            "date": tarih,
        })

    # Sort Turkish hippodromes first
    cities.sort(key=lambda c: (0 if c["is_turkey"] else 1, c["sehir_adi"]))
    return cities


def _parse_race_header(header_text: str) -> Dict[str, Any]:
    """Parses race title/details text like '1. Koşu 17.15 ŞARTLI 5/DHÖW , 4 ve Yukarı Araplar, 57.50 kg, 59.50 kg, 2200 Sentetik , E.İ.D. : 2.30.12'."""
    no_match = re.search(r"(\d+)\.\s*Koşu", header_text)
    time_match = re.search(r"(\d{2}[.:]\d{2})", header_text)
    dist_match = re.search(r"(\d{3,4})\s*(Çim|Kum|Sentetik)", header_text, re.I)
    eid_match = re.search(r"E\.İ\.D\.?\s*:\s*([0-9.]+)", header_text)

    race_no = int(no_match.group(1)) if no_match else 0
    race_time = time_match.group(1).replace(".", ":") if time_match else ""
    distance = int(dist_match.group(1)) if dist_match else 0
    surface = dist_match.group(2).capitalize() if dist_match else "Kum"
    eid = eid_match.group(1) if eid_match else ""

    return {
        "race_no": race_no,
        "time": race_time,
        "distance": distance,
        "surface": surface,
        "best_track_time": eid,
        "summary": header_text,
    }


def _parse_float_tr(val: str) -> Optional[float]:
    val = val.strip().replace(",", ".")
    m = re.search(r"[-+]?\d+(?:\.\d+)?", val)
    return float(m.group(0)) if m else None


def _parse_int(val: str) -> Optional[int]:
    m = re.search(r"\d+", val.strip())
    return int(m.group(0)) if m else None


def _parse_agf(val: str) -> Dict[str, Any]:
    # e.g. "%29(1)" or "%14(3)"
    pct_match = re.search(r"%?\s*(\d+(?:[.,]\d+)?)", val)
    rank_match = re.search(r"\((\d+)\)", val)
    return {
        "agf_pct": float(pct_match.group(1).replace(",", ".")) if pct_match else 0.0,
        "agf_rank": int(rank_match.group(1)) if rank_match else None,
        "agf_raw": val.strip(),
    }


def _parse_best_time_seconds(val: str) -> Optional[float]:
    # e.g. "2.33.48 ..." or "1.12.05" -> seconds
    m = re.search(r"(\d+)\.(\d{2})\.(\d{2})", val)
    if not m:
        return None
    mins = int(m.group(1))
    secs = int(m.group(2))
    hundredths = int(m.group(3))
    return mins * 60.0 + secs + hundredths / 100.0


def fetch_city_program(sehir_id: str, sehir_adi: str, date_str: Optional[str] = None) -> Dict[str, Any]:
    """Fetches and parses all races for a city on the given date from TJK."""
    tarih = normalize_date_str(date_str)
    q_tarih = urllib.parse.quote(tarih, safe="")
    q_adi = urllib.parse.quote(sehir_adi, safe="")
    url = (
        f"{TJK_BASE}/TR/YarisSever/Info/Sehir/GunlukYarisProgrami"
        f"?SehirId={sehir_id}&QueryParameter_Tarih={q_tarih}&SehirAdi={q_adi}&Era=today"
    )
    page_html = _fetch_url(url, timeout=20)
    # Strip script and style tags so text extraction is clean and fast
    page_clean = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page_html, flags=re.S | re.I)

    # Track & weather condition
    weather_info = ""
    head_text = _clean_text(page_clean[:40000])
    w_match = re.search(r"((?:Çim|Kum|Sentetik):\s*.*?Nem\s*%\d+)", head_text)
    if w_match:
        weather_info = w_match.group(1).strip()
    else:
        w2 = re.search(r"(Hava:\s*[^|]+)", head_text)
        if w2:
            weather_info = w2.group(1).strip()[:180]

    # Split into race blocks by table occurrences and preceding race-details
    tables = list(re.finditer(r"<table[^>]*>(.*?)</table>", page_clean, re.S))
    races: List[Dict[str, Any]] = []
    prev_end = 0

    for idx, tbl_match in enumerate(tables):
        tbl_html = tbl_match.group(1)
        pre_clean = _clean_text(page_clean[prev_end:tbl_match.start()])
        prev_end = tbl_match.end()

        m_k = list(re.finditer(
            r"(\d+\.\s*Koşu\s+\d{2}[.:]\d{2}\s+(?!\d+\.\s*Koşu|Tüm\s+Koşular).*?)(?:Ikramiye|İkramiye|Koşu Bilgisi|$)",
            pre_clean,
        ))
        if m_k:
            header_txt = m_k[-1].group(1).strip()
        else:
            m_k2 = list(re.finditer(r"(\d+\.\s*Koşu[^|]{3,200})", pre_clean))
            header_txt = m_k2[-1].group(1).strip() if m_k2 else f"{idx + 1}. Koşu"

        race_meta = _parse_race_header(header_txt)
        if race_meta["race_no"] == 0:
            race_meta["race_no"] = idx + 1

        # Detect Altılı Ganyan start markers (TJK places bet notices right below each race table)
        post_raw = page_clean[tbl_match.end():tbl_match.end() + 2500]
        post_clean = _clean_text(post_raw)
        next_race_m = re.search(r"\d+\.\s*Koşu\s+\d{2}[.:]\d{2}", post_clean)
        if next_race_m:
            post_clean = post_clean[:next_race_m.start()]
        post_norm = _norm_tr(post_clean)
        race_meta["starts_altili_1"] = bool(re.search(r"1\.\s*6['’]?l[ıi]\s*ganyan", post_norm))
        race_meta["starts_altili_2"] = bool(re.search(r"2\.\s*6['’]?l[ıi]\s*ganyan", post_norm))
        if not race_meta["starts_altili_1"] and not race_meta["starts_altili_2"]:
            if re.search(r"6['’]?l[ıi]\s*ganyan\s+bu\s+koşudan\s+başlar", post_norm):
                race_meta["starts_altili_1"] = True

        # Parse table headers
        ths = [_clean_text(th) for th in re.findall(r"<th[^>]*>(.*?)</th>", tbl_html, re.S)]
        tbody_m = re.search(r"<tbody[^>]*>(.*?)</tbody>", tbl_html, re.S)
        if not tbody_m:
            continue

        rows = re.findall(r"<tr([^>]*)>(.*?)</tr>", tbody_m.group(1), re.S)
        horses: List[Dict[str, Any]] = []

        # Map column indices dynamically
        col_map: Dict[str, int] = {}
        for c_i, h_name in enumerate(ths):
            hl = _norm_tr(h_name)
            if hl == "n" or hl == "no":
                col_map["no"] = c_i
            elif "at ismi" in hl or hl == "at":
                col_map["name"] = c_i
            elif "yaş" in hl:
                col_map["age"] = c_i
            elif "orijin" in hl:
                col_map["origin"] = c_i
            elif "sıklet" in hl or "kilo" in hl:
                col_map["weight"] = c_i
            elif "jokey" in hl:
                col_map["jockey"] = c_i
            elif "sahip" in hl:
                col_map["owner"] = c_i
            elif "antrenör" in hl:
                col_map["trainer"] = c_i
            elif hl == "st":
                col_map["gate"] = c_i
            elif hl == "hp":
                col_map["hp"] = c_i
            elif "son 6" in hl:
                col_map["last_6"] = c_i
            elif hl == "kgs":
                col_map["kgs"] = c_i
            elif hl == "s20":
                col_map["s20"] = c_i
            elif "en iyi" in hl:
                col_map["best_time"] = c_i
            elif hl == "gny":
                col_map["ganyan"] = c_i
            elif hl == "agf":
                col_map["agf"] = c_i

        for tr_attrs, tr_body in rows:
            raw_tds = re.findall(r"<td[^>]*>(.*?)</td>", tr_body, re.S)
            tds = [_clean_text(td) for td in raw_tds]
            if len(tds) < 6:
                continue

            at_id_m = re.search(r"QueryParameter_AtId=(\d+)", tr_body)
            at_id = at_id_m.group(1) if at_id_m else None

            def get_col(key: str, default: str = "") -> str:
                ci = col_map.get(key)
                if ci is not None and ci < len(tds):
                    return tds[ci]
                return default

            name_raw = get_col("name")
            if not name_raw:
                continue
            # Clean TJK equipment tooltip descriptions
            name_clean = re.sub(
                r"\s+(?:KG|K|DB|SKG|SK|YP|BB|SGKR|GKR|ÖG|TGK|TS)\s+[^.]+?ifade eder\.",
                "",
                name_raw,
                flags=re.I,
            ).strip()

            scratched = "koşmaz" in tr_attrs.lower() or "kosmaz" in tr_attrs.lower() or "koşmaz" in name_raw.lower()
            jockey_raw = get_col("jockey")
            is_apprentice = "ap" in jockey_raw.lower() or "apranti" in jockey_raw.lower()
            jockey_clean = re.sub(r"\b(AP|Apranti)\b", "", jockey_raw, flags=re.I).strip()

            agf_parsed = _parse_agf(get_col("agf"))
            best_raw = get_col("best_time")
            best_sec = _parse_best_time_seconds(best_raw)
            best_disp_m = re.search(r"(\d+\.\d{2}\.\d{2})", best_raw)
            best_disp = best_disp_m.group(1) if best_disp_m else ("-" if not best_raw else best_raw[:12])
            hippo_m = re.search(r"Bu derece\s+(.+?)\s+Hipodromu", best_raw)
            best_hippo = hippo_m.group(1).strip() if hippo_m else ""

            horses.append({
                "at_id": at_id,
                "no": _parse_int(get_col("no")) or (len(horses) + 1),
                "name": name_clean,
                "age": get_col("age"),
                "origin": get_col("origin"),
                "weight": _parse_float_tr(get_col("weight")) or 55.0,
                "jockey": jockey_clean,
                "is_apprentice": is_apprentice,
                "owner": get_col("owner"),
                "trainer": get_col("trainer"),
                "gate": _parse_int(get_col("gate")) or 0,
                "hp": _parse_int(get_col("hp")) or 0,
                "last_6": get_col("last_6"),
                "kgs": _parse_int(get_col("kgs")),
                "s20": _parse_int(get_col("s20")) or 0,
                "best_time": best_disp,
                "best_time_sec": best_sec,
                "best_time_hippodrome": best_hippo,
                "ganyan": _parse_float_tr(get_col("ganyan")),
                "agf_pct": agf_parsed["agf_pct"],
                "agf_rank": agf_parsed["agf_rank"],
                "agf_raw": agf_parsed["agf_raw"],
                "scratched": scratched,
            })

        if horses:
            races.append({
                **race_meta,
                "horses": horses,
            })

    return {
        "source": "TJK Canlı",
        "city": sehir_adi,
        "sehir_id": sehir_id,
        "date": tarih,
        "weather": weather_info,
        "races": races,
    }


def parse_uploaded_csv(csv_text: str, city_name: str = "Özel Program") -> Dict[str, Any]:
    """Parses either TJK CSV format (semicolon-delimited) or standard comma CSV."""
    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("CSV içeriği boş.")

    delimiter = ";" if lines[0].count(";") >= lines[0].count(",") else ","
    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delimiter)

    races_by_no: Dict[int, Dict[str, Any]] = {}
    for row in reader:
        norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        race_no = _parse_int(norm.get("koşu") or norm.get("kosu") or norm.get("race_no") or "1") or 1
        if race_no not in races_by_no:
            races_by_no[race_no] = {
                "race_no": race_no,
                "time": norm.get("saat") or norm.get("time") or "",
                "distance": _parse_int(norm.get("mesafe") or norm.get("distance") or "1400") or 1400,
                "surface": norm.get("pist") or norm.get("surface") or "Kum",
                "best_track_time": norm.get("eid") or norm.get("e.i.d.") or "",
                "summary": norm.get("koşu adı") or norm.get("summary") or f"{race_no}. Koşu",
                "horses": [],
            }

        name = norm.get("at ismi") or norm.get("at") or norm.get("name") or ""
        if not name:
            continue

        agf_parsed = _parse_agf(norm.get("agf") or "")
        best_raw = norm.get("en iyi d.") or norm.get("en iyi derece") or norm.get("best_time") or ""
        races_by_no[race_no]["horses"].append({
            "no": _parse_int(norm.get("n") or norm.get("no") or norm.get("at no") or "") or (len(races_by_no[race_no]["horses"]) + 1),
            "name": name,
            "age": norm.get("yaş") or norm.get("yas") or norm.get("age") or "",
            "origin": norm.get("orijin") or norm.get("origin") or "",
            "weight": _parse_float_tr(norm.get("sıklet") or norm.get("kilo") or norm.get("weight") or "55") or 55.0,
            "jockey": norm.get("jokey") or norm.get("jockey") or "",
            "is_apprentice": "ap" in (norm.get("jokey") or "").lower(),
            "owner": norm.get("sahip") or norm.get("owner") or "",
            "trainer": norm.get("antrenör") or norm.get("trainer") or "",
            "gate": _parse_int(norm.get("st") or norm.get("start") or norm.get("gate") or "0") or 0,
            "hp": _parse_int(norm.get("hp") or "0") or 0,
            "last_6": norm.get("son 6 y.") or norm.get("son 6") or norm.get("last_6") or "",
            "kgs": _parse_int(norm.get("kgs") or ""),
            "s20": _parse_int(norm.get("s20") or "0") or 0,
            "best_time": best_raw or "-",
            "best_time_sec": _parse_best_time_seconds(best_raw),
            "ganyan": _parse_float_tr(norm.get("gny") or norm.get("ganyan") or ""),
            "agf_pct": agf_parsed["agf_pct"],
            "agf_rank": agf_parsed["agf_rank"],
            "agf_raw": agf_parsed["agf_raw"],
            "scratched": False,
        })

    races = [races_by_no[k] for k in sorted(races_by_no.keys())]
    return {
        "source": "CSV İçe Aktarım",
        "city": city_name,
        "sehir_id": "custom",
        "date": normalize_date_str(),
        "weather": "Kullanıcı tarafından yüklendi",
        "races": races,
    }


_HORSE_HISTORY_CACHE: Dict[str, List[Dict[str, Any]]] = {}


def fetch_horse_history(at_id: str, timeout: int = 12) -> List[Dict[str, Any]]:
    """Fetches past races (including video & photo-finish URLs) for a horse by TJK AtId."""
    if not at_id:
        return []
    if at_id in _HORSE_HISTORY_CACHE:
        return _HORSE_HISTORY_CACHE[at_id]

    url = f"{TJK_BASE}/TR/YarisSever/Query/ConnectedPage/AtKosuBilgileri?1=1&QueryParameter_AtId={at_id}&Era=today"
    try:
        page_html = _fetch_url(url, timeout=timeout)
    except Exception:
        return []

    page_clean = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page_html, flags=re.S | re.I)
    tables = re.findall(r"<table[^>]*>(.*?)</table>", page_clean, re.S)
    past_races: List[Dict[str, Any]] = []

    for tbl in tables:
        ths = [_norm_tr(_clean_text(th)) for th in re.findall(r"<th[^>]*>(.*?)</th>", tbl, re.S)]
        if not any("tarih" in h for h in ths) or not any("jokey" in h for h in ths):
            continue

        col_idx: Dict[str, int] = {}
        for i, h in enumerate(ths):
            if "tarih" in h:
                col_idx["date"] = i
            elif "şehir" in h or "sehir" in h:
                col_idx["city"] = i
            elif "mesafe" in h or "msf" in h:
                col_idx["distance"] = i
            elif "pist" in h:
                col_idx["surface"] = i
            elif "sıklet" in h or "kilo" in h:
                col_idx["weight"] = i
            elif "jokey" in h:
                col_idx["jockey"] = i
            elif "derece" in h:
                col_idx["time"] = i
            elif "sonuç" in h or "sonuc" in h or h == "s":
                col_idx["pos"] = i

        tbody_m = re.search(r"<tbody[^>]*>(.*?)</tbody>", tbl, re.S)
        rows_html = tbody_m.group(1) if tbody_m else tbl
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", rows_html, re.S):
            tds = [_clean_text(td) for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            if len(tds) < 6:
                continue

            def gc(k: str) -> str:
                ci = col_idx.get(k)
                return tds[ci] if ci is not None and ci < len(tds) else ""

            date_val = gc("date")
            if not re.match(r"^\d{2}\.\d{2}\.\d{4}$", date_val):
                continue

            pos_val = _parse_int(gc("pos"))
            dist_val = _parse_int(gc("distance")) or 0
            surf_raw = gc("surface")
            if surf_raw.startswith("K:") or surf_raw == "K":
                surf_disp = f"Kum ({surf_raw[2:]})" if len(surf_raw) > 2 else "Kum"
            elif surf_raw.startswith("Ç:") or surf_raw == "Ç":
                surf_disp = f"Çim ({surf_raw[2:]})" if len(surf_raw) > 2 else "Çim"
            elif surf_raw.startswith("S:") or surf_raw == "S":
                surf_disp = f"Sentetik ({surf_raw[2:]})" if len(surf_raw) > 2 else "Sentetik"
            else:
                surf_disp = surf_raw

            jock_raw = re.sub(r"\b(AP|Apranti)\b", "", gc("jockey"), flags=re.I).strip()

            vid_m = re.search(r'href=["\']([^"\']*YarisVideoAt[^"\']+)["\']', tr)
            video_url = ""
            if vid_m:
                v_href = html_lib.unescape(vid_m.group(1))
                video_url = v_href if v_href.startswith("http") else f"{TJK_BASE}{v_href}"

            foto_m = re.search(r'href=["\']([^"\']*fotoftp[^"\']+)["\']', tr)
            photo_url = html_lib.unescape(foto_m.group(1)) if foto_m else ""

            res_m = re.search(r'href=["\']([^"\']*GunlukYarisSonuclari[^"\']+)["\']', tr)
            result_url = ""
            if res_m:
                r_href = html_lib.unescape(res_m.group(1))
                result_url = r_href if r_href.startswith("http") else f"{TJK_BASE}{r_href}"

            past_races.append({
                "date": date_val,
                "city": gc("city"),
                "distance": dist_val,
                "surface": surf_disp,
                "jockey": jock_raw,
                "pos": pos_val,
                "time": gc("time"),
                "video_url": video_url,
                "photo_url": photo_url,
                "result_url": result_url,
            })
        if past_races:
            break

    _HORSE_HISTORY_CACHE[at_id] = past_races[:25]
    return _HORSE_HISTORY_CACHE[at_id]


def enrich_race_history(race: Dict[str, Any]) -> Dict[str, Any]:
    """Fetches past race summaries in parallel for all active horses in a race."""
    from concurrent.futures import ThreadPoolExecutor

    horses = race.get("horses", [])
    targets = [h for h in horses if not h.get("scratched") and h.get("at_id") and "history_stats" not in h]
    if not targets:
        return race

    race_surf = _norm_tr(race.get("surface") or "")
    race_dist = race.get("distance") or 0

    def _fetch_one(h: Dict[str, Any]) -> None:
        hist = fetch_horse_history(str(h["at_id"]))
        if not hist:
            return
        cur_jock = _norm_tr(h.get("jockey") or "")
        j_runs, j_wins, j_places = 0, 0, 0
        s_runs, s_wins, s_places = 0, 0, 0
        d_runs, d_wins, d_places = 0, 0, 0

        for pr in hist:
            pos = pr.get("pos")
            pj = _norm_tr(pr.get("jockey") or "")
            ps = _norm_tr(pr.get("surface") or "")
            pd = pr.get("distance") or 0

            # Same jockey synergy
            if cur_jock and pj and (cur_jock in pj or pj in cur_jock):
                j_runs += 1
                if pos == 1:
                    j_wins += 1
                if pos and 1 <= pos <= 3:
                    j_places += 1

            # Same surface experience
            if race_surf and ps and (race_surf in ps or ps in race_surf):
                s_runs += 1
                if pos == 1:
                    s_wins += 1
                if pos and 1 <= pos <= 3:
                    s_places += 1

            # Similar distance experience (+-200m)
            if race_dist and pd and abs(race_dist - pd) <= 200:
                d_runs += 1
                if pos == 1:
                    d_wins += 1
                if pos and 1 <= pos <= 3:
                    d_places += 1

        h["past_races"] = hist[:10]
        h["history_stats"] = {
            "total_races": len(hist),
            "jockey_runs": j_runs,
            "jockey_wins": j_wins,
            "jockey_places": j_places,
            "surface_runs": s_runs,
            "surface_wins": s_wins,
            "surface_places": s_places,
            "distance_runs": d_runs,
            "distance_wins": d_wins,
            "distance_places": d_places,
        }

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(_fetch_one, targets))

    return race
