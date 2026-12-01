/* CaudyClood - galerie */
(function () {
  "use strict";

  const $ = function (id) { return document.getElementById(id); };
  const state = {
    page: 1,
    pageSize: 48,
    pages: 0,
    total: 0,
    items: [],
    filters: { device_id: "", q: "", date_from: "", date_to: "", media: "" },
    loading: false,
    currentPhoto: null,
  };

  function queryString(extra) {
    const params = new URLSearchParams();
    if (state.filters.device_id) params.set("device_id", state.filters.device_id);
    if (state.filters.q) params.set("q", state.filters.q);
    if (state.filters.date_from) params.set("date_from", state.filters.date_from);
    if (state.filters.date_to) params.set("date_to", state.filters.date_to);
    if (state.filters.media) params.set("media", state.filters.media);
    params.set("page", state.page);
    params.set("page_size", state.pageSize);
    if (extra) Object.keys(extra).forEach(function (key) { params.set(key, extra[key]); });
    return params.toString();
  }

  async function loadDevices() {
    try {
      const devices = await CC.api("/api/photos/devices");
      const select = $("filterDevice");
      devices.forEach(function (device) {
        const option = document.createElement("option");
        option.value = device.id;
        option.textContent = device.name;
        select.appendChild(option);
      });
    } catch (error) {
      /* l'utilisateur peut tout de même voir la galerie */
    }
  }

  function photoCard(photo) {
    const thumb = photo.thumb_url
      ? '<img loading="lazy" src="' + CC.escapeHtml(photo.thumb_url) + '" alt="' + CC.escapeHtml(photo.filename) + '">'
      : '<div class="no-thumb"><span style="font-size:1.8rem">' + (photo.is_video ? "▶" : "▣") + "</span><span>" +
        CC.escapeHtml(photo.is_video ? "Vidéo" : "Aperçu indisponible") + "</span></div>";
    return '<article class="photo-card" data-id="' + photo.id + '" tabindex="0" role="button" aria-label="Aperçu de ' +
      CC.escapeHtml(photo.filename) + '">' + thumb +
      (photo.is_video ? '<span class="video-badge">VIDÉO</span>' : "") +
      '<div class="photo-overlay"><span>' + CC.escapeHtml(photo.filename) + "</span><span>" +
      CC.formatDate(photo.taken_at, false) + "</span></div></article>";
  }

  function render(reset) {
    const grid = $("photoGrid");
    if (reset) grid.innerHTML = "";
    if (!state.items.length) {
      grid.innerHTML = '<div class="empty-state">Aucune photo ne correspond à ces filtres.</div>';
      $("loadMore").hidden = true;
      $("galleryCount").textContent = "0 photo";
      return;
    }
    if (reset) {
      grid.innerHTML = state.items.map(photoCard).join("");
    } else {
      const wrapper = document.createElement("div");
      wrapper.innerHTML = state.items.map(photoCard).join("");
      while (wrapper.firstChild) grid.appendChild(wrapper.firstChild);
    }
    grid.querySelectorAll(".photo-card").forEach(function (card) {
      const open = function () { openPhoto(Number(card.dataset.id)); };
      card.addEventListener("click", open);
      card.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(); }
      });
    });
    $("galleryCount").textContent = state.total + " élément" + (state.total > 1 ? "s" : "") +
      " · page " + state.page + " / " + Math.max(1, state.pages);
    $("loadMore").hidden = state.page >= state.pages;
  }

  async function fetchPage(reset) {
    if (state.loading) return;
    state.loading = true;
    if (reset) {
      state.page = 1;
      $("photoGrid").innerHTML = '<div class="empty-state">Chargement de la galerie…</div>';
    }
    try {
      const data = await CC.api("/api/photos?" + queryString());
      state.total = data.total;
      state.pages = data.pages;
      if (reset) state.items = data.items;
      else state.items = state.items.concat(data.items);
      render(reset);
    } catch (error) {
      CC.toast(error.message, "error");
      $("photoGrid").innerHTML = '<div class="empty-state">Impossible de charger la galerie.</div>';
    } finally {
      state.loading = false;
    }
  }

  function readFilters() {
    state.filters.device_id = $("filterDevice").value;
    state.filters.q = $("filterSearch").value.trim();
    state.filters.date_from = $("filterFrom").value;
    state.filters.date_to = $("filterTo").value;
    state.filters.media = $("filterMedia").value;
  }

  async function openPhoto(id) {
    let photo = state.items.find(function (item) { return item.id === id; });
    if (!photo) {
      try { photo = await CC.api("/api/photos/" + id); } catch (error) { CC.toast(error.message, "error"); return; }
    }
    state.currentPhoto = photo;
    const media = $("lightboxMedia");
    if (photo.is_video) {
      media.innerHTML = '<video controls autoplay src="' + CC.escapeHtml(photo.file_url) + '"></video>';
    } else {
      media.innerHTML = '<img src="' + CC.escapeHtml(photo.file_url) + '" alt="' + CC.escapeHtml(photo.filename) + '">';
    }
    $("lightboxTitle").textContent = photo.original_filename || photo.filename;
    const details = [
      ["Appareil", photo.device_name || "—"],
      ["Prise de vue", CC.formatDate(photo.taken_at)],
      ["Envoyée", CC.formatDate(photo.uploaded_at)],
      ["Taille", CC.formatBytes(photo.size)],
      ["Dimensions", photo.width && photo.height ? photo.width + " × " + photo.height : "—"],
      ["Type", photo.mime || "—"],
      ["SHA-256", photo.sha256 ? photo.sha256.slice(0, 20) + "…" : "—"],
    ];
    $("lightboxDetails").innerHTML = details.map(function (row) {
      return "<dt>" + CC.escapeHtml(row[0]) + "</dt><dd>" + CC.escapeHtml(row[1]) + "</dd>";
    }).join("");
    const download = $("lightboxDownload");
    download.href = photo.file_url;
    download.setAttribute("download", photo.original_filename || photo.filename);
    const del = $("lightboxDelete");
    if (del) del.dataset.id = photo.id;
    $("lightbox").hidden = false;
    document.body.style.overflow = "hidden";
  }

  function closeLightbox() {
    $("lightbox").hidden = true;
    $("lightboxMedia").innerHTML = "";
    document.body.style.overflow = "";
  }

  async function deleteCurrent() {
    const button = $("lightboxDelete");
    if (!button || !state.currentPhoto) return;
    if (!confirm("Supprimer définitivement « " + (state.currentPhoto.original_filename || state.currentPhoto.filename) + " » ?")) return;
    button.disabled = true;
    try {
      await CC.api("/api/photos/" + state.currentPhoto.id, { method: "DELETE" });
      CC.toast("Photo supprimée.", "success");
      closeLightbox();
      await fetchPage(true);
    } catch (error) {
      CC.toast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  const form = $("filterForm");
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    readFilters();
    fetchPage(true);
  });
  $("filterDevice").addEventListener("change", function () { readFilters(); fetchPage(true); });
  $("filterMedia").addEventListener("change", function () { readFilters(); fetchPage(true); });
  let searchTimer = null;
  $("filterSearch").addEventListener("input", function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () { readFilters(); fetchPage(true); }, 350);
  });
  $("resetFilters").addEventListener("click", function () {
    form.reset();
    readFilters();
    fetchPage(true);
  });
  $("refreshGallery").addEventListener("click", function () { fetchPage(true); });
  $("loadMore").addEventListener("click", function () {
    state.page += 1;
    fetchPage(false);
  });
  document.querySelectorAll("[data-size]").forEach(function (button) {
    button.addEventListener("click", function () {
      document.querySelectorAll("[data-size]").forEach(function (b) { b.classList.remove("active"); });
      button.classList.add("active");
      $("photoGrid").classList.toggle("compact", button.dataset.size === "compact");
    });
  });
  document.querySelectorAll("[data-close-lightbox]").forEach(function (element) {
    element.addEventListener("click", closeLightbox);
  });
  const deleteButton = $("lightboxDelete");
  if (deleteButton) deleteButton.addEventListener("click", deleteCurrent);

  (async function init() {
    await loadDevices();
    const params = new URLSearchParams(location.search);
    if (params.get("photo")) {
      try {
        const photo = await CC.api("/api/photos/" + params.get("photo"));
        state.items = [photo];
        render(true);
        openPhoto(photo.id);
      } catch (error) {
        CC.toast(error.message, "error");
      }
    }
    fetchPage(true);
  })();
})();