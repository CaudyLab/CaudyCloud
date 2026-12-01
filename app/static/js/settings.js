/* CaudyClood - paramètres */
(function () {
  "use strict";

  const $ = function (id) { return document.getElementById(id); };
  const state = { settings: null, devices: [], status: null, users: [], deviceMode: "create" };

  function activateTab(name, updateHash) {
    document.querySelectorAll(".settings-tab").forEach(function (tab) {
      tab.classList.toggle("active", tab.dataset.tab === name);
    });
    document.querySelectorAll(".settings-section").forEach(function (section) {
      section.classList.toggle("active", section.id === "tab-" + name);
    });
    if (updateHash) history.replaceState(null, "", "#" + name);
    if (name === "logs") loadLogs();
    if (name === "devices") loadDevices();
    if (name === "users") loadUsers();
    if (name === "general" || name === "security") loadStatus();
  }

  function populateGeneral(settings) {
    state.settings = settings;
    $("setServerName").value = settings.server_name || "";
    $("setPort").value = settings.port || 8443;
    $("setHost").value = settings.host || "0.0.0.0";
    $("setQuota").value = settings.quota_per_device_gb || 0;
    $("setRootDir").value = settings.root_dir || "";
    $("setAutoOpen").checked = !!settings.auto_open_browser;
    $("setHttps").checked = !!settings.https_enabled;
    $("setTlsMode").value = settings.tls_mode || "selfsigned";
    $("setCertFile").value = settings.cert_file || "";
    $("setKeyFile").value = settings.key_file || "";
    $("setUpnp").checked = !!settings.upnp_enabled;
    $("setUpnpPort").value = settings.upnp_external_port || 0;
    $("setCloudflare").checked = !!settings.cloudflare_enabled;
    $("setCloudflareToken").value = "";
    $("setCloudflareToken").placeholder = settings.cloudflare_token_set
      ? "Jeton enregistré (" + settings.cloudflare_token_preview + ") — laisser vide"
      : "Jeton Cloudflare (optionnel)";
    $("setCloudflareHostname").value = settings.cloudflare_hostname || "";
    updateTlsHelp();
  }

  function updateTlsHelp() {
    const mode = $("setTlsMode").value;
    const help = $("tlsHelp");
    if (mode === "selfsigned") {
      help.textContent = "Le certificat auto-signé est généré automatiquement. Acceptez l'avertissement de sécurité sur les téléphones.";
    } else if (mode === "custom") {
      help.textContent = "Indiquez le certificat et la clé privée (par exemple générés par Let's Encrypt / Certbot).";
    } else {
      help.textContent = "Cloudflare Tunnel permet un accès HTTPS public sans ouvrir de port. Installez cloudflared et renseignez un jeton ou laissez cloudflared créer un tunnel rapide.";
    }
  }

  async function loadSettings() {
    try {
      populateGeneral(await CC.api("/api/settings"));
    } catch (error) {
      CC.toast(error.message, "error");
    }
  }

  async function saveGeneral(event) {
    event.preventDefault();
    const button = $("saveGeneral");
    button.disabled = true;
    const payload = {
      server_name: $("setServerName").value.trim(),
      port: Number($("setPort").value),
      host: $("setHost").value.trim() || "0.0.0.0",
      quota_per_device_gb: Number($("setQuota").value || 0),
      root_dir: $("setRootDir").value.trim(),
      auto_open_browser: $("setAutoOpen").checked,
      https_enabled: $("setHttps").checked,
      tls_mode: $("setTlsMode").value,
      cert_file: $("setCertFile").value.trim(),
      key_file: $("setKeyFile").value.trim(),
      upnp_enabled: $("setUpnp").checked,
      upnp_external_port: Number($("setUpnpPort").value || 0),
      cloudflare_enabled: $("setCloudflare").checked,
      cloudflare_hostname: $("setCloudflareHostname").value.trim(),
    };
    const token = $("setCloudflareToken").value.trim();
    if (token) payload.cloudflare_token = token;
    try {
      const result = await CC.api("/api/settings", { method: "PATCH", body: payload });
      populateGeneral(result.settings);
      $("generalStatus").textContent = result.message || "Enregistré.";
      CC.toast(result.message || "Paramètres enregistrés.", result.restart_required ? "warning" : "success");
      loadStatus();
    } catch (error) {
      CC.toast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  function statusItem(label, value, extraClass) {
    return '<div class="status-item"><span class="label">' + CC.escapeHtml(label) + '</span><span class="value ' +
      (extraClass || "") + '">' + value + "</span></div>";
  }

  async function loadStatus() {
    try {
      const status = await CC.api("/api/system/status");
      state.status = status;
      const urls = status.server.urls || {};
      const cert = status.certificate || {};
      const upnp = status.upnp || {};
      const cf = status.cloudflare || {};
      const disk = status.disk || {};
      const certText = cert.exists
        ? (cert.self_signed ? "Auto-signé" : "Personnalisé") + " · expire le " + CC.formatDate(cert.not_after, false)
        : "Aucun certificat";
      $("systemStatus").innerHTML = [
        statusItem("Interface locale", '<a href="' + CC.escapeHtml(urls.local || "#") + '" target="_blank">' + CC.escapeHtml(urls.local || "—") + "</a>"),
        statusItem("Accès réseau", CC.escapeHtml(urls.lan || "—")),
        statusItem("Adresse publique", urls.public ? CC.escapeHtml(urls.public) : "Non configurée"),
        statusItem("Version", CC.escapeHtml(status.server.version || "—") + " · Python " + CC.escapeHtml((status.python || "").split(" ")[0])),
        statusItem("Temps de fonctionnement", CC.escapeHtml(CC.formatDuration(status.server.uptime_seconds))),
        statusItem("Certificat", CC.escapeHtml(certText)),
        statusItem("Disque", CC.formatBytes(disk.free) + " libres sur " + CC.formatBytes(disk.total) + " (" + (disk.percent || 0) + "%)"),
        statusItem("UPnP", upnp.mapped ? '<span class="badge ok">Port ouvert</span>' : upnp.error ? '<span class="badge err" title="' + CC.escapeHtml(upnp.error) + '">Échec</span>' : '<span class="badge neutral">Inactif</span>'),
        statusItem("Cloudflare", cf.running ? '<span class="badge ok">Tunnel actif</span>' : cf.error ? '<span class="badge err" title="' + CC.escapeHtml(cf.error) + '">Erreur</span>' : '<span class="badge neutral">Inactif</span>'),
        statusItem("URL du tunnel", cf.url ? CC.escapeHtml(cf.url) : "—"),
        statusItem("Bascule PWA", Array.isArray(urls.endpoints)
          ? CC.escapeHtml(urls.endpoints.length + " adresse" + (urls.endpoints.length > 1 ? "s" : "") + " annoncée" + (urls.endpoints.length > 1 ? "s" : ""))
          : "—"),
        statusItem("Relances tunnel", cf.restarts ? CC.escapeHtml(String(cf.restarts)) : "0"),
        statusItem("Base de données", CC.formatBytes(status.database.size)),
      ].join("");
      $("certSummary").textContent = certText + (cert.sha256 ? " · empreinte " + cert.sha256.slice(0, 24) + "…" : "");
      $("firewallHelp").textContent = status.firewall_help || "—";
      const pwaUrl = urls.pwa || (urls.lan ? urls.lan + "/pwa/" : "/pwa/");
      $("pwaLinkText").textContent = pwaUrl;
    } catch (error) {
      CC.toast(error.message, "error");
    }
  }

  async function showPwaQr() {
    const status = state.status;
    const urls = (status && status.server.urls) || {};
    const url = urls.pwa || (urls.lan ? urls.lan + "/pwa/" : location.origin + "/pwa/");
    try {
      const result = await CC.api("/api/system/qr?url=" + encodeURIComponent(url));
      $("pwaQr").src = result.qr_data_url;
      $("pwaQr").hidden = false;
      $("pwaLinkText").textContent = url;
    } catch (error) {
      CC.toast(error.message, "error");
    }
  }

  function platformLabel(value) {
    return { phone: "Téléphone", tablet: "Tablette", pc: "PC", other: "Autre" }[value] || value || "Autre";
  }

  async function loadDevices() {
    try {
      state.devices = await CC.api("/api/devices");
      renderDevices();
    } catch (error) {
      CC.toast(error.message, "error");
    }
  }

  function renderDevices() {
    const list = $("deviceAdminList");
    if (!state.devices.length) {
      list.innerHTML = '<div class="empty-state">Aucun appareil. Cliquez sur « Ajouter un appareil » pour générer un QR code d\'appairage.</div>';
      return;
    }
    list.innerHTML = state.devices.map(function (device) {
      const badge = device.revoked
        ? '<span class="badge err">Révoqué</span>'
        : device.online
          ? '<span class="badge ok">En ligne</span>'
          : '<span class="badge neutral">Hors ligne</span>';
      const quota = device.quota_bytes
        ? CC.formatBytes(device.bytes_used) + " / " + CC.formatBytes(device.quota_bytes)
        : CC.formatBytes(device.bytes_used) + " · quota global";
      return '<div class="device-admin-card" data-id="' + device.id + '">' +
        '<span class="device-icon">' + (device.platform === "pc" ? "▣" : device.platform === "tablet" ? "▭" : "▯") + "</span>" +
        '<div class="device-info"><strong>' + CC.escapeHtml(device.name) + " " + badge + "</strong>" +
        "<small>Dossier : <code>" + CC.escapeHtml(device.folder) + "</code> · " + platformLabel(device.platform) + "</small>" +
        "<small>" + device.photo_count + " photo" + (device.photo_count > 1 ? "s" : "") + " · " + quota +
        " · jeton " + CC.escapeHtml(device.token_prefix) + "… · vu " + CC.escapeHtml(CC.relativeDate(device.last_seen)) + "</small></div>" +
        '<div class="device-actions">' +
        '<button class="btn btn-ghost" data-action="edit" data-id="' + device.id + '">Modifier</button>' +
        '<button class="btn btn-ghost" data-action="token" data-id="' + device.id + '">QR / jeton</button>' +
        (device.revoked
          ? '<button class="btn btn-ghost" data-action="revoke" data-id="' + device.id + '">Réactiver</button>'
          : '<button class="btn btn-ghost" data-action="revoke" data-id="' + device.id + '">Révoquer</button>') +
        '<button class="btn btn-danger" data-action="delete" data-id="' + device.id + '">Supprimer</button>' +
        "</div></div>";
    }).join("");
    list.querySelectorAll("[data-action]").forEach(function (button) {
      button.addEventListener("click", function () { deviceAction(button.dataset.action, Number(button.dataset.id)); });
    });
  }

  async function deviceAction(action, id) {
    const device = state.devices.find(function (item) { return item.id === id; });
    if (!device) return;
    if (action === "edit") {
      state.deviceMode = "edit";
      $("deviceModalTitle").textContent = "Modifier l'appareil";
      $("deviceSubmit").textContent = "Enregistrer";
      $("deviceId").value = device.id;
      $("deviceName").value = device.name;
      $("deviceFolder").value = device.folder;
      $("devicePlatform").value = device.platform;
      $("deviceQuota").value = device.quota_gb == null ? "" : device.quota_gb;
      CC.openModal("deviceModal");
    } else if (action === "token") {
      if (!confirm("Réinitialiser le jeton de « " + device.name + " » ? L'ancien jeton cessera de fonctionner.")) return;
      try {
        const result = await CC.api("/api/devices/" + id + "/reset-token", { method: "POST" });
        showPairing(result, device.name);
        loadDevices();
      } catch (error) { CC.toast(error.message, "error"); }
    } else if (action === "revoke") {
      if (device.revoked) {
        if (!confirm("Réactiver cet appareil ? Un nouveau jeton sera généré.")) return;
        try {
          const result = await CC.api("/api/devices/" + id + "/reset-token", { method: "POST" });
          showPairing(result, device.name);
          loadDevices();
        } catch (error) { CC.toast(error.message, "error"); }
      } else {
        if (!confirm("Révoquer « " + device.name + " » ? Son jeton ne fonctionnera plus.")) return;
        try {
          await CC.api("/api/devices/" + id + "/revoke", { method: "POST" });
          CC.toast("Appareil révoqué.", "success");
          loadDevices();
        } catch (error) { CC.toast(error.message, "error"); }
      }
    } else if (action === "delete") {
      if (!confirm("Supprimer « " + device.name + " », ses photos et son dossier ? Cette action est irréversible.")) return;
      if (!confirm("Confirmez une seconde fois la suppression définitive.")) return;
      try {
        await CC.api("/api/devices/" + id, { method: "DELETE" });
        CC.toast("Appareil supprimé.", "success");
        loadDevices();
        loadStatus();
      } catch (error) { CC.toast(error.message, "error"); }
    }
  }

  function showPairing(result, deviceName) {
    $("pairingQr").src = result.qr_data_url;
    $("pairingToken").value = result.token;
    $("pairingUrl").value = result.pairing_url;
    $("pairingPanel").hidden = false;
    $("pairingPanel").scrollIntoView({ behavior: "smooth", block: "start" });
    CC.toast("QR code prêt pour « " + deviceName + " ».", "success");
  }

  async function submitDevice(event) {
    event.preventDefault();
    const id = $("deviceId").value;
    const payload = {
      name: $("deviceName").value.trim(),
      folder: $("deviceFolder").value.trim() || null,
      platform: $("devicePlatform").value,
      quota_gb: $("deviceQuota").value === "" ? null : Number($("deviceQuota").value),
    };
    const button = $("deviceSubmit");
    button.disabled = true;
    try {
      if (state.deviceMode === "edit" && id) {
        await CC.api("/api/devices/" + id, { method: "PATCH", body: payload });
        CC.toast("Appareil modifié.", "success");
        CC.closeModal("deviceModal");
      } else {
        const result = await CC.api("/api/devices", { method: "POST", body: payload });
        CC.closeModal("deviceModal");
        showPairing(result, result.name);
      }
      loadDevices();
    } catch (error) {
      CC.toast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  async function loadUsers() {
    try {
      state.users = await CC.api("/api/users");
      renderUsers();
    } catch (error) { CC.toast(error.message, "error"); }
  }

  function renderUsers() {
    const list = $("userList");
    list.innerHTML = state.users.map(function (user) {
      return '<div class="user-row"><span class="avatar">' + CC.escapeHtml((user.username || "?")[0].toUpperCase()) + "</span>" +
        '<div class="grow"><strong>' + CC.escapeHtml(user.username) + "</strong> " +
        (user.is_admin ? '<span class="badge ok">Admin</span>' : '<span class="badge neutral">Utilisateur</span>') +
        "<br><small class=\"muted\">Dernière connexion : " + CC.escapeHtml(CC.relativeDate(user.last_login)) + "</small></div>" +
        '<div class="device-actions">' +
        '<button class="btn btn-ghost" data-user-action="password" data-id="' + user.id + '">Mot de passe</button>' +
        '<button class="btn btn-ghost" data-user-action="admin" data-id="' + user.id + '">' + (user.is_admin ? "Retirer admin" : "Rendre admin") + "</button>" +
        '<button class="btn btn-danger" data-user-action="delete" data-id="' + user.id + '">Supprimer</button>' +
        "</div></div>";
    }).join("");
    list.querySelectorAll("[data-user-action]").forEach(function (button) {
      button.addEventListener("click", function () { userAction(button.dataset.userAction, Number(button.dataset.id)); });
    });
  }

  async function userAction(action, id) {
    const user = state.users.find(function (item) { return item.id === id; });
    if (!user) return;
    try {
      if (action === "password") {
        const password = prompt("Nouveau mot de passe pour « " + user.username + " » (4 caractères minimum) :");
        if (!password) return;
        await CC.api("/api/users/" + id, { method: "PATCH", body: { password: password } });
        CC.toast("Mot de passe mis à jour.", "success");
      } else if (action === "admin") {
        await CC.api("/api/users/" + id, { method: "PATCH", body: { is_admin: !user.is_admin } });
        CC.toast("Rôle mis à jour.", "success");
      } else if (action === "delete") {
        if (!confirm("Supprimer l'utilisateur « " + user.username + " » ?")) return;
        await CC.api("/api/users/" + id, { method: "DELETE" });
        CC.toast("Utilisateur supprimé.", "success");
      }
      loadUsers();
    } catch (error) { CC.toast(error.message, "error"); }
  }

  async function createUser(event) {
    event.preventDefault();
    try {
      await CC.api("/api/users", {
        method: "POST",
        body: {
          username: $("newUsername").value.trim(),
          password: $("newUserPassword").value,
          is_admin: $("newUserAdmin").checked,
        },
      });
      $("userForm").reset();
      CC.toast("Utilisateur créé.", "success");
      loadUsers();
    } catch (error) { CC.toast(error.message, "error"); }
  }

  async function changePassword(event) {
    event.preventDefault();
    if ($("newPassword").value !== $("confirmPassword").value) {
      CC.toast("Les deux mots de passe ne correspondent pas.", "error");
      return;
    }
    try {
      await CC.api("/api/auth/change-password", {
        method: "POST",
        body: {
          current_password: $("currentPassword").value,
          new_password: $("newPassword").value,
        },
      });
      $("passwordForm").reset();
      CC.toast("Mot de passe modifié.", "success");
    } catch (error) { CC.toast(error.message, "error"); }
  }

  async function loadLogs() {
    const params = new URLSearchParams({ page: "1", page_size: "100" });
    if ($("logLevel").value) params.set("level", $("logLevel").value);
    if ($("logCategory").value) params.set("category", $("logCategory").value);
    try {
      const events = await CC.api("/api/events?" + params.toString());
      const list = $("logList");
      if (!events.length) {
        list.innerHTML = '<div class="empty-state">Aucun événement pour ces filtres.</div>';
        return;
      }
      list.innerHTML = events.map(function (event) {
        return '<div class="log-row"><span class="log-time">' + CC.escapeHtml(CC.formatDate(event.created_at)) + "</span>" +
          '<span class="log-cat"><span class="log-level ' + CC.escapeHtml(event.level) + '">' + CC.escapeHtml(event.level) + "</span>" +
          CC.escapeHtml(event.category) + "</span>" +
          '<span class="log-msg">' + CC.escapeHtml(event.message) + "</span></div>";
      }).join("");
    } catch (error) { CC.toast(error.message, "error"); }
  }

  async function actionWithConfirm(label, url, method) {
    if (!confirm(label)) return;
    try {
      const result = await CC.api(url, { method: method || "POST" });
      CC.toast(result.message || "Action effectuée.", "success");
      setTimeout(loadStatus, 1200);
    } catch (error) { CC.toast(error.message, "error"); }
  }

  document.querySelectorAll(".settings-tab").forEach(function (tab) {
    tab.addEventListener("click", function () { activateTab(tab.dataset.tab, true); });
  });
  $("setTlsMode").addEventListener("change", updateTlsHelp);
  $("generalForm").addEventListener("submit", saveGeneral);
  $("addDeviceBtn").addEventListener("click", function () {
    state.deviceMode = "create";
    $("deviceModalTitle").textContent = "Ajouter un appareil";
    $("deviceSubmit").textContent = "Créer l'appareil";
    $("deviceForm").reset();
    $("deviceId").value = "";
    CC.openModal("deviceModal");
  });
  $("deviceForm").addEventListener("submit", submitDevice);
  $("closePairing").addEventListener("click", function () { $("pairingPanel").hidden = true; });
  $("copyToken").addEventListener("click", function () { CC.copy($("pairingToken").value); });
  $("copyPairingUrl").addEventListener("click", function () { CC.copy($("pairingUrl").value); });
  $("showPwaQr").addEventListener("click", showPwaQr);
  $("userForm").addEventListener("submit", createUser);
  $("passwordForm").addEventListener("submit", changePassword);
  $("refreshLogs").addEventListener("click", loadLogs);
  $("logLevel").addEventListener("change", loadLogs);
  $("logCategory").addEventListener("change", loadLogs);
  $("reloadStatus").addEventListener("click", loadStatus);
  $("refreshSettings").addEventListener("click", function () { loadSettings(); loadStatus(); loadDevices(); loadUsers(); loadLogs(); });
  $("restartServer").addEventListener("click", function () { actionWithConfirm("Redémarrer le serveur maintenant ?", "/api/settings/restart"); });
  $("regenCert").addEventListener("click", function () { actionWithConfirm("Régénérer le certificat auto-signé ?", "/api/system/regenerate-cert"); });
  $("retryUpnp").addEventListener("click", function () { actionWithConfirm("Relancer la découverte UPnP ?", "/api/system/upnp/retry"); });
  $("startCloudflare").addEventListener("click", function () { actionWithConfirm("Démarrer Cloudflare Tunnel ?", "/api/system/cloudflare/start"); });
  $("stopCloudflare").addEventListener("click", function () { actionWithConfirm("Arrêter Cloudflare Tunnel ?", "/api/system/cloudflare/stop"); });

  (async function init() {
    const hash = (location.hash || "#general").replace("#", "");
    const valid = ["general", "devices", "users", "security", "logs"];
    await loadSettings();
    await loadStatus();
    activateTab(valid.includes(hash) ? hash : "general", false);
    loadDevices();
    loadUsers();
    if ((location.hash || "") === "#logs") loadLogs();
  })();
})();