const DEFAULT_WEIGHTS = {
  form: 25,
  jockey: 17,
  best_time: 17,
  fitness: 14,
  hp: 12,
  weight: 10,
  market: 5,
};

const WEIGHT_LABELS = {
  form: "Son 6 Yarış Formu",
  jockey: "Jokey & At Uyumu",
  best_time: "Derece & Pist Deneyimi",
  fitness: "Dinlenme (KGS/s20)",
  hp: "Handikap Puanı (HP)",
  weight: "Sıklet (Kilo)",
  market: "AGF / Piyasa",
};

const TOKEN_KEY = "ganyan_auth_token";

const state = {
  token: localStorage.getItem(TOKEN_KEY) || "",
  user: null,
  savedCoupons: [],
  favorites: [],
  program: null,
  selectedRaceIdx: 0,
  selectedCouponIdx: 0,
  currentDetailHorse: null,
  pendingFavHorse: null,
  risk: "dengeli",
  weights: { ...DEFAULT_WEIGHTS },
  recalcTimer: null,
};

const $ = (id) => document.getElementById(id);

function normalizeHorseKey(name) {
  return (name || "")
    .replace(/\(\d+\)/g, "")
    .trim()
    .toUpperCase();
}

function getFavoriteForHorse(name) {
  const key = normalizeHorseKey(name);
  return state.favorites.find((f) => normalizeHorseKey(f.horse_name) === key) || null;
}

const IS_CAPACITOR_NATIVE =
  window.location.protocol === "capacitor:" ||
  Boolean(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform());

const API_BASE = IS_CAPACITOR_NATIVE ? "https://ganyan-ai.onrender.com" : "";

async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  const fullUrl = url.startsWith("http") ? url : `${API_BASE}${url}`;
  const res = await fetch(fullUrl, { ...options, headers });
  const data = await res.json();
  if (res.status === 401 || data.auth_required) {
    showAuthGate();
    throw new Error(data.error || "Oturum süresi doldu, lütfen giriş yapın.");
  }
  return data;
}

function showStatus(msg, isError = false) {
  const el = $("statusBanner");
  el.textContent = msg;
  el.classList.toggle("error", isError);
  el.classList.remove("hidden");
  if (!isError) {
    setTimeout(() => el.classList.add("hidden"), 4500);
  }
}

function showAuthError(msg) {
  const box = $("authErrorBox");
  const okBox = $("authSuccessBox");
  if (okBox && msg) okBox.classList.add("hidden");
  if (!msg) {
    box.classList.add("hidden");
    box.textContent = "";
    return;
  }
  box.textContent = msg;
  box.classList.remove("hidden");
}

function showAuthSuccess(msg) {
  const box = $("authSuccessBox");
  const errBox = $("authErrorBox");
  if (errBox && msg) errBox.classList.add("hidden");
  if (!msg) {
    box.classList.add("hidden");
    box.textContent = "";
    return;
  }
  box.textContent = msg;
  box.classList.remove("hidden");
}

function showAuthGate() {
  state.user = null;
  $("authGate").classList.remove("hidden");
  $("appContainer").classList.add("hidden");
}

function enterAuthenticatedApp(payload) {
  if (payload.token) {
    state.token = payload.token;
    localStorage.setItem(TOKEN_KEY, payload.token);
  }
  state.user = payload.user;
  state.savedCoupons = payload.coupons || [];
  state.favorites = payload.favorites || [];

  if (state.user && state.user.weights) {
    state.weights = { ...DEFAULT_WEIGHTS, ...state.user.weights };
  }
  if (state.user && state.user.risk_pref) {
    state.risk = state.user.risk_pref;
    document.querySelectorAll(".risk-pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.risk === state.risk);
    });
  }

  $("authGate").classList.add("hidden");
  $("appContainer").classList.remove("hidden");
  updateUserNavUI();
  renderWeightSliders();
  loadCities();
}

function updateUserNavUI() {
  if (!state.user) return;
  $("navUserName").textContent = state.user.display_name || state.user.username;
  const totalSaved = (state.savedCoupons.length || 0) + (state.favorites.length || 0);
  $("navBadgeCount").textContent = String(totalSaved);
  $("ptabCouponsCount").textContent = String(state.savedCoupons.length || 0);
  $("ptabFavsCount").textContent = String(state.favorites.length || 0);
  $("profileHeaderTitle").textContent = `👤 ${state.user.display_name || state.user.username}`;
  $("profileHeaderSub").textContent = `@${state.user.username} · ${state.user.email}`;
  $("profDisplayName").value = state.user.display_name || "";
  $("profRiskPref").value = state.user.risk_pref || "dengeli";
  $("profBio").value = state.user.bio || "";
}

function initDate() {
  const now = new Date();
  const yyyy = now.getFullYear();
  const mm = String(now.getMonth() + 1).padStart(2, "0");
  const dd = String(now.getDate()).padStart(2, "0");
  $("dateInput").value = `${yyyy}-${mm}-${dd}`;
}

async function checkSessionOnBoot() {
  if (!state.token) {
    showAuthGate();
    return;
  }
  try {
    const data = await apiFetch("/api/auth/me");
    if (data.ok && data.user) {
      enterAuthenticatedApp(data);
    } else {
      showAuthGate();
    }
  } catch (err) {
    showAuthGate();
  }
}

async function loadCities() {
  if (!state.user) return;
  const dateVal = $("dateInput").value;
  const select = $("citySelect");
  select.innerHTML = `<option value="">Yükleniyor...</option>`;
  try {
    const data = await apiFetch(`/api/cities?date=${encodeURIComponent(dateVal)}`);
    if (!data.ok || !data.cities.length) {
      select.innerHTML = `<option value="">Şehir bulunamadı (Örnek Veri kullanın)</option>`;
      return;
    }
    select.innerHTML = "";
    data.cities.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.sehir_id;
      opt.textContent = c.is_turkey ? `🇹🇷 ${c.sehir_adi}` : `🌍 ${c.sehir_adi}`;
      opt.dataset.name = c.sehir_adi;
      select.appendChild(opt);
    });
  } catch (err) {
    select.innerHTML = `<option value="">Bağlantı hatası</option>`;
  }
}

async function fetchLiveProgram() {
  const select = $("citySelect");
  const sehirId = select.value;
  if (!sehirId) {
    showStatus("Lütfen geçerli bir hipodrom seçin veya Örnek Veri yükleyin.", true);
    return;
  }
  const sehirAdi =
    select.options[select.selectedIndex].dataset.name || select.options[select.selectedIndex].textContent;
  const dateVal = $("dateInput").value;
  showStatus(`${sehirAdi} günlük yarış programı TJK'dan çekiliyor...`);

  try {
    const url = `/api/program?sehir_id=${encodeURIComponent(sehirId)}&sehir_adi=${encodeURIComponent(sehirAdi)}&date=${encodeURIComponent(dateVal)}&risk=${state.risk}`;
    const data = await apiFetch(url);
    if (!data.ok) {
      showStatus(data.error || "Program çekilemedi.", true);
      return;
    }
    state.program = data.program;
    state.selectedRaceIdx = 0;
    await recalculateWithCurrentWeights();
    showStatus(`${sehirAdi} (${data.program.races.length} koşu) başarıyla analiz edildi.`);
  } catch (err) {
    showStatus(`TJK bağlantı hatası: ${err.message}`, true);
  }
}

async function loadSampleProgram() {
  showStatus("Örnek yarış programı yükleniyor...");
  try {
    const data = await apiFetch(`/api/sample?risk=${state.risk}`);
    if (data.ok) {
      state.program = data.program;
      state.selectedRaceIdx = 0;
      await recalculateWithCurrentWeights();
      showStatus("Örnek program yüklendi ve analiz edildi.");
    }
  } catch (err) {
    showStatus("Örnek veri yüklenemedi.", true);
  }
}

async function recalculateWithCurrentWeights() {
  if (!state.program) return;
  try {
    const data = await apiFetch("/api/predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        program: state.program,
        weights: state.weights,
        risk: state.risk,
      }),
    });
    if (data.ok) {
      state.program = data.program;
      renderAll();
    }
  } catch (err) {
    showStatus("Yeniden hesaplama hatası.", true);
  }
}

function renderAll() {
  const prog = state.program;
  if (!prog || !prog.races || !prog.races.length) {
    $("emptyState").classList.remove("hidden");
    $("raceContent").classList.add("hidden");
    $("programMeta").classList.add("hidden");
    return;
  }

  $("emptyState").classList.add("hidden");
  $("raceContent").classList.remove("hidden");
  $("programMeta").classList.remove("hidden");

  $("metaSource").textContent = prog.source || "Program";
  $("metaCity").textContent = prog.city || "-";
  $("metaDate").textContent = prog.date || "-";
  $("metaWeather").textContent = prog.weather || "Pist bilgisi yok";

  renderRaceTabs();
  renderCurrentRace();
  renderCoupon();
}

function renderRaceTabs() {
  const container = $("raceTabs");
  container.innerHTML = "";
  state.program.races.forEach((r, idx) => {
    const btn = document.createElement("button");
    btn.className = `race-tab ${idx === state.selectedRaceIdx ? "active" : ""}`;
    const top1 = r.top_picks && r.top_picks[0] ? `#${r.top_picks[0].no} ${r.top_picks[0].name.split(" ")[0]}` : "-";
    btn.innerHTML = `
      <div class="race-tab-top">
        <span>${r.race_no}. Koşu</span>
        <span>${r.time || ""}</span>
      </div>
      <div class="race-tab-sub">${r.distance || ""}m ${r.surface || ""} · ${top1}</div>
    `;
    btn.onclick = () => {
      state.selectedRaceIdx = idx;
      $("detailDrawer").classList.add("hidden");
      renderRaceTabs();
      renderCurrentRace();
    };
    container.appendChild(btn);
  });
}

function getTagClass(tag) {
  if (!tag) return "";
  if (tag.includes("BANKO")) return "tag-banko";
  if (tag.includes("FAVORİ")) return "tag-favori";
  if (tag.includes("PLASE")) return "tag-plase";
  if (tag.includes("SÜRPRİZ") || tag.includes("BOMBA")) return "tag-surpriz";
  return "";
}

function getSurfaceClass(surface) {
  const s = (surface || "").toLowerCase();
  if (s.includes("çim") || s.includes("cim")) return "surface-cim";
  if (s.includes("sentetik")) return "surface-sentetik";
  return "surface-kum";
}

function renderCurrentRace() {
  const race = state.program.races[state.selectedRaceIdx];
  if (!race) return;

  $("raceTitle").textContent = `${race.race_no}. Koşu`;
  const surfEl = $("raceSurfaceBadge");
  surfEl.textContent = race.surface || "Kum";
  surfEl.className = `surface-badge ${getSurfaceClass(race.surface)}`;
  $("raceDistanceBadge").textContent = `${race.distance || "-"}m`;
  $("raceTimeBadge").textContent = race.time || "-";
  $("raceSummary").textContent = race.summary || "";
  $("raceConfidence").textContent = `%${race.confidence || 0}`;

  // Top 3 Podium
  const podium = $("podiumGrid");
  podium.innerHTML = "";
  const top3 = (race.top_picks || []).slice(0, 3);
  top3.forEach((h, idx) => {
    const card = document.createElement("div");
    card.className = `podium-card rank-${idx + 1}`;
    const favObj = getFavoriteForHorse(h.name);
    const favBadge = favObj ? `<span class="tag-pill tag-banko" title="${favObj.note || "Takip listenizde"}">⭐ TAKİPTE</span>` : "";
    const reasonsHtml = (h.reasons || []).slice(0, 3).map((r) => `<li>${r}</li>`).join("");
    card.innerHTML = `
      <div class="podium-head">
        <span class="horse-num">${h.no}</span>
        <div class="toolbar-actions">${favBadge}<span class="tag-pill ${getTagClass(h.tag)}">${h.tag || ""}</span></div>
      </div>
      <div class="podium-name">${h.name}</div>
      <div class="podium-jockey">${h.jockey || "-"} · ${h.weight} kg · HP ${h.hp || "-"}</div>
      <div class="podium-metrics">
        <span>Skor: <strong>${h.total_score}</strong></span>
        <span>Olasılık: <strong>%${h.win_prob}</strong></span>
        ${h.ganyan ? `<span>Gny: <strong>${h.ganyan}</strong></span>` : ""}
      </div>
      <ul class="podium-reasons">${reasonsHtml}</ul>
    `;
    podium.appendChild(card);
  });

  // Table
  const tbody = $("horsesBody");
  tbody.innerHTML = "";
  (race.horses || []).forEach((h) => {
    const tr = document.createElement("tr");
    if (h.scratched) tr.classList.add("scratched");

    const agfText = h.agf_raw && h.agf_raw !== "-" ? h.agf_raw : h.agf_pct ? `%${h.agf_pct}` : "-";
    const gnyText = h.ganyan ? `${h.ganyan}` : "-";
    const favObj = getFavoriteForHorse(h.name);

    tr.innerHTML = `
      <td><strong>${h.scratched ? "-" : h.rank}</strong></td>
      <td><span class="horse-num">${h.no}</span></td>
      <td>
        <strong>${h.name}</strong>
        ${favObj ? `<span class="tag-pill tag-banko" title="${favObj.note || ""}">⭐ Takipte</span>` : ""}
        <div class="muted small">${h.age || ""} ${h.origin ? "· " + h.origin : ""}</div>
        ${favObj && favObj.note ? `<div class="small" style="color:var(--gold)">📝 ${favObj.note}</div>` : ""}
      </td>
      <td>${h.jockey || "-"}${h.is_apprentice ? ' <span class="muted small">(AP)</span>' : ""}</td>
      <td>${h.weight}</td>
      <td>${h.hp || "-"}</td>
      <td>${h.last_6 || "-"}</td>
      <td>${h.kgs ?? "-"}</td>
      <td>${h.best_time || "-"}</td>
      <td>${agfText} / ${gnyText}</td>
      <td>
        <div class="score-bar-wrap">
          <div class="score-bar"><div class="score-bar-fill" style="width:${Math.min(100, h.total_score)}%"></div></div>
          <strong>${h.total_score}</strong>
        </div>
      </td>
      <td><strong>%${h.win_prob}</strong></td>
      <td><span class="tag-pill ${getTagClass(h.tag)}">${h.tag}</span></td>
      <td>
        <div class="media-btn-group">
          <button class="btn btn-sm btn-outline btn-open-history">🎬 Video &amp; Foto</button>
          <button class="btn btn-sm btn-outline btn-fav-horse ${favObj ? "fav-pill-active" : ""}">⭐ ${favObj ? "Not" : "Takip"}</button>
        </div>
      </td>
      <td>
        <button class="btn btn-sm btn-outline btn-toggle-scratch">${h.scratched ? "Dahil Et" : "Çıkar"}</button>
      </td>
    `;

    tr.querySelector(".btn-open-history").onclick = (e) => {
      e.stopPropagation();
      showHorseDetail(h, true);
    };

    tr.querySelector(".btn-fav-horse").onclick = (e) => {
      e.stopPropagation();
      openFavNoteModal(h);
    };

    tr.querySelector(".btn-toggle-scratch").onclick = (e) => {
      e.stopPropagation();
      h.scratched = !h.scratched;
      recalculateWithCurrentWeights();
    };

    tr.onclick = () => showHorseDetail(h, false);
    tbody.appendChild(tr);
  });
}

function openFavNoteModal(h) {
  state.pendingFavHorse = h;
  const cleanName = normalizeHorseKey(h.name);
  const existing = getFavoriteForHorse(h.name);
  $("favNoteTitle").textContent = `⭐ ${cleanName} — Takip & Not`;
  $("favNoteHorseInfo").textContent = `Jokey: ${h.jockey || "-"} · HP: ${h.hp || "-"}`;
  $("favNoteTextarea").value = existing ? existing.note || "" : "";
  $("favNoteModal").classList.remove("hidden");
}

function openPhotoModal(url, title) {
  $("photoModalTitle").textContent = title || "📸 TJK Foto Finiş";
  $("photoModalImg").src = url;
  $("photoModalLink").href = url;
  $("photoModal").classList.remove("hidden");
}

function renderHorsePastRaces(h) {
  const container = $("drawerHistory");
  if (!container) return;

  const list = h.past_races;
  if (!list || !list.length) {
    if (!h.at_id) {
      container.innerHTML = `<h4>🎬 Geçmiş Koşular, Video &amp; Foto Finiş</h4><p class="muted small">Bu at için TJK geçmiş koşu kaydı bulunmuyor (örnek/manuel veri).</p>`;
    } else {
      container.innerHTML = `<h4>🎬 Geçmiş Koşular, Video &amp; Foto Finiş</h4><p class="muted small">Kayıtlı geçmiş koşu bulunamadı.</p>`;
    }
    return;
  }

  const rowsHtml = list
    .map((pr) => {
      const vidBtn = pr.video_url
        ? `<a href="${pr.video_url}" target="_blank" rel="noopener" class="btn-media video">🎬 Video</a>`
        : `<span class="muted small">-</span>`;
      const fotoBtn = pr.photo_url
        ? `<button type="button" class="btn-media photo" data-photo="${pr.photo_url}" data-caption="${h.name} · ${pr.date} ${pr.city}">📸 Foto Finiş</button>`
        : `<span class="muted small">-</span>`;
      return `
        <tr>
          <td>${pr.date || "-"}</td>
          <td>${pr.city || "-"}</td>
          <td>${pr.distance ? pr.distance + "m" : "-"} · ${pr.surface || "-"}</td>
          <td>${pr.jockey || "-"}</td>
          <td><strong>${pr.pos ? pr.pos + "." : "-"}</strong></td>
          <td>${pr.time || "-"}</td>
          <td><div class="media-btn-group">${vidBtn}${fotoBtn}</div></td>
        </tr>
      `;
    })
    .join("");

  container.innerHTML = `
    <h4>🎬 Geçmiş Koşular, Video &amp; Foto Finiş (Son ${list.length} Koşu)</h4>
    <div class="history-table-wrap">
      <table class="history-table">
        <thead>
          <tr>
            <th>Tarih</th>
            <th>Şehir</th>
            <th>Mesafe / Pist</th>
            <th>Jokey</th>
            <th>Sıra</th>
            <th>Derece</th>
            <th>Video &amp; Foto Finiş</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </div>
  `;

  container.querySelectorAll(".btn-media.photo").forEach((btn) => {
    btn.onclick = () => openPhotoModal(btn.dataset.photo, `📸 Foto Finiş — ${btn.dataset.caption}`);
  });
}

async function showHorseDetail(h, scrollToDrawer = false) {
  state.currentDetailHorse = h;
  const drawer = $("detailDrawer");
  drawer.classList.remove("hidden");
  $("drawerHorseName").textContent = `#${h.no} ${h.name} — Puan Dağılımı (${h.total_score} / 100)`;

  const bars = $("drawerBars");
  bars.innerHTML = "";
  const cats = h.category_scores || {};
  Object.keys(WEIGHT_LABELS).forEach((k) => {
    const val = cats[k] ?? 0;
    const item = document.createElement("div");
    item.className = "cat-bar-item";
    item.innerHTML = `
      <div class="cat-bar-top">
        <span>${WEIGHT_LABELS[k]}</span>
        <strong>${val}</strong>
      </div>
      <div class="cat-track"><div class="cat-fill" style="width:${val}%"></div></div>
    `;
    bars.appendChild(item);
  });

  const favObj = getFavoriteForHorse(h.name);
  const favNoteHtml =
    favObj && favObj.note
      ? `<div style="margin-bottom:8px;color:var(--gold)"><strong>⭐ Kişisel Notunuz:</strong> ${favObj.note}</div>`
      : "";
  const reasons = (h.reasons || []).map((r) => `• ${r}`).join("<br>");
  $("drawerReasons").innerHTML = `${favNoteHtml}<strong>Değerlendirme Notları:</strong><br>${reasons}`;

  if (scrollToDrawer) {
    drawer.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  if (Array.isArray(h.past_races) && h.past_races.length) {
    renderHorsePastRaces(h);
  } else if (h.at_id) {
    $("drawerHistory").innerHTML = `<h4>🎬 Geçmiş Koşular, Video &amp; Foto Finiş</h4><p class="muted small">⏳ TJK geçmiş koşu video ve foto finiş bağlantıları yükleniyor...</p>`;
    try {
      const data = await apiFetch(`/api/horse/history?at_id=${encodeURIComponent(h.at_id)}`);
      if (data.ok) {
        h.past_races = data.past_races || [];
      }
    } catch (err) {
      // ignore
    }
    renderHorsePastRaces(h);
  } else {
    renderHorsePastRaces(h);
  }
}

function getCouponsList() {
  if (!state.program) return [];
  if (Array.isArray(state.program.coupons) && state.program.coupons.length) {
    return state.program.coupons;
  }
  return state.program.coupon ? [state.program.coupon] : [];
}

function renderCoupon() {
  const coupons = getCouponsList();
  const tabsEl = $("couponTabs");
  if (state.selectedCouponIdx >= coupons.length) {
    state.selectedCouponIdx = 0;
  }

  if (coupons.length > 1) {
    tabsEl.classList.remove("hidden");
    tabsEl.innerHTML = "";
    coupons.forEach((c, idx) => {
      const btn = document.createElement("button");
      btn.className = `coupon-tab ${idx === state.selectedCouponIdx ? "active" : ""}`;
      btn.textContent = c.title || `${idx + 1}. Altılı`;
      btn.onclick = () => {
        state.selectedCouponIdx = idx;
        renderCoupon();
      };
      tabsEl.appendChild(btn);
    });
  } else {
    tabsEl.classList.add("hidden");
    tabsEl.innerHTML = "";
  }

  const coupon = coupons[state.selectedCouponIdx];
  const container = $("couponLegs");
  if (!coupon || !coupon.legs || !coupon.legs.length) {
    $("couponTitle").textContent = "🎫 Altılı Ganyan Kuponu";
    container.innerHTML = `<p class="muted small">Kupon verisi yok.</p>`;
    $("couponComb").textContent = "0";
    $("couponCost").textContent = "0 ₺";
    return;
  }

  $("couponTitle").textContent = `🎫 ${coupon.title || "Altılı Ganyan"}`;
  container.innerHTML = "";
  coupon.legs.forEach((leg) => {
    const div = document.createElement("div");
    div.className = "coupon-leg";
    const chips = leg.selected
      .map(
        (s) =>
          `<span class="coupon-chip ${leg.is_banko ? "banko" : ""}">#${s.no} ${s.name.split(" ")[0]}</span>`
      )
      .join("");
    div.innerHTML = `
      <div class="coupon-leg-head">
        <span>${leg.leg_no}. Ayak (${leg.race_no}. Koşu · ${leg.time || ""})</span>
        <span>${leg.is_banko ? "⭐ BANKO" : `${leg.selected.length} At`}</span>
      </div>
      <div class="coupon-chips">${chips || '<span class="muted small">Seçim yok</span>'}</div>
    `;
    container.appendChild(div);
  });

  $("couponComb").textContent = coupon.combinations;
  $("couponCost").textContent = `${coupon.estimated_cost_tl} ₺`;
}

function renderWeightSliders() {
  const container = $("weightSliders");
  container.innerHTML = "";
  Object.keys(WEIGHT_LABELS).forEach((key) => {
    const row = document.createElement("div");
    row.className = "slider-row";
    row.innerHTML = `
      <label>
        <span>${WEIGHT_LABELS[key]}</span>
        <strong id="wval-${key}">${state.weights[key]}</strong>
      </label>
      <input type="range" min="0" max="50" step="1" value="${state.weights[key]}" data-key="${key}" />
    `;
    const input = row.querySelector("input");
    input.oninput = () => {
      state.weights[key] = Number(input.value);
      $(`wval-${key}`).textContent = input.value;
      clearTimeout(state.recalcTimer);
      state.recalcTimer = setTimeout(recalculateWithCurrentWeights, 180);
    };
    container.appendChild(row);
  });
}

function renderProfileModalContent() {
  updateUserNavUI();

  // 1. Saved Coupons
  const cList = $("savedCouponsList");
  if (!state.savedCoupons.length) {
    cList.innerHTML = `<p class="muted small">Henüz kaydettiğiniz bir kupon yok. Sağ paneldeki kupon kartından "💾 Kaydet" butonuna basarak kuponlarınızı arşivleyebilirsiniz.</p>`;
  } else {
    cList.innerHTML = "";
    state.savedCoupons.forEach((sc) => {
      const card = document.createElement("div");
      card.className = "saved-card";
      const legsHtml = (sc.legs || [])
        .map(
          (l) =>
            `<div class="small"><strong>${l.leg_no}. Ayak (${l.race_no}.K):</strong> ${(l.selected || []).map((s) => `#${s.no} ${s.name.split(" ")[0]}`).join(", ")}</div>`
        )
        .join("");
      card.innerHTML = `
        <div class="saved-card-top">
          <div>
            <strong>${sc.city} — ${sc.title}</strong>
            <div class="saved-card-meta">${sc.race_date} · Strateji: ${sc.risk_profile.toUpperCase()} · ${sc.combinations} Komb. (${sc.estimated_cost_tl} ₺)</div>
          </div>
          <div class="toolbar-actions">
            <button type="button" class="btn btn-sm btn-outline btn-del-coupon" data-id="${sc.id}">Sil</button>
          </div>
        </div>
        ${legsHtml}
      `;
      card.querySelector(".btn-del-coupon").onclick = async () => {
        const res = await apiFetch("/api/profile/coupons/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: sc.id }),
        });
        if (res.ok) {
          state.savedCoupons = res.coupons || [];
          renderProfileModalContent();
        }
      };
      cList.appendChild(card);
    });
  }

  // 2. Favorite Horses
  const fList = $("favoriteHorsesList");
  if (!state.favorites.length) {
    fList.innerHTML = `<p class="muted small">Takip listenizde henüz at bulunmuyor. Yarış tablosundaki "⭐ Takip" butonuna tıklayarak veya yukarıdan manuel ekleyebilirsiniz.</p>`;
  } else {
    fList.innerHTML = "";
    state.favorites.forEach((fh) => {
      const card = document.createElement("div");
      card.className = "saved-card";
      card.innerHTML = `
        <div class="saved-card-top">
          <div>
            <strong>🐎 ${fh.horse_name}</strong>
            ${fh.jockey ? `<span class="muted small"> · Jokey: ${fh.jockey}</span>` : ""}
            <div class="small" style="color:var(--gold);margin-top:4px">${fh.note || "Not eklenmemiş"}</div>
          </div>
          <button type="button" class="btn btn-sm btn-outline btn-del-fav" data-id="${fh.id}">Çıkar</button>
        </div>
      `;
      card.querySelector(".btn-del-fav").onclick = async () => {
        const res = await apiFetch("/api/profile/favorites/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: fh.id }),
        });
        if (res.ok) {
          state.favorites = res.favorites || [];
          renderProfileModalContent();
          if (state.program) renderCurrentRace();
        }
      };
      fList.appendChild(card);
    });
  }
}

function bindEvents() {
  // Auth Tabs & Forgot Password Navigation
  function showAuthView(view) {
    showAuthError("");
    showAuthSuccess("");
    $("loginForm").classList.toggle("hidden", view !== "login");
    $("registerForm").classList.toggle("hidden", view !== "register");
    $("forgotSection").classList.toggle("hidden", view !== "forgot");
    $("tabLoginBtn").classList.toggle("active", view === "login");
    $("tabRegisterBtn").classList.toggle("active", view === "register");
  }

  $("tabLoginBtn").onclick = () => showAuthView("login");
  $("tabRegisterBtn").onclick = () => showAuthView("register");
  $("btnOpenForgot").onclick = () => showAuthView("forgot");
  $("btnBackToLogin").onclick = () => showAuthView("login");

  $("forgotModeRecoveryBtn").onclick = () => {
    $("forgotModeRecoveryBtn").classList.add("active");
    $("forgotModeEmailBtn").classList.remove("active");
    $("forgotRecoveryForm").classList.remove("hidden");
    $("forgotEmailForm").classList.add("hidden");
    showAuthError("");
    showAuthSuccess("");
  };

  $("forgotModeEmailBtn").onclick = () => {
    $("forgotModeEmailBtn").classList.add("active");
    $("forgotModeRecoveryBtn").classList.remove("active");
    $("forgotEmailForm").classList.remove("hidden");
    $("forgotRecoveryForm").classList.add("hidden");
    showAuthError("");
    showAuthSuccess("");
  };

  // Forgot Password: Recovery Keyword Submit
  $("forgotRecoveryForm").onsubmit = async (e) => {
    e.preventDefault();
    showAuthError("");
    showAuthSuccess("");
    const username = $("forgotRecUsername").value.trim();
    const email = $("forgotRecEmail").value.trim();
    const recovery_answer = $("forgotRecAnswer").value.trim();
    const new_password = $("forgotRecNewPass").value;
    try {
      const res = await fetch(`${API_BASE}/api/auth/forgot/recovery`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, email, recovery_answer, new_password }),
      });
      const data = await res.json();
      if (!data.ok) {
        showAuthError(data.error || "Şifre sıfırlanamadı.");
        return;
      }
      $("forgotRecoveryForm").reset();
      showAuthView("login");
      $("loginIdentifier").value = username;
      showAuthSuccess(data.message || "Şifreniz sıfırlandı! Yeni şifrenizle giriş yapabilirsiniz.");
    } catch (err) {
      showAuthError("Sunucu bağlantı hatası.");
    }
  };

  // Forgot Password: Send Email Code
  $("btnSendResetCode").onclick = async () => {
    showAuthError("");
    showAuthSuccess("");
    const identifier = $("forgotEmailIdent").value.trim();
    if (!identifier) {
      showAuthError("Lütfen e-posta adresinizi veya kullanıcı adınızı girin.");
      return;
    }
    try {
      const res = await fetch(`${API_BASE}/api/auth/forgot/email-request`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ identifier }),
      });
      const data = await res.json();
      if (!data.ok) {
        showAuthError(data.error || "Kod gönderilemedi.");
        return;
      }
      showAuthSuccess(data.message || "Doğrulama kodu e-postanıza gönderildi.");
    } catch (err) {
      showAuthError("Sunucu bağlantı hatası.");
    }
  };

  // Forgot Password: Confirm Email Code
  $("forgotEmailForm").onsubmit = async (e) => {
    e.preventDefault();
    showAuthError("");
    showAuthSuccess("");
    const identifier = $("forgotEmailIdent").value.trim();
    const code = $("forgotEmailCode").value.trim();
    const new_password = $("forgotEmailNewPass").value;
    try {
      const res = await fetch(`${API_BASE}/api/auth/forgot/email-confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ identifier, code, new_password }),
      });
      const data = await res.json();
      if (!data.ok) {
        showAuthError(data.error || "Kod doğrulanamadı.");
        return;
      }
      $("forgotEmailForm").reset();
      showAuthView("login");
      $("loginIdentifier").value = identifier;
      showAuthSuccess(data.message || "Şifreniz sıfırlandı! Yeni şifrenizle giriş yapabilirsiniz.");
    } catch (err) {
      showAuthError("Sunucu bağlantı hatası.");
    }
  };

  // Login Submit
  $("loginForm").onsubmit = async (e) => {
    e.preventDefault();
    showAuthError("");
    showAuthSuccess("");
    const identifier = $("loginIdentifier").value.trim();
    const password = $("loginPassword").value;
    try {
      const res = await fetch(`${API_BASE}/api/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ identifier, password }),
      });
      const data = await res.json();
      if (!data.ok) {
        showAuthError(data.error || "Giriş yapılamadı.");
        return;
      }
      enterAuthenticatedApp(data);
      showStatus(`Hoş geldiniz, ${data.user.display_name}!`);
    } catch (err) {
      showAuthError("Sunucu bağlantı hatası.");
    }
  };

  // Register Submit
  $("registerForm").onsubmit = async (e) => {
    e.preventDefault();
    showAuthError("");
    showAuthSuccess("");
    const display_name = $("regDisplayName").value.trim();
    const username = $("regUsername").value.trim();
    const email = $("regEmail").value.trim();
    const password = $("regPassword").value;
    const recovery_answer = $("regRecoveryAnswer").value.trim();
    try {
      const res = await fetch(`${API_BASE}/api/auth/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ display_name, username, email, password, recovery_answer }),
      });
      const data = await res.json();
      if (!data.ok) {
        showAuthError(data.error || "Kayıt oluşturulamadı.");
        return;
      }
      enterAuthenticatedApp(data);
      showStatus(`Hesabınız oluşturuldu! Hoş geldiniz, ${data.user.display_name}.`);
    } catch (err) {
      showAuthError("Sunucu bağlantı hatası.");
    }
  };

  // Logout
  $("btnLogout").onclick = async () => {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
    } catch (err) {
      // ignore
    }
    state.token = "";
    localStorage.removeItem(TOKEN_KEY);
    showAuthGate();
  };

  // Profile Modal
  $("btnOpenProfile").onclick = () => {
    renderProfileModalContent();
    $("profileModal").classList.remove("hidden");
  };
  $("btnCloseProfile").onclick = () => $("profileModal").classList.add("hidden");
  $("profileBackdrop").onclick = () => $("profileModal").classList.add("hidden");

  document.querySelectorAll(".profile-tab").forEach((tab) => {
    tab.onclick = () => {
      document.querySelectorAll(".profile-tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      const target = tab.dataset.ptab;
      ["coupons", "favorites", "settings"].forEach((k) => {
        $(`ptab-${k}`).classList.toggle("hidden", k !== target);
      });
    };
  });

  // Save coupon to profile
  $("btnSaveCoupon").onclick = async () => {
    const coupons = getCouponsList();
    const coupon = coupons[state.selectedCouponIdx];
    if (!state.program || !coupon || !coupon.legs || !coupon.legs.length) {
      showStatus("Kaydedilecek aktif kupon bulunamadı.", true);
      return;
    }
    try {
      const res = await apiFetch("/api/profile/coupons", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          city: state.program.city || "Hipodrom",
          race_date: state.program.date || $("dateInput").value,
          title: coupon.title || "Altılı Ganyan",
          risk_profile: state.risk,
          combinations: coupon.combinations,
          estimated_cost_tl: coupon.estimated_cost_tl,
          legs: coupon.legs,
        }),
      });
      if (res.ok) {
        state.savedCoupons = res.coupons || [];
        updateUserNavUI();
        showStatus(`${coupon.title || "Altılı Ganyan"} kuponunuz profilinize kaydedildi!`);
      }
    } catch (err) {
      showStatus("Kupon kaydedilemedi.", true);
    }
  };

  // Save weights to profile
  $("btnSaveWeights").onclick = async () => {
    try {
      const res = await apiFetch("/api/profile/update", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          weights: state.weights,
          risk_pref: state.risk,
        }),
      });
      if (res.ok) {
        state.user = res.user;
        showStatus("Tahmin ağırlıklarınız ve kupon stratejiniz profilinize kaydedildi!");
      }
    } catch (err) {
      showStatus("Ağırlıklar kaydedilemedi.", true);
    }
  };

  // Update profile info
  $("btnSaveProfileInfo").onclick = async () => {
    const recoveryVal = $("profRecoveryAnswer") ? $("profRecoveryAnswer").value.trim() : "";
    const payload = {
      display_name: $("profDisplayName").value.trim(),
      risk_pref: $("profRiskPref").value,
      bio: $("profBio").value.trim(),
    };
    if (recoveryVal) {
      payload.recovery_answer = recoveryVal;
    }
    try {
      const res = await apiFetch("/api/profile/update", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        state.user = res.user;
        if ($("profRecoveryAnswer")) $("profRecoveryAnswer").value = "";
        updateUserNavUI();
        showStatus("Profil bilgileriniz güncellendi.");
      } else {
        showStatus(res.error || "Güncellenemedi.", true);
      }
    } catch (err) {
      showStatus("Profil güncelleme hatası.", true);
    }
  };

  // Change password
  $("btnChangePassword").onclick = async () => {
    const old_password = $("profOldPassword").value;
    const new_password = $("profNewPassword").value;
    try {
      const res = await apiFetch("/api/profile/password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ old_password, new_password }),
      });
      if (res.ok) {
        $("profOldPassword").value = "";
        $("profNewPassword").value = "";
        showStatus("Şifreniz başarıyla değiştirildi.");
      } else {
        showStatus(res.error || "Şifre değiştirilemedi.", true);
      }
    } catch (err) {
      showStatus("Şifre değiştirme hatası.", true);
    }
  };

  // Delete account permanently (Apple App Store Guideline 5.1.1v)
  $("btnDeleteAccount").onclick = async () => {
    const password = $("profDeletePassword").value;
    if (!password) {
      showStatus("Hesabınızı silmek için lütfen mevcut şifrenizi girin.", true);
      return;
    }
    if (!confirm("Hesabınızı ve tüm kayıtlı kupon/favori verilerinizi KALICI olarak silmek istediğinize emin misiniz?")) {
      return;
    }
    try {
      const res = await apiFetch("/api/profile/delete-account", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });
      if (res.ok) {
        $("profDeletePassword").value = "";
        $("profileModal").classList.add("hidden");
        state.token = "";
        localStorage.removeItem(TOKEN_KEY);
        showAuthGate();
        showAuthError("Hesabınız ve tüm verileriniz kalıcı olarak silindi.");
      } else {
        showStatus(res.error || "Hesap silinemedi.", true);
      }
    } catch (err) {
      showStatus("Hesap silme hatası.", true);
    }
  };

  // Favorite horse note modal
  $("btnDrawerFav").onclick = () => {
    if (state.currentDetailHorse) openFavNoteModal(state.currentDetailHorse);
  };
  $("btnCloseFavNote").onclick = () => $("favNoteModal").classList.add("hidden");
  $("favNoteBackdrop").onclick = () => $("favNoteModal").classList.add("hidden");
  $("btnConfirmFavNote").onclick = async () => {
    const h = state.pendingFavHorse;
    if (!h) return;
    const cleanName = normalizeHorseKey(h.name);
    const note = $("favNoteTextarea").value.trim();
    try {
      const res = await apiFetch("/api/profile/favorites", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          horse_name: cleanName,
          at_id: h.at_id || "",
          jockey: h.jockey || "",
          note,
        }),
      });
      if (res.ok) {
        state.favorites = res.favorites || [];
        $("favNoteModal").classList.add("hidden");
        updateUserNavUI();
        if (state.program) renderCurrentRace();
        if (state.currentDetailHorse) showHorseDetail(state.currentDetailHorse, false);
        showStatus(`${cleanName} takip listenize kaydedildi!`);
      }
    } catch (err) {
      showStatus("At takibe alınamadı.", true);
    }
  };

  $("btnAddFavManual").onclick = async () => {
    const name = normalizeHorseKey($("favHorseNameInput").value);
    const note = $("favHorseNoteInput").value.trim();
    if (!name) return;
    const res = await apiFetch("/api/profile/favorites", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ horse_name: name, note }),
    });
    if (res.ok) {
      state.favorites = res.favorites || [];
      $("favHorseNameInput").value = "";
      $("favHorseNoteInput").value = "";
      renderProfileModalContent();
      if (state.program) renderCurrentRace();
    }
  };

  $("dateInput").onchange = loadCities;
  $("btnFetchLive").onclick = fetchLiveProgram;
  $("btnLoadSample").onclick = loadSampleProgram;
  $("btnCloseDrawer").onclick = () => $("detailDrawer").classList.add("hidden");
  $("btnClosePhoto").onclick = () => {
    $("photoModal").classList.add("hidden");
    $("photoModalImg").src = "";
  };
  $("photoBackdrop").onclick = () => {
    $("photoModal").classList.add("hidden");
    $("photoModalImg").src = "";
  };

  $("btnDeepAnalyze").onclick = async () => {
    if (!state.program) return;
    const btn = $("btnDeepAnalyze");
    btn.disabled = true;
    btn.textContent = "⏳ Geçmiş Çekiliyor...";
    showStatus("Bu koşudaki tüm atların jokey uyumu ve pist geçmişi TJK'dan çekiliyor...");
    try {
      const data = await apiFetch("/api/race/deep-analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          program: state.program,
          race_idx: state.selectedRaceIdx,
          weights: state.weights,
          risk: state.risk,
        }),
      });
      if (data.ok) {
        state.program = data.program;
        renderAll();
        showStatus("Jokey uyumu ve pist deneyimi verileriyle tahminler güncellendi!");
      } else {
        showStatus(data.error || "Derin analiz yapılamadı.", true);
      }
    } catch (err) {
      showStatus(`Derin analiz hatası: ${err.message}`, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "🔍 Derin Analiz (Jokey & Pist Geçmişi)";
    }
  };

  $("btnResetWeights").onclick = () => {
    state.weights = { ...DEFAULT_WEIGHTS };
    renderWeightSliders();
    recalculateWithCurrentWeights();
  };

  document.querySelectorAll(".risk-pill").forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll(".risk-pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.risk = btn.dataset.risk;
      recalculateWithCurrentWeights();
    };
  });

  $("btnCopyCoupon").onclick = () => {
    const coupons = getCouponsList();
    const coupon = coupons[state.selectedCouponIdx];
    if (!coupon) return;
    const lines = [coupon.title || "Altılı Ganyan"];
    coupon.legs.forEach((l) => {
      lines.push(`${l.leg_no}. Ayak (${l.race_no}. Koşu): ${l.selected.map((s) => `${s.no}-${s.name}`).join(", ")}`);
    });
    lines.push(`Kombinasyon: ${coupon.combinations} | Tahmini Tutar: ${coupon.estimated_cost_tl} TL`);
    navigator.clipboard.writeText(lines.join("\n")).then(() => {
      showStatus(`${coupon.title || "Altılı Ganyan"} kuponu panoya kopyalandı.`);
    });
  };

  // Import Modal
  $("btnOpenImport").onclick = () => $("importModal").classList.remove("hidden");
  $("btnCloseImport").onclick = () => $("importModal").classList.add("hidden");
  $("importFile").onchange = (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      $("importText").value = reader.result;
    };
    reader.readAsText(file, "UTF-8");
  };

  $("btnConfirmImport").onclick = async () => {
    const raw = $("importText").value.trim();
    if (!raw) return;
    if (raw.startsWith("{")) {
      try {
        const parsed = JSON.parse(raw);
        state.program = parsed.races ? parsed : { city: "JSON Program", races: parsed };
        state.selectedRaceIdx = 0;
        $("importModal").classList.add("hidden");
        await recalculateWithCurrentWeights();
        showStatus("JSON programı içe aktarıldı.");
      } catch (err) {
        showStatus("Geçersiz JSON formatı.", true);
      }
      return;
    }

    try {
      const data = await apiFetch("/api/import/csv", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ csv: raw, risk: state.risk, weights: state.weights }),
      });
      if (!data.ok) {
        showStatus(data.error || "CSV içe aktarılamadı.", true);
        return;
      }
      state.program = data.program;
      state.selectedRaceIdx = 0;
      $("importModal").classList.add("hidden");
      renderAll();
      showStatus("CSV programı başarıyla analiz edildi.");
    } catch (err) {
      showStatus("CSV içe aktarım hatası.", true);
    }
  };

  // Add Horse Modal
  $("btnAddHorse").onclick = () => $("addHorseModal").classList.remove("hidden");
  $("btnCloseAddHorse").onclick = () => $("addHorseModal").classList.add("hidden");
  $("btnConfirmAddHorse").onclick = async () => {
    if (!state.program) return;
    const race = state.program.races[state.selectedRaceIdx];
    const name = $("newHorseName").value.trim();
    if (!name) return;

    const timeStr = $("newHorseTime").value.trim();
    let bestSec = null;
    const tm = timeStr.match(/(\d+)\.(\d{2})\.(\d{2})/);
    if (tm) bestSec = Number(tm[1]) * 60 + Number(tm[2]) + Number(tm[3]) / 100;

    const nextNo = Math.max(0, ...(race.horses || []).map((h) => h.no || 0)) + 1;
    race.horses.push({
      no: nextNo,
      name: name.toUpperCase(),
      age: "Özel",
      origin: "Manuel Giriş",
      weight: Number($("newHorseWeight").value) || 56,
      jockey: $("newHorseJockey").value.trim().toUpperCase() || "-",
      is_apprentice: false,
      hp: Number($("newHorseHp").value) || 0,
      last_6: $("newHorseLast6").value.trim(),
      kgs: Number($("newHorseKgs").value) || 18,
      s20: 15,
      best_time: timeStr || "-",
      best_time_sec: bestSec,
      ganyan: null,
      agf_pct: Number($("newHorseAgf").value) || 0,
      agf_raw: `%${Number($("newHorseAgf").value) || 0}`,
      scratched: false,
    });

    $("addHorseModal").classList.add("hidden");
    $("newHorseName").value = "";
    await recalculateWithCurrentWeights();
    showStatus("Yeni at koşuya eklendi ve tahminler güncellendi.");
  };
}

// Boot
initDate();
renderWeightSliders();
bindEvents();
checkSessionOnBoot();
