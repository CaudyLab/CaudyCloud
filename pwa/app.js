/* CaudyClood PWA - application mobile de sauvegarde de photos */
(function () {
  "use strict";

  /* ------------------------------------------------------------------ */
  /* Constantes et état                                                  */
  /* ------------------------------------------------------------------ */

  const STORAGE = {
    server: "cc.serverUrl",
    urls: "cc.serverUrls",
    token: "cc.deviceToken",
    device: "cc.deviceName",
    auto: "cc.autoSync",
    theme: "cc.theme",
  };
  const DB_NAME = "caudyclood-pwa";
  const DB_VERSION = 1;
  const HISTORY_PAGE_SIZE = 30;
  const HASH_CHUNK = 4 * 1024 * 1024;
  const DEFAULT_CHUNK = 8 * 1024 * 1024;
  const THUMB_CACHE_LIMIT = 160;
  // Taille maximale (en pixels) des vignettes de la file d'envoi. Décoder une
  // photo pleine résolution par ligne de file saturait la mémoire des
  // téléphones et faisait planter l'onglet : on génère une vignette légère.
  const QUEUE_THUMB_MAX = 256;
  // Au-delà de cette taille, une vidéo n'est pas hachée sur le téléphone :
  // le serveur calcule l'empreinte à la fin (beaucoup plus rapide sur mobile).
  const CLIENT_HASH_LIMIT = 25 * 1024 * 1024;
  const CHUNK_SIZE_LOCAL = 8 * 1024 * 1024;
  const CHUNK_SIZE_REMOTE = 2 * 1024 * 1024;
  const CHUNK_SIZE_VIDEO = 2 * 1024 * 1024;
  // Sans progression pendant ce délai, on abandonne le morceau et on essaie
  // une autre adresse : une vidéo lente ne doit pas bloquer toute la file.
  const STALL_TIMEOUT = 60000;

  const state = {
    serverUrl: "",
    serverUrls: [],
    currentXhr: null,
    token: "",
    deviceName: "",
    online: navigator.onLine,
    autoSync: true,
    syncing: false,
    queue: [],
    queueThumbs: new Map(),
    history: { page: 1, pages: 0, items: [], loaded: false },
    historyQuery: "",
    historyMedia: "",
    me: null,
    thumbCache: new Map(),
    deferredPrompt: null,
    scanStream: null,
    scanTimer: null,
    detector: null,
    folderHandle: null,
    folderTimer: null,
    seenFolderFiles: null,
  };

  const $ = (id) => document.getElementById(id);

  /* ------------------------------------------------------------------ */
  /* Utilitaires                                                         */
  /* ------------------------------------------------------------------ */

  function formatBytes(bytes, decimals) {
    const n = Number(bytes || 0);
    if (!isFinite(n) || n <= 0) return "0 o";
    const units = ["o", "Ko", "Mo", "Go", "To", "Po"];
    const i = Math.min(Math.floor(Math.log(n) / Math.log(1024)), units.length - 1);
    const value = n / Math.pow(1024, i);
    return value.toFixed(i === 0 ? 0 : decimals == null ? 1 : decimals) + " " + units[i];
  }

  function formatDate(value, withTime) {
    if (!value) return "—";
    let date = value instanceof Date ? value : new Date(normalizeDateString(value));
    if (isNaN(date.getTime())) return String(value);
    const options = { day: "2-digit", month: "short", year: "numeric" };
    if (withTime !== false) {
      options.hour = "2-digit";
      options.minute = "2-digit";
    }
    try {
      return new Intl.DateTimeFormat("fr-FR", options).format(date);
    } catch (e) {
      return date.toLocaleString();
    }
  }

  function normalizeDateString(value) {
    if (typeof value !== "string") return value;
    const trimmed = value.trim();
    if (!trimmed) return trimmed;
    if (/[zZ]$|[+-]\d\d:?\d\d$/.test(trimmed)) return trimmed;
    // Sans fuseau : heure locale « murale » (ex. date EXIF de prise de vue).
    return trimmed.replace(" ", "T");
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function toast(message, type, timeout) {
    const stack = $("toasts");
    if (!stack) return;
    const el = document.createElement("div");
    el.className = "toast " + (type || "info");
    el.textContent = message;
    stack.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(6px)";
      el.style.transition = "opacity .2s, transform .2s";
      setTimeout(() => el.remove(), 220);
    }, timeout || 4200);
  }

  function isMediaFile(file) {
    if (!file) return false;
    if (file.type && (file.type.startsWith("image/") || file.type.startsWith("video/"))) return true;
    return /\.(jpe?g|png|gif|webp|bmp|tiff?|heic|heif|avif|mp4|m4v|mov|avi|mkv|webm|3gp)$/i.test(file.name || "");
  }

  function normalizeServerUrl(input) {
    let value = String(input || "").trim();
    if (!value) return "";
    if (!/^https?:\/\//i.test(value)) {
      value = "https://" + value;
    }
    try {
      const url = new URL(value);
      return url.origin;
    } catch (e) {
      return value.replace(/\/+$/, "");
    }
  }

  function isLanUrl(url) {
    const value = String(url || "");
    return /^https?:\/\/(127\.0\.0\.1|localhost|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.|\[?::1)/i.test(value)
      || /^https?:\/\/[^/:]+\.local(:\d+)?$/i.test(value);
  }

  function candidateUrls() {
    const urls = [state.serverUrl].concat(state.serverUrls);
    return urls.map(normalizeServerUrl).filter(Boolean)
      .filter((url, index, all) => all.indexOf(url) === index);
  }

  function abortCurrentUpload() {
    const xhr = state.currentXhr;
    state.currentXhr = null;
    if (xhr) {
      try { xhr.abort(); } catch (error) { /* ignore */ }
    }
  }

  /* Adresse courante et liste de secours : quand une adresse devient
     injoignable (Wi-Fi -> 4G), la suivante est essayée automatiquement. */
  function rememberServerUrl(url) {
    const value = normalizeServerUrl(url);
    if (!value) return;
    const previous = state.serverUrl;
    state.serverUrls = [value].concat(state.serverUrls.filter((entry) => entry !== value)).slice(0, 10);
    state.serverUrl = value;
    try {
      localStorage.setItem(STORAGE.server, value);
      localStorage.setItem(STORAGE.urls, JSON.stringify(state.serverUrls));
    } catch (error) {
      /* stockage indisponible */
    }
    if (previous && previous !== value) {
      const settings = $("settingsServer");
      if (settings) settings.textContent = value;
      abortCurrentUpload();
    }
  }

  function learnServerUrls(list) {
    if (!Array.isArray(list)) return;
    let changed = false;
    list.forEach((value) => {
      const url = normalizeServerUrl(value);
      if (url && state.serverUrls.indexOf(url) === -1) {
        state.serverUrls.push(url);
        changed = true;
      }
    });
    if (state.serverUrl && state.serverUrls.indexOf(state.serverUrl) === -1) {
      state.serverUrls.unshift(state.serverUrl);
      changed = true;
    }
    if (changed) {
      state.serverUrls = state.serverUrls.slice(0, 10);
      try {
        localStorage.setItem(STORAGE.urls, JSON.stringify(state.serverUrls));
      } catch (error) {
        /* ignore */
      }
    }
  }

  function preferLanUrls() {
    state.serverUrls.sort((a, b) => (isLanUrl(b) ? 1 : 0) - (isLanUrl(a) ? 1 : 0));
    // De retour sur le Wi-Fi, on reprend l'adresse locale (plus rapide) dès
    // qu'elle est connue, sans toucher au jeton ni à la session d'envoi.
    const lan = state.serverUrls.find(isLanUrl);
    if (lan && lan !== state.serverUrl) rememberServerUrl(lan);
    try {
      localStorage.setItem(STORAGE.urls, JSON.stringify(state.serverUrls));
    } catch (error) {
      /* ignore */
    }
  }

  function preferredChunkSize(item) {
    if (state.serverUrl && !isLanUrl(state.serverUrl)) return CHUNK_SIZE_REMOTE;
    if (item && ((item.type || "").startsWith("video/") || item.size >= 50 * 1024 * 1024)) {
      return CHUNK_SIZE_VIDEO;
    }
    return CHUNK_SIZE_LOCAL;
  }

  function deviceLabel() {
    return state.deviceName || state.me && state.me.name || "Appareil connecté";
  }

  /* ------------------------------------------------------------------ */
  /* SHA-256 incrémental (pur JavaScript)                                */
  /* ------------------------------------------------------------------ */

  const SHA_K = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
  ]);

  function rotr(x, n) {
    return ((x >>> n) | (x << (32 - n))) >>> 0;
  }

  function Sha256() {
    this.h = new Uint32Array([
      0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
      0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ]);
    this.buffer = new Uint8Array(64);
    this.bufferLen = 0;
    this.length = 0;
    this.w = new Uint32Array(64);
  }

  Sha256.prototype._block = function (bytes, offset) {
    const w = this.w;
    for (let i = 0; i < 16; i++) {
      const p = offset + i * 4;
      w[i] = ((bytes[p] << 24) | (bytes[p + 1] << 16) | (bytes[p + 2] << 8) | bytes[p + 3]) >>> 0;
    }
    for (let i = 16; i < 64; i++) {
      const x = w[i - 15];
      const y = w[i - 2];
      const s0 = (rotr(x, 7) ^ rotr(x, 18) ^ (x >>> 3)) >>> 0;
      const s1 = (rotr(y, 17) ^ rotr(y, 19) ^ (y >>> 10)) >>> 0;
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let a = this.h[0], b = this.h[1], c = this.h[2], d = this.h[3];
    let e = this.h[4], f = this.h[5], g = this.h[6], h = this.h[7];
    for (let i = 0; i < 64; i++) {
      const S1 = (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) >>> 0;
      const ch = ((e & f) ^ (~e & g)) >>> 0;
      const t1 = (h + S1 + ch + SHA_K[i] + w[i]) >>> 0;
      const S0 = (rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) >>> 0;
      const maj = ((a & b) ^ (a & c) ^ (b & c)) >>> 0;
      const t2 = (S0 + maj) >>> 0;
      h = g;
      g = f;
      f = e;
      e = (d + t1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (t1 + t2) >>> 0;
    }
    this.h[0] = (this.h[0] + a) >>> 0;
    this.h[1] = (this.h[1] + b) >>> 0;
    this.h[2] = (this.h[2] + c) >>> 0;
    this.h[3] = (this.h[3] + d) >>> 0;
    this.h[4] = (this.h[4] + e) >>> 0;
    this.h[5] = (this.h[5] + f) >>> 0;
    this.h[6] = (this.h[6] + g) >>> 0;
    this.h[7] = (this.h[7] + h) >>> 0;
  };

  Sha256.prototype.update = function (data) {
    if (typeof data === "string") data = new TextEncoder().encode(data);
    else if (data instanceof ArrayBuffer) data = new Uint8Array(data);
    else if (data && data.buffer instanceof ArrayBuffer && !(data instanceof Uint8Array)) {
      data = new Uint8Array(data.buffer, data.byteOffset, data.byteLength);
    }
    this.length += data.length;
    let offset = 0;
    if (this.bufferLen > 0) {
      const take = Math.min(64 - this.bufferLen, data.length);
      this.buffer.set(data.subarray(0, take), this.bufferLen);
      this.bufferLen += take;
      offset += take;
      if (this.bufferLen === 64) {
        this._block(this.buffer, 0);
        this.bufferLen = 0;
      }
    }
    while (offset + 64 <= data.length) {
      this._block(data, offset);
      offset += 64;
    }
    if (offset < data.length) {
      this.buffer.set(data.subarray(offset), 0);
      this.bufferLen = data.length - offset;
    }
    return this;
  };

  Sha256.prototype.digestHex = function () {
    const total = this.length;
    const high = Math.floor(total / 0x20000000) >>> 0;
    const low = (total * 8) >>> 0;
    const finalLen = this.bufferLen < 56 ? 64 : 128;
    const final = new Uint8Array(finalLen);
    final.set(this.buffer.subarray(0, this.bufferLen));
    final[this.bufferLen] = 0x80;
    const view = new DataView(final.buffer);
    view.setUint32(finalLen - 8, high, false);
    view.setUint32(finalLen - 4, low, false);
    for (let offset = 0; offset < finalLen; offset += 64) {
      this._block(final, offset);
    }
    let out = "";
    for (let i = 0; i < 8; i++) {
      out += this.h[i].toString(16).padStart(8, "0");
    }
    return out;
  };

  async function readBlobChunk(blob) {
    if (blob.arrayBuffer) return blob.arrayBuffer();
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error || new Error("Lecture du fichier impossible."));
      reader.readAsArrayBuffer(blob);
    });
  }

  async function hashBlob(blob, onProgress) {
    const hasher = new Sha256();
    let offset = 0;
    while (offset < blob.size) {
      const end = Math.min(offset + HASH_CHUNK, blob.size);
      const buffer = await readBlobChunk(blob.slice(offset, end));
      hasher.update(buffer);
      offset = end;
      if (onProgress) onProgress(offset / blob.size);
    }
    return hasher.digestHex();
  }

  /* ------------------------------------------------------------------ */
  /* IndexedDB                                                           */
  /* ------------------------------------------------------------------ */

  let dbPromise = null;

  function openDb() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve, reject) => {
      if (!("indexedDB" in window)) {
        reject(new Error("Stockage local indisponible dans ce navigateur."));
        return;
      }
      const request = indexedDB.open(DB_NAME, DB_VERSION);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains("queue")) {
          db.createObjectStore("queue", { keyPath: "id", autoIncrement: true });
        }
        if (!db.objectStoreNames.contains("meta")) {
          db.createObjectStore("meta", { keyPath: "key" });
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error || new Error("Ouverture du stockage impossible."));
    });
    return dbPromise;
  }

  async function idbRequest(store, mode, action) {
    const db = await openDb();
    return new Promise((resolve, reject) => {
      const transaction = db.transaction(store, mode);
      const objectStore = transaction.objectStore(store);
      let request;
      try {
        request = action(objectStore);
      } catch (error) {
        reject(error);
        return;
      }
      transaction.oncomplete = () => resolve(request ? request.result : undefined);
      transaction.onerror = () => reject(transaction.error || request.error);
      transaction.onabort = () => reject(transaction.error || new Error("Transaction annulée."));
    });
  }

  function idbPut(store, value) {
    return idbRequest(store, "readwrite", (s) => s.put(value));
  }
  function idbGetAll(store) {
    return idbRequest(store, "readonly", (s) => s.getAll());
  }
  function idbGet(store, key) {
    return idbRequest(store, "readonly", (s) => s.get(key));
  }
  function idbDelete(store, key) {
    return idbRequest(store, "readwrite", (s) => s.delete(key));
  }
  function idbClear(store) {
    return idbRequest(store, "readwrite", (s) => s.clear());
  }

  /* ------------------------------------------------------------------ */
  /* API                                                                 */
  /* ------------------------------------------------------------------ */

  class ApiError extends Error {
    constructor(message, status, data) {
      super(message);
      this.name = "ApiError";
      this.status = status || 0;
      this.data = data || null;
    }
  }

  function detailMessage(data, status) {
    const detail = data && data.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object") {
      if (typeof detail.message === "string") return detail.message;
      try {
        return JSON.stringify(detail);
      } catch (e) {
        return "Erreur " + status;
      }
    }
    if (typeof data === "string" && data.trim()) return data;
    return "Erreur " + status;
  }

  async function api(path, options) {
    options = options || {};
    const urls = candidateUrls();
    if (!urls.length) {
      throw new ApiError("Adresse du serveur non configurée.", 0, null);
    }
    let lastError = null;
    for (const base of urls) {
      const headers = Object.assign({ Accept: "application/json" }, options.headers || {});
      if (state.token) headers.Authorization = "Bearer " + state.token;
      const init = { method: options.method || "GET", headers: headers };
      if (options.body !== undefined) {
        if (options.body instanceof FormData || options.body instanceof Blob) {
          init.body = options.body;
        } else {
          headers["Content-Type"] = "application/json";
          init.body = JSON.stringify(options.body);
        }
      }
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), options.timeout || 25000);
      init.signal = controller.signal;
      let response;
      try {
        response = await fetch(base + path, init);
      } catch (error) {
        lastError = new ApiError(
          "Serveur injoignable. Vérifiez le réseau et l'adresse du serveur.",
          0,
          null
        );
        continue;
      } finally {
        clearTimeout(timer);
      }
      let data = null;
      const contentType = response.headers.get("content-type") || "";
      if (contentType.includes("application/json")) {
        try {
          data = await response.json();
        } catch (error) {
          data = null;
        }
      } else {
        try {
          data = await response.text();
        } catch (error) {
          data = null;
        }
      }
      if (!response.ok) {
        const error = new ApiError(detailMessage(data, response.status), response.status, data);
        // Une erreur serveur peut venir du tunnel : on essaie l'adresse suivante.
        if (response.status >= 500) {
          lastError = error;
          continue;
        }
        throw error;
      }
      if (base !== state.serverUrl) rememberServerUrl(base);
      return data;
    }
    throw lastError || new ApiError(
      "Serveur injoignable. Vérifiez le réseau et l'adresse du serveur.",
      0,
      null
    );
  }

  async function rawPing(serverUrl, token) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    let response;
    try {
      response = await fetch(serverUrl + "/api/device/ping", {
        headers: { Authorization: "Bearer " + token, Accept: "application/json" },
        signal: controller.signal,
      });
    } catch (error) {
      throw new ApiError(
        "Connexion impossible. Vérifiez l'adresse, le Wi-Fi et le certificat HTTPS.",
        0,
        null
      );
    } finally {
      clearTimeout(timer);
    }
    let data = null;
    try {
      data = await response.json();
    } catch (error) {
      data = null;
    }
    if (!response.ok) {
      throw new ApiError(detailMessage(data, response.status), response.status, data);
    }
    return data;
  }

  function uploadChunkOnce(base, uploadId, offset, blob, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      state.currentXhr = xhr;
      let stallTimer = null;
      let finished = false;
      const armStall = () => {
        if (stallTimer) clearTimeout(stallTimer);
        stallTimer = setTimeout(() => {
          try { xhr.abort(); } catch (error) { /* ignore */ }
        }, STALL_TIMEOUT);
      };
      const cleanup = () => {
        if (stallTimer) clearTimeout(stallTimer);
        stallTimer = null;
        if (state.currentXhr === xhr) state.currentXhr = null;
      };
      const fail = (error) => {
        cleanup();
        if (!finished) {
          finished = true;
          reject(error);
        }
      };
      xhr.open("POST", base + "/api/uploads/" + encodeURIComponent(uploadId) + "/chunk?offset=" + offset);
      xhr.setRequestHeader("Authorization", "Bearer " + state.token);
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      // Pas de délai global : sur un réseau mobile lent, un morceau peut
      // mettre plusieurs minutes. La surveillance est basée sur la progression.
      xhr.upload.onprogress = (event) => {
        if (onProgress && event.lengthComputable) onProgress(event.loaded, event.total);
        armStall();
      };
      xhr.onload = () => {
        cleanup();
        if (finished) return;
        finished = true;
        let data = null;
        try {
          data = JSON.parse(xhr.responseText);
        } catch (error) {
          data = null;
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(data || {});
        } else {
          reject(new ApiError(detailMessage(data, xhr.status), xhr.status, data));
        }
      };
      xhr.onerror = () => fail(new ApiError("Connexion interrompue pendant l'envoi.", 0, null));
      xhr.ontimeout = () => fail(new ApiError("Délai d'envoi dépassé. Réessayez.", 0, null));
      xhr.onabort = () => fail(new ApiError("Envoi annulé.", 0, null));
      try {
        xhr.send(blob);
        armStall();
      } catch (error) {
        fail(new ApiError("Envoi impossible.", 0, null));
      }
    });
  }

  async function uploadChunk(uploadId, offset, blob, onProgress) {
    let lastError = null;
    for (const base of candidateUrls()) {
      try {
        const result = await uploadChunkOnce(base, uploadId, offset, blob, onProgress);
        if (base !== state.serverUrl) rememberServerUrl(base);
        return result;
      } catch (error) {
        lastError = error;
        // Une erreur client (offset, taille, authentification) ne doit pas
        // être réessayée sur une autre adresse.
        if (error.status && error.status !== 0 && error.status < 500) throw error;
      }
    }
    throw lastError || new ApiError("Serveur injoignable pendant l'envoi.", 0, null);
  }

  /* ------------------------------------------------------------------ */
  /* Connexion et appairage                                              */
  /* ------------------------------------------------------------------ */

  function setConnection(kind, label) {
    const dot = $("connDot");
    if (dot) dot.className = "conn-dot " + kind;
    const text = $("connLabel");
    if (text) text.textContent = label;
  }

  async function checkConnection(silent) {
    if (!state.token || !state.serverUrl) return false;
    if (!silent) setConnection("busy", "Connexion…");
    try {
      await api("/api/device/ping", { timeout: 6000 });
      state.online = true;
      setConnection("online", "En ligne");
      return true;
    } catch (error) {
      state.online = false;
      setConnection("offline", "Hors ligne");
      if (!silent && error.status === 401) {
        toast("Jeton d'appareil invalide ou révoqué.", "error");
      }
      return false;
    }
  }

  async function connectWithToken(serverUrl, token, options) {
    options = options || {};
    const base = normalizeServerUrl(serverUrl);
    if (!base) throw new ApiError("Adresse du serveur requise.", 0, null);
    if (!token) throw new ApiError("Jeton d'appairage requis.", 0, null);
    const ping = await rawPing(base, token);
    rememberServerUrl(base);
    state.token = token;
    state.deviceName = ping.device || "";
    state.online = true;
    localStorage.setItem(STORAGE.token, state.token);
    localStorage.setItem(STORAGE.device, state.deviceName);
    await showApp();
    if (!options.silent) toast("Appareil connecté.", "success");
    return true;
  }

  function readPairFromLocation() {
    let token = "";
    let server = "";
    try {
      const hash = new URLSearchParams(location.hash.replace(/^#/, ""));
      token = hash.get("pair") || hash.get("token") || "";
    } catch (error) {
      token = "";
    }
    if (!token) {
      try {
        const params = new URLSearchParams(location.search);
        token = params.get("pair") || params.get("token") || "";
      } catch (error) {
        token = "";
      }
    }
    if (token) {
      server = location.origin;
      try {
        history.replaceState(null, "", location.pathname + location.search);
      } catch (error) {
        /* ignore */
      }
    }
    return { server: server, token: token };
  }

  function parsePairingText(text) {
    const value = String(text || "").trim();
    let serverUrl = "";
    let token = "";
    if (!value) return { serverUrl: serverUrl, token: token };
    try {
      const url = new URL(value);
      serverUrl = url.origin;
      const hash = new URLSearchParams(url.hash.replace(/^#/, ""));
      token = hash.get("pair") || hash.get("token") || "";
      if (!token) token = url.searchParams.get("pair") || url.searchParams.get("token") || "";
    } catch (error) {
      const match = value.match(/(?:pair|token)=([A-Za-z0-9_\-]+)/);
      if (match) token = match[1];
      else if (/^[A-Za-z0-9_\-]{16,}$/.test(value)) token = value;
    }
    if (!token) {
      const loose = value.match(/#?pair=([A-Za-z0-9_\-]+)/);
      if (loose) token = loose[1];
    }
    if (serverUrl) {
      try {
        if (new URL(serverUrl).host === location.host) serverUrl = location.origin;
      } catch (error) {
        /* ignore */
      }
    }
    return { serverUrl: serverUrl, token: token };
  }

  function showOnboarding() {
    $("onboarding").hidden = false;
    $("mainApp").hidden = true;
  }

  async function showApp() {
    $("onboarding").hidden = true;
    $("mainApp").hidden = false;
    $("headerServer").textContent = state.me && state.me.server ? state.me.server.name : "CaudyClood";
    $("headerDevice").textContent = deviceLabel();
    $("settingsServer").textContent = state.serverUrl;
    $("settingsDevice").textContent = deviceLabel();
    $("settingsToken").textContent = state.token ? state.token.slice(0, 8) + "…" : "—";
    await refreshAll();
    scheduleConnectionCheck();
  }

  function switchPane(name) {
    document.querySelectorAll(".seg-btn").forEach((button) => {
      button.classList.toggle("active", button.dataset.pane === name);
    });
    document.querySelectorAll(".pane").forEach((pane) => {
      pane.classList.toggle("active", pane.id === "pane-" + name);
    });
  }

  function showOnboardError(message) {
    const box = $("onboardError");
    if (!box) return;
    box.textContent = message || "";
    box.hidden = !message;
  }

  async function attemptConnect(serverUrl, token) {
    showOnboardError("");
    const button = $("connectBtn");
    if (button) {
      button.disabled = true;
      button.textContent = "Connexion…";
    }
    try {
      await connectWithToken(serverUrl, token, { silent: false });
      showOnboardError("");
      return true;
    } catch (error) {
      showOnboardError(error.message || "Connexion impossible.");
      return false;
    } finally {
      if (button) {
        button.disabled = false;
        button.textContent = "Tester et connecter";
      }
    }
  }

  /* ------------------------------------------------------------------ */
  /* Scan du QR code                                                     */
  /* ------------------------------------------------------------------ */

  async function startScan() {
    showOnboardError("");
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showOnboardError("La caméra n'est pas disponible. Utilisez la saisie manuelle.");
      switchPane("manual");
      return;
    }
    try {
      state.scanStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      const video = $("scanVideo");
      video.srcObject = state.scanStream;
      await video.play();
      $("scanner").classList.add("active");
      $("startScan").hidden = true;
      $("stopScan").hidden = false;
      $("scanHint").textContent = "Placez le QR code dans le cadre.";
      if ("BarcodeDetector" in window) {
        try {
          const formats = await window.BarcodeDetector.getSupportedFormats();
          if (formats.indexOf("qr_code") !== -1) {
            state.detector = new window.BarcodeDetector({ formats: ["qr_code"] });
            scanWithDetector();
            return;
          }
        } catch (error) {
          state.detector = null;
        }
      }
      scanWithJsQr();
    } catch (error) {
      stopScan();
      showOnboardError("Impossible d'activer la caméra : " + (error.message || error.name || "accès refusé"));
    }
  }

  function stopScan() {
    if (state.scanTimer) {
      clearTimeout(state.scanTimer);
      state.scanTimer = null;
    }
    if (state.scanStream) {
      state.scanStream.getTracks().forEach((track) => track.stop());
      state.scanStream = null;
    }
    state.detector = null;
    const video = $("scanVideo");
    if (video) video.srcObject = null;
    $("scanner").classList.remove("active");
    $("startScan").hidden = false;
    $("stopScan").hidden = true;
    $("scanHint").textContent = "Scannez le QR code affiché dans Paramètres → Appareils sur le serveur.";
  }

  async function scanWithDetector() {
    if (!state.scanStream || !state.detector) return;
    const video = $("scanVideo");
    if (video.readyState >= 2) {
      try {
        const codes = await state.detector.detect(video);
        if (codes && codes.length && codes[0].rawValue) {
          handleScannedText(codes[0].rawValue);
          return;
        }
      } catch (error) {
        /* ignore and retry */
      }
    }
    state.scanTimer = setTimeout(scanWithDetector, 300);
  }

  let scanCanvas = null;

  function scanWithJsQr() {
    if (!state.scanStream) return;
    if (typeof window.jsQR !== "function") {
      showOnboardError("Lecteur QR indisponible. Utilisez la saisie manuelle.");
      stopScan();
      switchPane("manual");
      return;
    }
    const video = $("scanVideo");
    if (video.readyState >= 2 && video.videoWidth) {
      if (!scanCanvas) scanCanvas = document.createElement("canvas");
      const scale = Math.min(1, 720 / Math.max(video.videoWidth, video.videoHeight));
      scanCanvas.width = Math.max(1, Math.round(video.videoWidth * scale));
      scanCanvas.height = Math.max(1, Math.round(video.videoHeight * scale));
      const context = scanCanvas.getContext("2d", { willReadFrequently: true });
      context.drawImage(video, 0, 0, scanCanvas.width, scanCanvas.height);
      const image = context.getImageData(0, 0, scanCanvas.width, scanCanvas.height);
      const code = window.jsQR(image.data, image.width, image.height, { inversionAttempts: "dontInvert" });
      if (code && code.data) {
        handleScannedText(code.data);
        return;
      }
    }
    state.scanTimer = setTimeout(scanWithJsQr, 220);
  }

  async function handleScannedText(text) {
    stopScan();
    const info = parsePairingText(text);
    if (!info.token) {
      showOnboardError("QR code non reconnu. Utilisez la saisie manuelle.");
      switchPane("manual");
      return;
    }
    switchPane("manual");
    $("deviceToken").value = info.token;
    if (info.serverUrl) $("serverUrl").value = info.serverUrl;
    await attemptConnect(info.serverUrl || location.origin, info.token);
  }

  /* ------------------------------------------------------------------ */
  /* File d'envoi                                                        */
  /* ------------------------------------------------------------------ */

  let thumbChain = Promise.resolve();
  const pendingThumbs = new Set();

  function queueThumb(item) {
    if (!item || !item.thumbBlob) return "";
    if (state.queueThumbs.has(item.id)) return state.queueThumbs.get(item.id);
    try {
      const url = URL.createObjectURL(item.thumbBlob);
      state.queueThumbs.set(item.id, url);
      return url;
    } catch (error) {
      return "";
    }
  }

  /* Sérialise la fabrication des vignettes : une seule image pleine
     résolution décodée à la fois, pour ne pas saturer la mémoire. */
  function scheduleThumbJob(job) {
    const run = thumbChain.then(job, job);
    thumbChain = run.then(() => undefined, () => undefined);
    return run;
  }

  function decodeWithImage(file) {
    return new Promise((resolve) => {
      let url = "";
      try {
        url = URL.createObjectURL(file);
      } catch (error) {
        resolve(null);
        return;
      }
      const image = new Image();
      const done = (value) => {
        try {
          URL.revokeObjectURL(url);
        } catch (error) {
          /* ignore */
        }
        resolve(value);
      };
      image.decoding = "async";
      image.onload = () => done(image.naturalWidth ? image : null);
      image.onerror = () => done(null);
      image.src = url;
    });
  }

  async function encodeThumb(file) {
    let drawable = null;
    let release = () => undefined;
    if (typeof createImageBitmap === "function") {
      try {
        drawable = await createImageBitmap(file, {
          resizeWidth: QUEUE_THUMB_MAX,
          resizeQuality: "low",
        });
      } catch (error) {
        try {
          drawable = await createImageBitmap(file);
        } catch (innerError) {
          drawable = null;
        }
      }
      if (drawable && typeof drawable.close === "function") {
        release = () => drawable.close();
      }
    }
    if (!drawable) {
      drawable = await decodeWithImage(file);
      if (!drawable) return null;
    }
    try {
      const sourceWidth = drawable.naturalWidth || drawable.width || 0;
      const sourceHeight = drawable.naturalHeight || drawable.height || 0;
      if (!sourceWidth || !sourceHeight) return null;
      const scale = Math.min(1, QUEUE_THUMB_MAX / Math.max(sourceWidth, sourceHeight));
      const width = Math.max(1, Math.round(sourceWidth * scale));
      const height = Math.max(1, Math.round(sourceHeight * scale));
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const context = canvas.getContext("2d");
      if (!context) return null;
      context.drawImage(drawable, 0, 0, width, height);
      return await new Promise((resolve) => {
        try {
          canvas.toBlob((blob) => resolve(blob || null), "image/jpeg", 0.72);
        } catch (error) {
          resolve(null);
        }
      });
    } finally {
      release();
    }
  }

  function ensureQueueThumb(item) {
    if (!item) return Promise.resolve("");
    const cached = queueThumb(item);
    if (cached) return Promise.resolve(cached);
    if (!item.blob || !item.type || !item.type.startsWith("image/")) return Promise.resolve("");
    if (pendingThumbs.has(item.id)) return Promise.resolve("");
    pendingThumbs.add(item.id);
    return scheduleThumbJob(() => encodeThumb(item.blob))
      .then((blob) => {
        pendingThumbs.delete(item.id);
        if (!blob) return "";
        item.thumbBlob = blob;
        return queueThumb(item);
      })
      .catch(() => {
        pendingThumbs.delete(item.id);
        return "";
      });
  }

  function releaseQueueThumb(id) {
    if (state.queueThumbs.has(id)) {
      try {
        URL.revokeObjectURL(state.queueThumbs.get(id));
      } catch (error) {
        /* ignore */
      }
      state.queueThumbs.delete(id);
    }
  }

  function statusLabel(item) {
    switch (item.status) {
      case "hashing":
        return "Analyse " + Math.round((item.progress || 0) * 100) + " %";
      case "uploading":
        return "Envoi " + Math.round((item.progress || 0) * 100) + " %";
      case "done":
        return "Envoyé";
      case "duplicate":
        return "Déjà présent";
      case "error":
        return "Erreur";
      case "skipped":
        return "Ignoré";
      default:
        return "En attente";
    }
  }

  function statusClass(item) {
    if (item.status === "done") return "done";
    if (item.status === "duplicate") return "duplicate";
    if (item.status === "error") return "error";
    if (item.status === "uploading" || item.status === "hashing") return "uploading";
    return "";
  }

  function appendQueueThumb(icon, url) {
    if (!icon || !url) return;
    const image = document.createElement("img");
    image.src = url;
    image.alt = "";
    image.decoding = "async";
    icon.textContent = "";
    icon.appendChild(image);
  }

  function renderQueue() {
    const list = $("queueList");
    if (!list) return;
    const items = state.queue.slice().sort((a, b) => a.id - b.id);
    if (!items.length) {
      list.innerHTML = '<div class="empty-state">Ajoutez des photos pour commencer.</div>';
      updateQueueSummary();
      return;
    }
    const fragment = document.createDocumentFragment();
    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "queue-item";
      row.dataset.id = String(item.id);

      const icon = document.createElement("div");
      icon.className = "file-icon";
      icon.textContent = item.type && item.type.startsWith("video/") ? "▶" : "▣";
      const cachedThumb = queueThumb(item);
      if (cachedThumb) {
        appendQueueThumb(icon, cachedThumb);
      } else if (item.type && item.type.startsWith("image/") && item.blob) {
        ensureQueueThumb(item).then((url) => {
          if (!url || !row.isConnected) return;
          appendQueueThumb(icon, url);
        }).catch(() => undefined);
      }

      const body = document.createElement("div");
      body.className = "file-body";
      const name = document.createElement("strong");
      name.textContent = item.name;
      const meta = document.createElement("small");
      meta.textContent = formatBytes(item.size);
      const progress = document.createElement("div");
      progress.className = "file-progress";
      const bar = document.createElement("span");
      bar.style.width = Math.round((item.progress || 0) * 100) + "%";
      progress.appendChild(bar);
      body.appendChild(name);
      body.appendChild(meta);
      body.appendChild(progress);

      const status = document.createElement("span");
      status.className = "file-state " + statusClass(item);
      status.textContent = statusLabel(item);

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "file-remove";
      remove.title = "Retirer de la file";
      remove.setAttribute("aria-label", "Retirer de la file");
      remove.textContent = "✕";
      remove.addEventListener("click", () => removeQueueItem(item.id));

      row.appendChild(icon);
      row.appendChild(body);
      row.appendChild(status);
      row.appendChild(remove);
      fragment.appendChild(row);
    });
    list.replaceChildren(fragment);
    updateQueueSummary();
    updateOverallProgress();
  }

  function updateQueueItemDom(item) {
    const row = document.querySelector('.queue-item[data-id="' + item.id + '"]');
    if (!row) return;
    const stateEl = row.querySelector(".file-state");
    if (stateEl) {
      stateEl.className = "file-state " + statusClass(item);
      stateEl.textContent = statusLabel(item);
    }
    const bar = row.querySelector(".file-progress span");
    if (bar) bar.style.width = Math.round((item.progress || 0) * 100) + "%";
  }

  function updateQueueSummary() {
    const summary = $("queueSummary");
    const sendNow = $("sendNow");
    const clearDone = $("clearDone");
    if (!summary) return;
    const pending = state.queue.filter((item) => item.status === "pending" || item.status === "hashing" || item.status === "uploading");
    const done = state.queue.filter((item) => item.status === "done" || item.status === "duplicate");
    const errors = state.queue.filter((item) => item.status === "error");
    const parts = [];
    if (pending.length) parts.push(pending.length + " en attente");
    if (errors.length) parts.push(errors.length + " en erreur");
    if (done.length) parts.push(done.length + " terminé" + (done.length > 1 ? "s" : ""));
    summary.textContent = parts.length ? parts.join(" · ") : "Aucun fichier en attente";
    if (sendNow) sendNow.disabled = !pending.length || state.syncing || !state.online;
    if (clearDone) clearDone.hidden = done.length === 0;
    updateOverallProgress();
  }

  function updateOverallProgress() {
    const wrapper = $("overallProgress");
    if (!wrapper) return;
    const active = state.queue.filter((item) => item.status === "pending" || item.status === "hashing" || item.status === "uploading");
    if (!active.length || !state.syncing) {
      wrapper.hidden = true;
      return;
    }
    wrapper.hidden = false;
    const total = active.reduce((sum, item) => sum + (item.size || 0), 0) || 1;
    const loaded = active.reduce((sum, item) => sum + (item.size || 0) * (item.progress || 0), 0);
    const percent = Math.min(100, Math.round((loaded / total) * 100));
    $("overallBar").style.width = percent + "%";
    $("overallText").textContent = percent + " %";
  }

  async function addFiles(fileList) {
    const files = Array.from(fileList || []).filter((file) => file && file.size > 0 && isMediaFile(file));
    if (!files.length) {
      toast("Aucun fichier photo ou vidéo reconnu.", "warning");
      return;
    }
    let added = 0;
    for (const file of files) {
      const duplicate = state.queue.some(
        (item) =>
          item.name === file.name &&
          item.size === file.size &&
          (item.lastModified || 0) === (file.lastModified || 0) &&
          item.status !== "error"
      );
      if (duplicate) continue;
      const item = {
        name: file.name,
        size: file.size,
        type: file.type || "",
        lastModified: file.lastModified || Date.now(),
        blob: file,
        sha256: null,
        status: "pending",
        progress: 0,
        uploadId: null,
        error: null,
        createdAt: Date.now(),
      };
      try {
        item.id = await idbPut("queue", item);
        state.queue.push(item);
        added += 1;
      } catch (error) {
        toast("Impossible d'ajouter « " + file.name + " » au stockage local.", "error");
      }
    }
    renderQueue();
    if (added) {
      toast(added + " fichier" + (added > 1 ? "s" : "") + " ajouté" + (added > 1 ? "s" : "") + " à la file.", "success");
    }
    if (state.autoSync && state.online && added) processQueue();
  }

  async function removeQueueItem(id) {
    const item = state.queue.find((entry) => entry.id === id);
    if (!item) return;
    if (item.status === "uploading" || item.status === "hashing") {
      toast("Envoi en cours : attendez la fin avant de retirer ce fichier.", "warning");
      return;
    }
    if (item.uploadId) {
      try {
        await api("/api/uploads/" + encodeURIComponent(item.uploadId), { method: "DELETE" });
      } catch (error) {
        /* ignore */
      }
    }
    try {
      await idbDelete("queue", id);
    } catch (error) {
      /* ignore */
    }
    releaseQueueThumb(id);
    state.queue = state.queue.filter((entry) => entry.id !== id);
    renderQueue();
  }

  async function clearFinished() {
    const finished = state.queue.filter((item) => item.status === "done" || item.status === "duplicate");
    for (const item of finished) {
      try {
        await idbDelete("queue", item.id);
      } catch (error) {
        /* ignore */
      }
      releaseQueueThumb(item.id);
    }
    const ids = new Set(finished.map((item) => item.id));
    state.queue = state.queue.filter((item) => !ids.has(item.id));
    renderQueue();
  }

  async function saveQueueItem(item) {
    try {
      await idbPut("queue", item);
    } catch (error) {
      /* storage may be full; keep in-memory progress */
    }
  }

  async function ensureUploadSession(item, sha) {
    if (item.uploadId) {
      try {
        const status = await api("/api/uploads/" + encodeURIComponent(item.uploadId));
        if (status && status.total_size === item.size) return status;
      } catch (error) {
        if (error.status !== 404 && error.status !== 410) throw error;
      }
      item.uploadId = null;
    }
    const init = await api("/api/uploads/init", {
      method: "POST",
      body: {
        filename: item.name,
        size: item.size,
        sha256: sha,
        mime: item.type || null,
        chunk_size: preferredChunkSize(item),
      },
    });
    if (init.duplicate) return init;
    if (!init.upload_id) throw new ApiError("Le serveur n'a pas créé de session d'envoi.", 500, init);
    item.uploadId = init.upload_id;
    item.chunkSize = init.chunk_size || DEFAULT_CHUNK;
    item.progress = 0;
    await saveQueueItem(item);
    return init;
  }

  function skipClientHash(item) {
    // Le hachage JavaScript d'une grosse vidéo peut prendre plusieurs minutes
    // sur téléphone. Le serveur vérifie l'empreinte à la finalisation et
    // détecte quand même les doublons.
    return item.size > CLIENT_HASH_LIMIT && (item.type || "").startsWith("video/");
  }

  async function processItem(item) {
    if (item.status === "done" || item.status === "duplicate") return;
    item.error = null;

    if (!item.sha256 && !skipClientHash(item)) {
      item.status = "hashing";
      item.progress = 0;
      updateQueueItemDom(item);
      try {
        item.sha256 = await hashBlob(item.blob, (ratio) => {
          item.progress = ratio;
          updateQueueItemDom(item);
        });
      } catch (error) {
        item.status = "error";
        item.error = "Lecture du fichier impossible.";
        await saveQueueItem(item);
        throw error;
      }
      await saveQueueItem(item);
    }

    const session = await ensureUploadSession(item, item.sha256);
    if (session.duplicate) {
      item.status = "duplicate";
      item.progress = 1;
      item.uploadId = null;
      item.blob = null;
      state.history.loaded = false;
      releaseQueueThumb(item.id);
      await saveQueueItem(item);
      updateQueueItemDom(item);
      return;
    }

    let offset = Number(session.received || 0);
    const total = item.size;
    const chunkSize = item.chunkSize || DEFAULT_CHUNK;
    item.status = "uploading";
    item.progress = total ? offset / total : 0;
    updateQueueItemDom(item);

    while (offset < total) {
      if (!state.online) throw new ApiError("Hors ligne.", 0, null);
      const end = Math.min(offset + chunkSize, total);
      const chunk = item.blob.slice(offset, end);
      let result;
      try {
        result = await uploadChunk(item.uploadId, offset, chunk, (loaded, chunkTotal) => {
          const ratio = chunkTotal ? loaded / chunkTotal : 0;
          item.progress = (offset + (end - offset) * ratio) / total;
          updateQueueItemDom(item);
        });
      } catch (error) {
        if (error.status === 409 && error.data && error.data.detail) {
          const detail = error.data.detail;
          if (typeof detail === "object" && typeof detail.received === "number") {
            offset = detail.received;
            item.progress = total ? offset / total : 0;
            updateQueueItemDom(item);
            continue;
          }
        }
        throw error;
      }
      offset = Number(result.received || end);
      item.progress = total ? offset / total : 1;
      updateQueueItemDom(item);
    }

    const completed = await api("/api/uploads/" + encodeURIComponent(item.uploadId) + "/complete", {
      method: "POST",
      body: { sha256: item.sha256 },
    });
    item.status = completed && completed.duplicate ? "duplicate" : "done";
    item.progress = 1;
    item.uploadId = null;
    item.photo = completed ? completed.photo : null;
    // Quand le hachage client a été ignoré (grosse vidéo), on mémorise
    // l'empreinte calculée par le serveur pour les prochains envois.
    if (completed && completed.photo && completed.photo.sha256) {
      item.sha256 = completed.photo.sha256;
    }
    item.blob = null;
    state.history.loaded = false;
    releaseQueueThumb(item.id);
    await saveQueueItem(item);
    updateQueueItemDom(item);
  }

  async function processQueue() {
    if (state.syncing) return;
    if (!state.online) {
      toast("Hors ligne : la file sera envoyée au retour du réseau.", "warning");
      return;
    }
    if (!state.token) return;
    let pending = state.queue
      .filter((item) => item.status === "pending")
      .sort((a, b) => (a.id || 0) - (b.id || 0));
    if (!pending.length) return;
    state.syncing = true;
    setConnection("busy", "Synchronisation…");
    updateQueueSummary();
    let networkFailure = false;
    try {
      // Deux passes : un fichier qui échoue (vidéo lente, changement de
      // réseau) est repoussé en fin de file pour ne pas bloquer les autres.
      for (let pass = 0; pass < 2 && pending.length; pass += 1) {
        const deferred = [];
        for (const item of pending) {
          if (!state.online) {
            networkFailure = true;
            break;
          }
          try {
            await processItem(item);
          } catch (error) {
            if (error.status === 0) {
              item.status = "pending";
              item.error = error.message;
              await saveQueueItem(item);
              const recovered = await checkConnection(true);
              if (!recovered) {
                networkFailure = true;
                break;
              }
              deferred.push(item);
            } else {
              item.status = "error";
              item.error = error.message;
              await saveQueueItem(item);
              updateQueueItemDom(item);
              if (error.status === 401 || error.status === 403) {
                networkFailure = true;
                break;
              }
            }
          }
        }
        if (networkFailure) break;
        pending = deferred;
      }
    } finally {
      state.syncing = false;
      updateQueueSummary();
      renderQueue();
      if (networkFailure) {
        setConnection("offline", "Hors ligne");
      } else {
        await checkConnection(true);
        await refreshStats();
        const activeView = document.querySelector(".view.active");
        if (activeView && activeView.id === "view-history") await loadHistory(true);
      }
    }
  }

  async function retryAllErrors() {
    state.queue.forEach((item) => {
      if (item.status === "error") {
        item.status = "pending";
        item.error = null;
        item.progress = 0;
      }
    });
    renderQueue();
    await processQueue();
  }

  /* ------------------------------------------------------------------ */
  /* Statistiques et historique                                          */
  /* ------------------------------------------------------------------ */

  function updateStorageCard() {
    const me = state.me;
    if (!me) return;
    const used = Number(me.quota_used || me.bytes_used || 0);
    const quota = me.quota_bytes == null ? null : Number(me.quota_bytes);
    const count = Number(me.photo_count || 0);
    $("uploadStat").textContent = count + " fichier" + (count > 1 ? "s" : "") + " sauvegardé" + (count > 1 ? "s" : "");
    if (quota && quota > 0) {
      const percent = Math.min(100, Math.round((used / quota) * 100));
      $("storageBar").style.width = percent + "%";
      $("storageText").textContent = formatBytes(used) + " sur " + formatBytes(quota);
      $("storagePercent").textContent = percent + " %";
    } else {
      $("storageBar").style.width = used > 0 ? "100%" : "0%";
      $("storageText").textContent = formatBytes(used) + " utilisés";
      $("storagePercent").textContent = "Sans quota";
    }
    $("settingsQuota").textContent = quota && quota > 0
      ? formatBytes(used) + " / " + formatBytes(quota)
      : formatBytes(used) + " · illimité";
  }

  async function refreshStats() {
    if (!state.token) return;
    try {
      state.me = await api("/api/device/me", { timeout: 12000 });
      const server = state.me && state.me.server;
      if (server && Array.isArray(server.endpoints)) learnServerUrls(server.endpoints);
      updateStorageCard();
      $("headerServer").textContent = state.me.server ? state.me.server.name : "CaudyClood";
      $("headerDevice").textContent = deviceLabel();
      $("settingsServer").textContent = state.serverUrl;
      $("settingsDevice").textContent = deviceLabel();
    } catch (error) {
      if (error.status === 401) {
        toast("Jeton d'appareil invalide ou révoqué.", "error");
      }
    }
  }

  async function refreshAll() {
    await Promise.allSettled([refreshStats(), loadHistory(true)]);
    setConnection(state.online ? "online" : "offline", state.online ? "En ligne" : "Hors ligne");
  }

  function thumbFor(path) {
    if (state.thumbCache.has(path)) return Promise.resolve(state.thumbCache.get(path));
    return fetch(state.serverUrl + path, {
      headers: { Authorization: "Bearer " + state.token },
    }).then((response) => {
      if (!response.ok) throw new Error("Miniature indisponible");
      return response.blob();
    }).then((blob) => {
      const url = URL.createObjectURL(blob);
      if (state.thumbCache.size >= THUMB_CACHE_LIMIT) {
        const firstKey = state.thumbCache.keys().next().value;
        try {
          URL.revokeObjectURL(state.thumbCache.get(firstKey));
        } catch (error) {
          /* ignore */
        }
        state.thumbCache.delete(firstKey);
      }
      state.thumbCache.set(path, url);
      return url;
    });
  }

  const thumbObserver = "IntersectionObserver" in window
    ? new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            thumbObserver.unobserve(entry.target);
            const image = entry.target.querySelector("img[data-thumb]");
            if (image) loadThumbInto(image);
          }
        });
      }, { rootMargin: "240px" })
    : null;

  async function loadThumbInto(image) {
    const path = image.dataset.thumb;
    if (!path || image.dataset.loaded === "1") return;
    image.dataset.loaded = "1";
    try {
      const url = await thumbFor(path);
      image.src = url;
      image.hidden = false;
      const placeholder = image.parentElement && image.parentElement.querySelector(".history-icon");
      if (placeholder) placeholder.hidden = true;
    } catch (error) {
      image.hidden = true;
      const placeholder = image.parentElement && image.parentElement.querySelector(".history-icon");
      if (placeholder) placeholder.hidden = false;
    }
  }

  function renderHistory() {
    const list = $("historyList");
    if (!list) return;
    if (!state.history.items.length) {
      list.innerHTML = '<div class="empty-state">' +
        (state.historyQuery || state.historyMedia ? "Aucun fichier ne correspond à la recherche." : "Aucune photo synchronisée pour le moment.") +
        "</div>";
      $("historyMore").hidden = true;
      return;
    }
    const fragment = document.createDocumentFragment();
    state.history.items.forEach((photo) => {
      const item = document.createElement("div");
      item.className = "history-item";
      item.tabIndex = 0;
      item.setAttribute("role", "button");
      item.setAttribute("aria-label", "Ouvrir " + (photo.original_filename || photo.filename));

      const thumb = document.createElement("div");
      thumb.className = "history-thumb";
      const icon = document.createElement("span");
      icon.className = "history-icon";
      icon.textContent = photo.is_video ? "▶" : "▣";
      const image = document.createElement("img");
      image.alt = "";
      image.hidden = true;
      if (photo.thumb_url) {
        image.dataset.thumb = photo.thumb_url;
      } else {
        icon.hidden = false;
      }
      thumb.appendChild(icon);
      thumb.appendChild(image);

      const body = document.createElement("div");
      body.className = "history-body";
      const name = document.createElement("strong");
      name.textContent = photo.original_filename || photo.filename;
      const date = document.createElement("small");
      date.textContent = formatDate(photo.taken_at || photo.uploaded_at);
      const meta = document.createElement("div");
      meta.className = "meta";
      const size = document.createElement("small");
      size.textContent = formatBytes(photo.size);
      const kind = document.createElement("small");
      kind.textContent = photo.is_video ? "Vidéo" : "Photo";
      meta.appendChild(size);
      meta.appendChild(kind);
      body.appendChild(name);
      body.appendChild(date);
      body.appendChild(meta);

      item.appendChild(thumb);
      item.appendChild(body);
      item.addEventListener("click", () => openPhoto(photo));
      item.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          openPhoto(photo);
        }
      });
      fragment.appendChild(item);
      if (photo.thumb_url && thumbObserver) thumbObserver.observe(thumb);
      else if (photo.thumb_url) loadThumbInto(image);
    });
    list.replaceChildren(fragment);
    $("historyMore").hidden = state.history.page >= state.history.pages;
  }

  async function loadHistory(reset) {
    if (!state.token) return;
    if (reset) {
      state.history.page = 1;
      state.history.items = [];
      state.history.pages = 0;
    }
    const params = new URLSearchParams();
    params.set("page", String(state.history.page));
    params.set("page_size", String(HISTORY_PAGE_SIZE));
    if (state.historyQuery) params.set("q", state.historyQuery);
    if (state.historyMedia) params.set("media", state.historyMedia);
    try {
      const data = await api("/api/device/photos?" + params.toString(), { timeout: 15000 });
      if (reset) state.history.items = data.items || [];
      else state.history.items = state.history.items.concat(data.items || []);
      state.history.pages = data.pages || 0;
      state.history.loaded = true;
      renderHistory();
    } catch (error) {
      const list = $("historyList");
      if (list) list.innerHTML = '<div class="empty-state">' + escapeHtml(error.message) + "</div>";
      if (error.status === 0) setConnection("offline", "Hors ligne");
    }
  }

  async function loadMoreHistory() {
    if (state.history.page >= state.history.pages) return;
    state.history.page += 1;
    await loadHistory(false);
  }

  /* ------------------------------------------------------------------ */
  /* Visionneuse                                                         */
  /* ------------------------------------------------------------------ */

  let lightbox = null;
  let lightboxUrl = null;

  function ensureLightbox() {
    if (lightbox) return lightbox;
    lightbox = document.createElement("div");
    lightbox.className = "lightbox";
    lightbox.hidden = true;
    lightbox.innerHTML =
      '<button class="lightbox-close" type="button" aria-label="Fermer">✕</button>' +
      '<div class="lightbox-content"></div>' +
      '<div class="lightbox-caption"></div>';
    lightbox.addEventListener("click", (event) => {
      if (event.target === lightbox) closeLightbox();
    });
    lightbox.querySelector(".lightbox-close").addEventListener("click", closeLightbox);
    document.body.appendChild(lightbox);
    return lightbox;
  }

  function closeLightbox() {
    if (!lightbox) return;
    lightbox.hidden = true;
    if (lightboxUrl) {
      try {
        URL.revokeObjectURL(lightboxUrl);
      } catch (error) {
        /* ignore */
      }
      lightboxUrl = null;
    }
    lightbox.querySelector(".lightbox-content").replaceChildren();
  }

  async function openPhoto(photo) {
    const box = ensureLightbox();
    box.hidden = false;
    const content = box.querySelector(".lightbox-content");
    const caption = box.querySelector(".lightbox-caption");
    content.innerHTML = '<div class="lightbox-loading">Chargement…</div>';
    caption.textContent = photo.original_filename || photo.filename;
    try {
      const response = await fetch(state.serverUrl + photo.file_url, {
        headers: { Authorization: "Bearer " + state.token },
      });
      if (!response.ok) throw new Error("Fichier indisponible (" + response.status + ")");
      const blob = await response.blob();
      if (lightboxUrl) {
        try {
          URL.revokeObjectURL(lightboxUrl);
        } catch (error) {
          /* ignore */
        }
      }
      lightboxUrl = URL.createObjectURL(blob);
      content.replaceChildren();
      if (photo.is_video) {
        const video = document.createElement("video");
        video.src = lightboxUrl;
        video.controls = true;
        video.autoplay = true;
        video.playsInline = true;
        content.appendChild(video);
      } else {
        const image = document.createElement("img");
        image.src = lightboxUrl;
        image.alt = photo.original_filename || photo.filename;
        content.appendChild(image);
      }
    } catch (error) {
      content.innerHTML = '<div class="lightbox-loading">' + escapeHtml(error.message) + "</div>";
    }
  }

  /* ------------------------------------------------------------------ */
  /* Réglages                                                            */
  /* ------------------------------------------------------------------ */

  function applyTheme(mode) {
    const root = document.documentElement;
    const dark = mode === "dark" || (mode === "auto" && window.matchMedia("(prefers-color-scheme: dark)").matches);
    root.dataset.theme = dark ? "dark" : "light";
    root.dataset.themeMode = mode;
    const select = $("themeSelect");
    if (select) select.value = mode;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", dark ? "#0b1220" : "#2563eb");
  }

  function setAutoSync(enabled) {
    state.autoSync = !!enabled;
    localStorage.setItem(STORAGE.auto, enabled ? "1" : "0");
    const a = $("autoSync");
    const b = $("autoSyncSettings");
    if (a) a.checked = state.autoSync;
    if (b) b.checked = state.autoSync;
    if (state.autoSync && state.online) processQueue();
  }

  function updateFolderWatchVisibility() {
    const supported = "showDirectoryPicker" in window;
    const row = $("folderWatchRow");
    if (row) row.hidden = !supported;
    if (!supported) {
      const status = $("folderWatchStatus");
      if (status) status.textContent = "Surveillance de dossier non prise en charge par ce navigateur.";
    }
  }

  function folderSeenKey(name) {
    return "folder:" + name;
  }

  async function loadSeenFolderFiles(name) {
    try {
      const record = await idbGet("meta", folderSeenKey(name));
      return new Set(record && record.value ? record.value : []);
    } catch (error) {
      return new Set();
    }
  }

  async function saveSeenFolderFiles(name, seen) {
    try {
      const values = Array.from(seen).slice(-4000);
      await idbPut("meta", { key: folderSeenKey(name), value: values });
    } catch (error) {
      /* ignore */
    }
  }

  async function chooseFolder() {
    if (!("showDirectoryPicker" in window)) {
      toast("Ce navigateur ne permet pas de surveiller un dossier.", "warning");
      return;
    }
    try {
      const handle = await window.showDirectoryPicker({ mode: "read" });
      state.folderHandle = handle;
      state.seenFolderFiles = await loadSeenFolderFiles(handle.name);
      try {
        await idbPut("meta", { key: "folderHandle", value: handle });
      } catch (error) {
        /* handle may not be serializable on some browsers */
      }
      $("folderWatchStatus").textContent = "Dossier surveillé : " + handle.name;
      await scanWatchedFolder();
      if (state.folderTimer) clearInterval(state.folderTimer);
      state.folderTimer = setInterval(scanWatchedFolder, 20000);
    } catch (error) {
      if (error && error.name === "AbortError") return;
      toast("Impossible d'ouvrir le dossier : " + (error.message || error.name), "error");
    }
  }

  async function scanWatchedFolder() {
    const handle = state.folderHandle;
    if (!handle) return;
    if (!state.seenFolderFiles) state.seenFolderFiles = await loadSeenFolderFiles(handle.name);
    const fresh = [];
    try {
      for await (const entry of handle.values()) {
        if (!entry || entry.kind !== "file") continue;
        let file;
        try {
          file = await entry.getFile();
        } catch (error) {
          continue;
        }
        if (!isMediaFile(file)) continue;
        const key = file.name + ":" + file.size + ":" + file.lastModified;
        if (state.seenFolderFiles.has(key)) continue;
        state.seenFolderFiles.add(key);
        fresh.push(file);
      }
    } catch (error) {
      $("folderWatchStatus").textContent = "Accès au dossier perdu. Choisissez-le à nouveau.";
      return;
    }
    if (fresh.length) {
      await addFiles(fresh);
      await saveSeenFolderFiles(handle.name, state.seenFolderFiles);
    }
  }

  async function disconnectDevice() {
    if (!confirm("Déconnecter cet appareil ? Les fichiers en attente seront supprimés de ce téléphone.")) return;
    stopScan();
    if (state.folderTimer) {
      clearInterval(state.folderTimer);
      state.folderTimer = null;
    }
    state.folderHandle = null;
    state.seenFolderFiles = null;
    Object.values(STORAGE).forEach((key) => {
      if (key !== STORAGE.theme) localStorage.removeItem(key);
    });
    state.token = "";
    state.serverUrl = "";
    state.serverUrls = [];
    state.deviceName = "";
    state.me = null;
    state.queue.forEach((item) => releaseQueueThumb(item.id));
    state.queue = [];
    state.queueThumbs.clear();
    state.thumbCache.forEach((url) => {
      try {
        URL.revokeObjectURL(url);
      } catch (error) {
        /* ignore */
      }
    });
    state.thumbCache.clear();
    state.history = { page: 1, pages: 0, items: [], loaded: false };
    try {
      await idbClear("queue");
      await idbDelete("meta", "folderHandle");
    } catch (error) {
      /* ignore */
    }
    renderQueue();
    $("historyList").innerHTML = '<div class="empty-state">Chargement de l\'historique…</div>';
    $("serverUrl").value = "";
    $("deviceToken").value = "";
    $("folderWatchStatus").textContent = "";
    showOnboarding();
    switchPane("scan");
    toast("Appareil déconnecté.", "success");
  }

  function updateSettingsView() {
    $("settingsServer").textContent = state.serverUrl || "—";
    const alternates = state.serverUrls.filter((url) => url !== state.serverUrl);
    const alternatesEl = $("settingsAltUrls");
    if (alternatesEl) {
      alternatesEl.textContent = alternates.length
        ? alternates.join(" · ")
        : "Aucune adresse de secours détectée";
    }
    $("settingsDevice").textContent = deviceLabel();
    $("settingsToken").textContent = state.token ? state.token.slice(0, 8) + "…" : "—";
    $("autoSync").checked = state.autoSync;
    $("autoSyncSettings").checked = state.autoSync;
    $("appVersion").textContent = "1.0.0";
    const theme = localStorage.getItem(STORAGE.theme) || "auto";
    $("themeSelect").value = theme;
  }

  /* ------------------------------------------------------------------ */
  /* Navigation et événements                                            */
  /* ------------------------------------------------------------------ */

  function switchView(name) {
    document.querySelectorAll(".view").forEach((view) => {
      view.classList.toggle("active", view.id === "view-" + name);
    });
    document.querySelectorAll(".tab").forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.view === name);
    });
    if (name === "history" && !state.history.loaded) loadHistory(true);
    if (name === "settings") updateSettingsView();
  }

  function scheduleConnectionCheck() {
    if (scheduleConnectionCheck.timer) clearInterval(scheduleConnectionCheck.timer);
    scheduleConnectionCheck.timer = setInterval(() => {
      if (!state.token) return;
      checkConnection(true);
    }, 45000);
  }

  function bindEvents() {
    document.querySelectorAll(".seg-btn").forEach((button) => {
      button.addEventListener("click", () => switchPane(button.dataset.pane));
    });
    document.querySelectorAll("[data-switch-manual]").forEach((button) => {
      button.addEventListener("click", () => switchPane("manual"));
    });
    document.querySelectorAll("[data-switch-scan]").forEach((button) => {
      button.addEventListener("click", () => switchPane("scan"));
    });
    document.querySelectorAll(".tab").forEach((tab) => {
      tab.addEventListener("click", () => switchView(tab.dataset.view));
    });

    $("startScan").addEventListener("click", startScan);
    $("stopScan").addEventListener("click", stopScan);

    $("pane-manual").addEventListener("submit", async (event) => {
      event.preventDefault();
      const server = normalizeServerUrl($("serverUrl").value);
      const token = $("deviceToken").value.trim();
      if (!server) {
        showOnboardError("Saisissez l'adresse du serveur.");
        return;
      }
      if (!token) {
        showOnboardError("Saisissez le jeton d'appairage.");
        return;
      }
      await attemptConnect(server, token);
    });

    $("pickFiles").addEventListener("click", () => $("fileInput").click());
    $("fileInput").addEventListener("change", async (event) => {
      await addFiles(event.target.files);
      event.target.value = "";
    });

    const dropZone = $("dropZone");
    ["dragenter", "dragover"].forEach((name) => {
      dropZone.addEventListener(name, (event) => {
        event.preventDefault();
        dropZone.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((name) => {
      dropZone.addEventListener(name, (event) => {
        event.preventDefault();
        dropZone.classList.remove("dragover");
      });
    });
    dropZone.addEventListener("drop", async (event) => {
      if (event.dataTransfer && event.dataTransfer.files) {
        await addFiles(event.dataTransfer.files);
      }
    });

    $("sendNow").addEventListener("click", async () => {
      if (!state.online) {
        const ok = await checkConnection(false);
        if (!ok) return;
      }
      const hasErrors = state.queue.some((item) => item.status === "error");
      if (hasErrors) await retryAllErrors();
      else await processQueue();
    });
    $("clearDone").addEventListener("click", clearFinished);
    $("autoSync").addEventListener("change", (event) => setAutoSync(event.target.checked));
    $("autoSyncSettings").addEventListener("change", (event) => setAutoSync(event.target.checked));
    $("refreshStats").addEventListener("click", async () => {
      await refreshStats();
      toast("Statistiques actualisées.", "success");
    });
    $("refreshHistory").addEventListener("click", () => loadHistory(true));
    $("historyMore").addEventListener("click", loadMoreHistory);
    $("testConnection").addEventListener("click", async () => {
      const ok = await checkConnection(false);
      toast(ok ? "Connexion au serveur réussie." : "Connexion impossible.", ok ? "success" : "error");
      if (ok) await refreshStats();
    });
    $("syncNow").addEventListener("click", async () => {
      switchView("upload");
      const hasErrors = state.queue.some((item) => item.status === "error");
      if (hasErrors) await retryAllErrors();
      else await processQueue();
      if (!state.queue.length) toast("Aucun fichier en attente.", "warning");
    });
    $("disconnect").addEventListener("click", disconnectDevice);
    $("chooseFolder").addEventListener("click", chooseFolder);

    let historyTimer = null;
    $("historySearch").addEventListener("input", (event) => {
      clearTimeout(historyTimer);
      historyTimer = setTimeout(() => {
        state.historyQuery = event.target.value.trim();
        loadHistory(true);
      }, 320);
    });
    $("historyMedia").addEventListener("change", (event) => {
      state.historyMedia = event.target.value;
      loadHistory(true);
    });

    $("themeSelect").addEventListener("change", (event) => {
      localStorage.setItem(STORAGE.theme, event.target.value);
      applyTheme(event.target.value);
    });

    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if ((localStorage.getItem(STORAGE.theme) || "auto") === "auto") applyTheme("auto");
    });

    window.addEventListener("online", async () => {
      state.online = true;
      preferLanUrls();
      const ok = await checkConnection(true);
      setConnection(ok ? "online" : "offline", ok ? "En ligne" : "Hors ligne");
      if (ok && state.autoSync) await processQueue();
    });
    window.addEventListener("offline", () => {
      state.online = false;
      abortCurrentUpload();
      setConnection("offline", "Hors ligne");
    });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible" && state.token) {
        checkConnection(true).then((ok) => {
          if (ok && state.autoSync) processQueue();
        });
      }
    });

    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      state.deferredPrompt = event;
      $("installApp").hidden = false;
      $("installBanner").hidden = false;
    });
    $("installApp").addEventListener("click", promptInstall);
    $("installBannerBtn").addEventListener("click", promptInstall);
    $("installBannerClose").addEventListener("click", () => {
      $("installBanner").hidden = true;
    });
    window.addEventListener("appinstalled", () => {
      state.deferredPrompt = null;
      $("installApp").hidden = true;
      $("installBanner").hidden = true;
      toast("CaudyClood installé sur cet appareil.", "success");
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && lightbox && !lightbox.hidden) closeLightbox();
    });
  }

  async function promptInstall() {
    if (!state.deferredPrompt) {
      toast("Utilisez le menu du navigateur : « Installer l'application ».", "warning");
      return;
    }
    state.deferredPrompt.prompt();
    try {
      await state.deferredPrompt.userChoice;
    } catch (error) {
      /* ignore */
    }
    state.deferredPrompt = null;
    $("installApp").hidden = true;
    $("installBanner").hidden = true;
  }

  /* ------------------------------------------------------------------ */
  /* Démarrage                                                           */
  /* ------------------------------------------------------------------ */

  async function restoreQueue() {
    try {
      const items = await idbGetAll("queue");
      state.queue = (items || [])
        .filter((item) => item && item.id != null)
        .map((item) => {
          if (item.status === "hashing" || item.status === "uploading") {
            item.status = "pending";
            item.progress = 0;
          }
          return item;
        });
      renderQueue();
    } catch (error) {
      toast("Le stockage local est indisponible : la file hors ligne est désactivée.", "warning");
    }
  }

  async function registerServiceWorker() {
    if (!("serviceWorker" in navigator)) return;
    try {
      await navigator.serviceWorker.register("./sw.js", { scope: "./" });
    } catch (error) {
      /* service worker unavailable (HTTP or unsupported) */
    }
  }

  async function connectFromPairing(paired) {
    state.serverUrl = paired.server || location.origin;
    state.token = paired.token;
    $("serverUrl").value = state.serverUrl;
    $("deviceToken").value = paired.token;
    const ok = await attemptConnect(state.serverUrl, paired.token);
    if (!ok) switchPane("manual");
    return ok;
  }

  async function init() {
    state.autoSync = (localStorage.getItem(STORAGE.auto) || "1") !== "0";
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE.urls) || "[]");
      if (Array.isArray(saved)) {
        state.serverUrls = saved.map(normalizeServerUrl).filter(Boolean);
      }
    } catch (error) {
      state.serverUrls = [];
    }
    applyTheme(localStorage.getItem(STORAGE.theme) || "auto");
    updateFolderWatchVisibility();
    bindEvents();
    await restoreQueue();
    registerServiceWorker();

    const paired = readPairFromLocation();
    const storedServer = localStorage.getItem(STORAGE.server) || "";
    const storedToken = localStorage.getItem(STORAGE.token) || "";
    const storedDevice = localStorage.getItem(STORAGE.device) || "";

    if (paired.token) {
      await connectFromPairing(paired);
      return;
    }

    if (storedServer && storedToken) {
      rememberServerUrl(storedServer);
      state.token = storedToken;
      state.deviceName = storedDevice;
      await showApp();
      const ok = await checkConnection(true);
      if (!ok) {
        setConnection("offline", "Hors ligne");
      } else if (state.autoSync) {
        processQueue();
      }
      return;
    }

    showOnboarding();
    switchPane("scan");
  }

  // Un lien d'appairage collé dans un onglet déjà ouvert ne recharge pas la page :
  // on écoute donc aussi les changements de fragment.
  window.addEventListener("hashchange", async () => {
    const paired = readPairFromLocation();
    if (paired.token) await connectFromPairing(paired);
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
