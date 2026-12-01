/* CaudyClood - tableau de bord */
(function () {
  "use strict";

  const $ = function (id) { return document.getElementById(id); };
  const platformIcon = { phone: "▯", tablet: "▭", pc: "▣", other: "◇" };

  function renderServerLinks(urls) {
    const box = $("serverLinks");
    if (!box) return;
    const entries = [
      ["Local", urls.local],
      ["Réseau", urls.lan],
      ["PWA", urls.pwa],
    ];
    if (urls.public) entries.push(["Public", urls.public]);
    if (urls.tunnel) entries.push(["Tunnel", urls.tunnel]);
    if (urls.wan) entries.push(["WAN", urls.wan]);
    if (Array.isArray(urls.endpoints) && urls.endpoints.length > 1) {
      entries.push(["Bascule PWA", urls.endpoints.length + " adresses"]);
    }
    box.innerHTML = entries.filter(function (entry) { return !!entry[1]; }).map(function (entry) {
      return '<span class="url-pill">' + CC.escapeHtml(entry[0]) + " · " + CC.escapeHtml(entry[1]) +
        ' <button type="button" data-copy="' + CC.escapeHtml(entry[1]) + '">Copier</button></span>';
    }).join("");
    box.querySelectorAll("[data-copy]").forEach(function (button) {
      button.addEventListener("click", function () { CC.copy(button.dataset.copy); });
    });
  }

  function renderActivity(activity) {
    const chart = $("activityChart");
    if (!chart) return;
    const max = Math.max.apply(null, activity.map(function (item) { return item.count; }).concat([1]));
    chart.innerHTML = activity.map(function (item) {
      const height = Math.max(3, Math.round((item.count / max) * 100));
      return '<div class="chart-col">' +
        '<div class="chart-bar-wrap"><div class="chart-bar" style="height:' + height + '%" data-value="' + item.count + ' photo' + (item.count > 1 ? "s" : "") + '"></div></div>' +
        '<span class="chart-label">' + CC.escapeHtml(item.label) + "</span></div>";
    }).join("");
  }

  function renderDisk(disk) {
    const percent = Number(disk.percent || 0);
    const ring = $("diskRing");
    if (ring) ring.style.setProperty("--pct", Math.min(100, Math.max(0, percent)));
    $("diskPercent").textContent = percent.toFixed(0) + "%";
    $("diskUsed").textContent = CC.formatBytes(disk.used);
    $("diskFree").textContent = CC.formatBytes(disk.free);
    $("diskTotal").textContent = CC.formatBytes(disk.total);
    $("diskPath").textContent = disk.path || "—";
    $("statDiskFree").textContent = CC.formatBytes(disk.free);
    $("statDiskFoot").textContent = percent.toFixed(1) + "% utilisé sur " + CC.formatBytes(disk.total);
  }

  function renderNetwork(network) {
    const box = $("networkMini");
    if (!box) return;
    const upnp = network.upnp || {};
    const cf = network.cloudflare || {};
    const upnpBadge = upnp.mapped
      ? '<span class="badge ok">Ouvert</span>'
      : upnp.error
        ? '<span class="badge err" title="' + CC.escapeHtml(upnp.error) + '">Échec</span>'
        : '<span class="badge neutral">Inactif</span>';
    const cfBadge = cf.running
      ? '<span class="badge ok">Actif</span>'
      : cf.error
        ? '<span class="badge err" title="' + CC.escapeHtml(cf.error) + '">Erreur</span>'
        : '<span class="badge neutral">Inactif</span>';
    box.innerHTML =
      '<div class="row"><span>UPnP</span>' + upnpBadge + "</div>" +
      '<div class="row"><span>Cloudflare Tunnel</span>' + cfBadge + "</div>" +
      (upnp.external_ip ? '<div class="row"><span>IP publique</span><strong>' + CC.escapeHtml(upnp.external_ip) + "</strong></div>" : "");
  }

  function renderRecent(photos) {
    const grid = $("recentGrid");
    if (!grid) return;
    if (!photos.length) {
      grid.innerHTML = '<div class="empty-state">Aucune photo pour le moment. Ajoutez un appareil et envoyez vos premières photos.</div>';
      return;
    }
    grid.innerHTML = photos.map(function (photo) {
      const thumb = photo.thumb_url
        ? '<img loading="lazy" src="' + CC.escapeHtml(photo.thumb_url) + '" alt="' + CC.escapeHtml(photo.filename) + '">'
        : '<div class="fallback">' + (photo.is_video ? "▶" : "▣") + "</div>";
      return '<a class="recent-item" href="/gallery?photo=' + photo.id + '" title="' + CC.escapeHtml(photo.filename) + '">' + thumb + "</a>";
    }).join("");
  }

  function renderDevices(devices) {
    const list = $("deviceList");
    if (!list) return;
    if (!devices.length) {
      list.innerHTML = '<div class="empty-state">Aucun appareil. Créez-en un dans Paramètres → Appareils.</div>';
      return;
    }
    list.innerHTML = devices.slice(0, 6).map(function (device) {
      const icon = platformIcon[device.platform] || "◇";
      const status = device.revoked
        ? '<span class="badge err">Révoqué</span>'
        : device.online
          ? '<span class="badge ok">En ligne</span>'
          : '<span class="badge neutral">Hors ligne</span>';
      return '<div class="device-row">' +
        '<span class="device-icon">' + icon + "</span>" +
        '<div class="device-info"><strong>' + CC.escapeHtml(device.name) + "</strong><small>" +
        CC.escapeHtml(device.folder) + " · " + device.photo_count + " photo" + (device.photo_count > 1 ? "s" : "") +
        " · " + CC.formatBytes(device.bytes_used) + "</small></div>" +
        '<div class="device-meta">' + status + "<br>" + CC.escapeHtml(CC.relativeDate(device.last_seen)) + "</div></div>";
    }).join("");
  }

  function renderEvents(events) {
    const list = $("eventList");
    if (!list) return;
    if (!events.length) {
      list.innerHTML = '<div class="empty-state">Aucun événement.</div>';
      return;
    }
    list.innerHTML = events.map(function (event) {
      return '<div class="event-row">' +
        '<span class="event-dot ' + CC.escapeHtml(event.level) + '"></span>' +
        '<div class="event-body"><p>' + CC.escapeHtml(event.message) + "</p><small>" +
        CC.escapeHtml(CC.relativeDate(event.created_at)) + " · " + CC.escapeHtml(event.category) + "</small></div></div>";
    }).join("");
  }

  async function load() {
    const refresh = $("refreshDashboard");
    if (refresh) refresh.disabled = true;
    try {
      const data = await CC.api("/api/dashboard");
      const online = data.counts.active_devices > 0;
      $("serverDot").className = "status-dot " + (online ? "online" : "offline");
      $("serverStatusTitle").textContent = data.server.name + " · " + (data.server.https ? "HTTPS" : "HTTP");
      $("serverStatusText").textContent = "Serveur actif depuis " + CC.formatDuration(data.server.uptime_seconds) +
        " · " + (data.counts.active_devices || 0) + " appareil(s) en ligne";
      renderServerLinks(data.server.urls || {});
      $("statDevices").textContent = data.counts.devices;
      $("statDevicesFoot").textContent = "dont " + data.counts.active_devices + " en ligne";
      $("statPhotos").textContent = data.counts.photos;
      $("statPhotosFoot").textContent = CC.formatBytes(data.counts.bytes);
      $("statPending").textContent = data.counts.pending_uploads;
      renderDisk(data.disk || {});
      renderNetwork(data.network || {});
      renderActivity(data.activity || []);
      renderRecent(data.recent_photos || []);
      renderDevices(data.devices || []);
      renderEvents(data.events || []);
    } catch (error) {
      CC.toast(error.message, "error");
      $("serverDot").className = "status-dot offline";
      $("serverStatusText").textContent = "Connexion impossible au serveur.";
    } finally {
      if (refresh) refresh.disabled = false;
    }
  }

  const refresh = $("refreshDashboard");
  if (refresh) refresh.addEventListener("click", load);
  load();
  setInterval(function () {
    if (!document.hidden) load();
  }, 20000);
})();