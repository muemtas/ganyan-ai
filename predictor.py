import math
import re
from typing import Any, Dict, List, Optional

DEFAULT_WEIGHTS: Dict[str, float] = {
    "form": 25.0,
    "jockey": 17.0,
    "best_time": 17.0,
    "fitness": 14.0,
    "hp": 12.0,
    "weight": 10.0,
    "market": 5.0,
}

# Prominent Turkish jockeys tier rating (0-100 scale)
JOCKEY_RATINGS: Dict[str, float] = {
    "H.KARATAŞ": 96,
    "HALİS KARATAŞ": 96,
    "G.KOCAKAYA": 94,
    "GÖKHAN KOCAKAYA": 94,
    "A.ÇELİK": 93,
    "AHMET ÇELİK": 93,
    "V.ABİŞ": 92,
    "VEDAT ABİŞ": 92,
    "A.KURŞUN": 91,
    "AYHAN KURŞUN": 91,
    "Ö.YILDIRIM": 90,
    "ÖZCAN YILDIRIM": 90,
    "M.KAYA": 89,
    "MEHMET KAYA": 89,
    "M.ÇELİK": 88,
    "MÜSLÜM ÇELİK": 88,
    "A.SÖZEN": 87,
    "AKIN SÖZEN": 87,
    "G.ÖZÇELİK": 86,
    "GÖRKEM ÖZÇELİK": 86,
    "N.AVCİ": 85,
    "NEVZAT AVCİ": 85,
    "S.BOYRAZ": 85,
    "SADETTİN BOYRAZ": 85,
    "T.YILDIZ": 84,
    "TOLGA YILDIZ": 84,
    "M.M.BİLGİN": 83,
    "F.YÜKSEL": 83,
    "K.TOKAÇOĞLU": 84,
    "M.AKYAVUZ": 82,
    "E.AKTUĞ": 81,
    "İ.SOYAD": 80,
    "B.M.MIRIK": 80,
    "C.PASO": 80,
}

# TJK Altılı Ganyan birim fiyat (TL) - informational estimate
DEFAULT_UNIT_PRICE_TL = 1.0


def _score_last_6(last_6_str: str) -> Dict[str, Any]:
    """Scores last 6 races with recency weighting (most recent race = rightmost digit)."""
    if not last_6_str:
        return {"score": 35.0, "summary": "Son koşu verisi yok"}

    tokens = re.findall(r"\d+", last_6_str)
    if not tokens:
        return {"score": 35.0, "summary": "İlk kez / veri yok"}

    # TJK lists oldest -> newest (left to right)
    # e.g. "9 4 4 4 3 3" -> most recent is last token
    recency_weights = [1.0, 1.2, 1.45, 1.75, 2.1, 2.5]
    pos_points = {1: 100.0, 2: 78.0, 3: 62.0, 4: 45.0, 5: 30.0, 6: 18.0, 7: 12.0, 8: 8.0, 9: 5.0, 0: 4.0}

    used = tokens[-6:]
    w_slice = recency_weights[-len(used):]
    total_w = sum(w_slice)
    weighted_sum = 0.0
    wins = 0
    places = 0

    for tok, w in zip(used, w_slice):
        pos = int(tok)
        if pos == 1:
            wins += 1
        if 1 <= pos <= 4:
            places += 1
        pts = pos_points.get(pos, 4.0)
        weighted_sum += pts * w

    score = weighted_sum / total_w if total_w > 0 else 35.0

    # Consistency bonus
    if len(used) >= 3 and all(1 <= int(x) <= 4 for x in used[-3:]):
        score = min(100.0, score + 8.0)

    recent_disp = "-".join(used[-3:])
    if wins >= 2:
        summary = f"Son {len(used)} koşuda {wins} birincilik (son: {recent_disp})"
    elif places >= 3:
        summary = f"İstikrarlı tabela formu (son 3: {recent_disp})"
    elif used[-1] in ("1", "2"):
        summary = f"Son koşusunda {used[-1]}. oldu, formda"
    else:
        summary = f"Son koşular: {' '.join(used)}"

    return {"score": round(score, 2), "summary": summary}


def _score_jockey(jockey_name: str, is_apprentice: bool) -> Dict[str, Any]:
    j_up = jockey_name.strip().upper()
    base = 64.0
    matched = False
    for key, val in JOCKEY_RATINGS.items():
        if key in j_up or j_up in key:
            base = val
            matched = True
            break

    if is_apprentice:
        base = max(45.0, base - 7.0)
        note = f"Apranti ({jockey_name}) — kilo indirimi avantajı"
    elif matched:
        note = f"Formda/üst düzey jokey ({jockey_name})"
    else:
        note = f"Jokey: {jockey_name or 'Bilinmiyor'}"

    return {"score": base, "note": note, "is_top": matched and not is_apprentice}


def _score_fitness(kgs: Optional[int], s20: int) -> Dict[str, Any]:
    """Evaluates rest days (KGS) and recent 20-day activity (s20)."""
    if kgs is None:
        kgs_score = 60.0
        note = "KGS verisi yok"
    elif 10 <= kgs <= 28:
        kgs_score = 92.0
        note = f"İdeal dinlenme süresi (KGS {kgs} gün)"
    elif 6 <= kgs < 10:
        kgs_score = 78.0
        note = f"Kısa ara sonrası koşu (KGS {kgs} gün)"
    elif 29 <= kgs <= 45:
        kgs_score = 75.0
        note = f"Normal ara (KGS {kgs} gün)"
    elif kgs < 6:
        kgs_score = 55.0
        note = f"Çok sık koşuyor (KGS {kgs} gün — yorgunluk riski)"
    elif 46 <= kgs <= 90:
        kgs_score = 52.0
        note = f"Uzun ara sonrası (KGS {kgs} gün)"
    else:
        kgs_score = 35.0
        note = f"Çok uzun ara (KGS {kgs} gün)"

    # s20 bonus (active training/racing)
    s20_bonus = min(10.0, (s20 or 0) * 0.4)
    final = min(100.0, kgs_score * 0.9 + s20_bonus)
    return {"score": round(final, 2), "note": note}


def predict_race(race: Dict[str, Any], weights: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    w_sum = sum(max(0.0, v) for v in w.values()) or 1.0
    norm_w = {k: max(0.0, v) / w_sum for k, v in w.items()}

    horses = race.get("horses", [])
    active = [h for h in horses if not h.get("scratched")]

    if not active:
        return {**race, "predictions": [], "confidence": 0, "race_type": "Veri Yok"}

    # Field statistics for relative normalization
    hps = [h.get("hp") or 0 for h in active]
    min_hp, max_hp = min(hps), max(hps)
    hp_span = max(1, max_hp - min_hp)

    weights_kg = [h.get("weight") or 55.0 for h in active]
    avg_kg = sum(weights_kg) / len(weights_kg)

    times = [h["best_time_sec"] for h in active if h.get("best_time_sec")]
    best_field_time = min(times) if times else None
    worst_field_time = max(times) if times else None

    scored_horses: List[Dict[str, Any]] = []

    for h in horses:
        if h.get("scratched"):
            scored_horses.append({
                **h,
                "total_score": 0.0,
                "win_prob": 0.0,
                "category_scores": {},
                "reasons": ["Koşmaz (yarıştan çıkarıldı)"],
                "tag": "KOŞMAZ",
            })
            continue

        reasons: List[str] = []

        # 1. Form
        form_res = _score_last_6(h.get("last_6", ""))
        s_form = form_res["score"]
        if s_form >= 68:
            reasons.append(form_res["summary"])

        # 2. Handicap (HP)
        hp_val = h.get("hp") or 0
        if max_hp > 0:
            s_hp = 40.0 + ((hp_val - min_hp) / hp_span) * 60.0 if hp_span > 0 else 70.0
            if hp_val == max_hp and max_hp > 0:
                reasons.append(f"Grubun en yüksek Handikap Puanı ({hp_val} HP)")
        else:
            s_hp = 55.0

        hist = h.get("history_stats") or {}

        # 3. Jockey + Jockey-Horse Synergy
        j_res = _score_jockey(h.get("jockey", ""), bool(h.get("is_apprentice")))
        s_jockey = j_res["score"]
        j_runs = hist.get("jockey_runs")
        if j_runs is not None:
            j_wins = hist.get("jockey_wins", 0)
            j_places = hist.get("jockey_places", 0)
            if j_runs > 0:
                synergy_boost = min(14.0, j_wins * 5.5 + j_places * 2.5)
                s_jockey = min(100.0, s_jockey * 0.75 + 20.0 + synergy_boost)
                reasons.append(f"Bu jokeyle {j_runs} koşuda {j_wins} birincilik, {j_places} tabela")
            else:
                s_jockey = max(35.0, s_jockey - 6.0)
                reasons.append(f"Bu jokeyle ({h.get('jockey', '-')}) ilk kez koşuyor")
        elif j_res["is_top"]:
            reasons.append(j_res["note"])

        # 4. Best Time + Surface & Distance Experience
        t_sec = h.get("best_time_sec")
        if t_sec and best_field_time and worst_field_time:
            if worst_field_time > best_field_time:
                s_time = 40.0 + ((worst_field_time - t_sec) / (worst_field_time - best_field_time)) * 60.0
            else:
                s_time = 80.0
            if t_sec == best_field_time:
                hippo_str = f" ({h['best_time_hippodrome']})" if h.get("best_time_hippodrome") else ""
                reasons.append(f"Alanda en iyi derece ({h.get('best_time')}{hippo_str})")
        else:
            s_time = 42.0
            if not h.get("best_time_sec"):
                reasons.append("Bu mesafe/pistte kayıtlı derecesi yok")

        s_runs = hist.get("surface_runs")
        if s_runs is not None:
            s_wins = hist.get("surface_wins", 0)
            s_places = hist.get("surface_places", 0)
            d_runs = hist.get("distance_runs", 0)
            if s_runs > 0:
                surf_rate = (s_wins * 2.0 + s_places) / (s_runs * 2.0)
                s_time = min(100.0, s_time * 0.65 + (45.0 + surf_rate * 55.0) * 0.35)
                reasons.append(f"{race.get('surface', 'Pist')} pistte {s_runs} koşu ({s_wins}G / {s_places}T)")
            else:
                s_time = max(25.0, s_time - 12.0)
                reasons.append(f"{race.get('surface', 'Bu')} pistte ilk kez koşacak")
            if d_runs == 0 and hist.get("total_races", 0) > 0:
                s_time = max(25.0, s_time - 5.0)

        # 5. Weight advantage
        kg = h.get("weight") or 55.0
        kg_diff = avg_kg - kg  # positive = lighter than field average
        s_weight = max(20.0, min(100.0, 65.0 + kg_diff * 5.5))
        if kg_diff >= 2.5:
            reasons.append(f"Kilo avantajı ({kg:g} kg — ortalamanın {kg_diff:.1f} kg altında)")

        # 6. Fitness (KGS rest days & s20)
        fit_res = _score_fitness(h.get("kgs"), h.get("s20") or 0)
        s_fitness = fit_res["score"]
        if h.get("kgs") is not None:
            reasons.append(fit_res["note"])

        # 7. Market (AGF & Ganyan)
        agf = h.get("agf_pct") or 0.0
        gny = h.get("ganyan")
        if agf > 0:
            s_market = min(100.0, 30.0 + agf * 2.2)
            if agf >= 20:
                reasons.append(f"Yüksek AGF desteği (%{agf:g})")
        elif gny and gny > 0:
            s_market = max(20.0, min(100.0, 105.0 - gny * 4.5))
        else:
            s_market = 50.0

        total = (
            s_form * norm_w["form"]
            + s_hp * norm_w["hp"]
            + s_jockey * norm_w["jockey"]
            + s_time * norm_w["best_time"]
            + s_weight * norm_w["weight"]
            + s_fitness * norm_w["fitness"]
            + s_market * norm_w["market"]
        )

        if not reasons:
            reasons.append(form_res["summary"])

        scored_horses.append({
            **h,
            "total_score": round(total, 1),
            "category_scores": {
                "form": round(s_form, 1),
                "hp": round(s_hp, 1),
                "jockey": round(s_jockey, 1),
                "best_time": round(s_time, 1),
                "weight": round(s_weight, 1),
                "fitness": round(s_fitness, 1),
                "market": round(s_market, 1),
            },
            "reasons": reasons[:4],
        })

    # Compute softmax win probabilities for active horses
    active_scored = [h for h in scored_horses if not h.get("scratched")]
    active_scored.sort(key=lambda x: x["total_score"], reverse=True)

    temp = 7.5
    max_s = active_scored[0]["total_score"] if active_scored else 0.0
    exp_vals = [math.exp((h["total_score"] - max_s) / temp) for h in active_scored]
    sum_exp = sum(exp_vals) or 1.0

    for idx, h in enumerate(active_scored):
        prob = (exp_vals[idx] / sum_exp) * 100.0
        h["win_prob"] = round(prob, 1)
        h["rank"] = idx + 1

    # Assign tags (BANKO / FAVORİ / PLASE / SÜRPRİZ)
    if len(active_scored) >= 2:
        gap = active_scored[0]["total_score"] - active_scored[1]["total_score"]
    else:
        gap = 10.0

    for idx, h in enumerate(active_scored):
        if idx == 0:
            h["tag"] = "BANKO ADAYI" if gap >= 5.5 else "FAVORİ"
        elif idx == 1:
            h["tag"] = "PLASE"
        elif idx == 2:
            h["tag"] = "SÜRPRİZ"
        elif idx <= 4:
            h["tag"] = "BOMBA" if (h.get("agf_pct") or 0) < 8 else "TAKİP"
        else:
            h["tag"] = "-"

    # Re-sort combined list: active by rank, scratched at bottom
    scratched_list = [h for h in scored_horses if h.get("scratched")]
    for h in scratched_list:
        h["rank"] = 999

    confidence = min(95, max(35, int(50 + gap * 4.5)))

    return {
        **race,
        "horses": active_scored + scratched_list,
        "top_picks": active_scored[:4],
        "confidence": confidence,
        "gap": round(gap, 1),
    }


def build_altili_coupon(
    races: List[Dict[str, Any]],
    risk_profile: str = "dengeli",
    title: str = "Altılı Ganyan",
) -> Dict[str, Any]:
    """Builds a single Altılı Ganyan coupon from the provided races slice (up to 6 legs)."""
    if not races:
        return {"title": title, "legs": [], "combinations": 0, "estimated_cost_tl": 0.0, "risk_profile": risk_profile}

    target_races = races[:6]

    # Decide target counts per leg based on confidence gap and risk_profile
    # risk_profile: 'ekonomik' (max ~36 comb), 'dengeli' (max ~120 comb), 'genis' (max ~360 comb)
    if risk_profile == "ekonomik":
        banko_threshold = 4.5
        default_multi = 2
        max_multi = 3
    elif risk_profile == "genis":
        banko_threshold = 7.5
        default_multi = 3
        max_multi = 5
    else:  # dengeli
        banko_threshold = 5.5
        default_multi = 3
        max_multi = 4

    # Sort legs by gap descending so the clearest race is guaranteed as at least 1 Banko in ekonomik/dengeli
    gaps = [(i, r.get("gap", 0.0)) for i, r in enumerate(target_races)]
    best_leg_idx = max(gaps, key=lambda x: x[1])[0] if gaps else 0

    legs: List[Dict[str, Any]] = []
    combinations = 1

    for i, r in enumerate(target_races):
        active = [h for h in r.get("horses", []) if not h.get("scratched")]
        gap = r.get("gap", 0.0)

        if not active:
            legs.append({
                "leg_no": i + 1,
                "race_no": r.get("race_no"),
                "time": r.get("time"),
                "distance": r.get("distance"),
                "surface": r.get("surface"),
                "selected": [],
                "is_banko": False,
            })
            continue

        if (i == best_leg_idx and risk_profile != "genis") or gap >= banko_threshold:
            pick_count = 1
        elif gap >= 2.5:
            pick_count = min(default_multi, len(active))
        else:
            pick_count = min(max_multi, len(active))

        selected = active[:pick_count]
        combinations *= max(1, len(selected))

        legs.append({
            "leg_no": i + 1,
            "race_no": r.get("race_no"),
            "time": r.get("time"),
            "distance": r.get("distance"),
            "surface": r.get("surface"),
            "selected": [
                {
                    "no": h["no"],
                    "name": h["name"],
                    "tag": h.get("tag", ""),
                    "total_score": h.get("total_score", 0),
                    "win_prob": h.get("win_prob", 0),
                }
                for h in selected
            ],
            "is_banko": len(selected) == 1,
        })

    return {
        "title": title,
        "legs": legs,
        "combinations": combinations,
        "estimated_cost_tl": round(combinations * DEFAULT_UNIT_PRICE_TL, 2),
        "unit_price_tl": DEFAULT_UNIT_PRICE_TL,
        "risk_profile": risk_profile,
    }


def build_all_altili_coupons(races: List[Dict[str, Any]], risk_profile: str = "dengeli") -> List[Dict[str, Any]]:
    """Detects 1. Altılı and 2. Altılı Ganyan from TJK markers (or race count >= 8) and builds coupons."""
    if not races:
        return []

    idx_1 = next((i for i, r in enumerate(races) if r.get("starts_altili_1")), None)
    idx_2 = next((i for i, r in enumerate(races) if r.get("starts_altili_2")), None)

    coupons: List[Dict[str, Any]] = []
    if idx_1 is not None and idx_2 is not None and idx_1 != idx_2:
        coupons.append(build_altili_coupon(races[idx_1:idx_1 + 6], risk_profile=risk_profile, title="1. Altılı Ganyan"))
        coupons.append(build_altili_coupon(races[idx_2:idx_2 + 6], risk_profile=risk_profile, title="2. Altılı Ganyan"))
    elif idx_1 is not None:
        coupons.append(build_altili_coupon(races[idx_1:idx_1 + 6], risk_profile=risk_profile, title="Altılı Ganyan"))
    elif idx_2 is not None:
        coupons.append(build_altili_coupon(races[idx_2:idx_2 + 6], risk_profile=risk_profile, title="2. Altılı Ganyan"))
    elif len(races) >= 8:
        coupons.append(build_altili_coupon(races[0:6], risk_profile=risk_profile, title="1. Altılı Ganyan"))
        coupons.append(build_altili_coupon(races[-6:], risk_profile=risk_profile, title="2. Altılı Ganyan"))
    else:
        coupons.append(build_altili_coupon(races[-6:], risk_profile=risk_profile, title="Altılı Ganyan"))

    return coupons


def predict_program(
    program: Dict[str, Any],
    weights: Optional[Dict[str, float]] = None,
    risk_profile: str = "dengeli",
) -> Dict[str, Any]:
    predicted_races = [predict_race(r, weights=weights) for r in program.get("races", [])]
    coupons = build_all_altili_coupons(predicted_races, risk_profile=risk_profile)
    return {
        **program,
        "races": predicted_races,
        "coupons": coupons,
        "coupon": coupons[0] if coupons else None,
        "weights": {**DEFAULT_WEIGHTS, **(weights or {})},
    }
