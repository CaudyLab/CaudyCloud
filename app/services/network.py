"""Réseau : certificat auto-signé, UPnP et Cloudflare Tunnel."""

import datetime
import ipaddress
import logging
import os
import re
import shutil
import socket
import ssl
import subprocess
import threading
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from ..config import CERT_DIR, CONFIG

logger = logging.getLogger("caudyclood.network")

# ---------------------------------------------------------------------------
# Réseau local
# ---------------------------------------------------------------------------


def get_local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(1)
        try:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
        finally:
            sock.close()
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"


def get_hostname() -> str:
    try:
        return socket.gethostname()
    except OSError:
        return "caudyclood"


def _url_origin(value: str) -> str:
    """Retourne l'origine (scheme + host) d'une URL, sans chemin."""
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return value.rstrip("/")


def _internet_endpoints() -> list[str]:
    """Bases URL joignables depuis Internet (tunnel Cloudflare, UPnP)."""
    endpoints: list[str] = []
    cf_host = (CONFIG.get("cloudflare_hostname") or "").strip()
    if cf_host:
        endpoints.append("https://" + cf_host)
    status = cloudflare_status()
    tunnel = (status.get("url") or "").strip()
    if tunnel:
        endpoints.append(_url_origin(tunnel))
    upnp = upnp_status()
    external_ip = (upnp.get("external_ip") or "").strip()
    external_port = upnp.get("external_port")
    if upnp.get("mapped") and external_ip and external_port:
        scheme = "https" if CONFIG.get("https_enabled", True) else "http"
        endpoints.append(f"{scheme}://{external_ip}:{int(external_port)}")
    return list(dict.fromkeys(endpoints))


def api_base_urls() -> list[str]:
    """URLs candidates pour un client, réseau local puis Internet.

    La PWA mémorise cette liste et essaie la suivante quand l'adresse
    courante devient injoignable (passage du Wi-Fi au réseau mobile, par
    exemple). Les doublons sont supprimés en conservant l'ordre.
    """
    port = int(CONFIG.get("port", 8443))
    scheme = "https" if CONFIG.get("https_enabled", True) else "http"
    urls = [
        f"{scheme}://{get_local_ip()}:{port}",
        f"{scheme}://{get_hostname()}:{port}",
    ]
    urls.extend(_internet_endpoints())
    return list(dict.fromkeys(urls))


def server_urls() -> dict:
    port = int(CONFIG.get("port", 8443))
    scheme = "https" if CONFIG.get("https_enabled", True) else "http"
    local_ip = get_local_ip()
    hostname = get_hostname()
    cf_host = (CONFIG.get("cloudflare_hostname") or "").strip()
    urls = {
        "local": f"{scheme}://127.0.0.1:{port}",
        "lan": f"{scheme}://{local_ip}:{port}",
        "hostname": f"{scheme}://{hostname}:{port}",
        "pwa": f"{scheme}://{local_ip}:{port}/pwa/",
    }
    remote = _internet_endpoints()
    if cf_host:
        urls["public"] = f"https://{cf_host}/pwa/"
    elif remote:
        urls["public"] = remote[0] + "/pwa/"
    tunnel = (cloudflare_status().get("url") or "").strip()
    if tunnel:
        urls["tunnel"] = _url_origin(tunnel)
        urls["tunnel_pwa"] = urls["tunnel"] + "/pwa/"
    upnp = upnp_status()
    if upnp.get("mapped") and upnp.get("external_ip") and upnp.get("external_port"):
        urls["wan"] = f"{scheme}://{upnp['external_ip']}:{int(upnp['external_port'])}"
        urls["wan_pwa"] = urls["wan"] + "/pwa/"
    urls["endpoints"] = api_base_urls()
    return urls


# ---------------------------------------------------------------------------
# Certificat auto-signé
# ---------------------------------------------------------------------------


def generate_self_signed_cert(force: bool = False) -> tuple[str, str]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    CERT_DIR.mkdir(parents=True, exist_ok=True)
    cert_path = CERT_DIR / "server.crt"
    key_path = CERT_DIR / "server.key"

    if not force and cert_path.exists() and key_path.exists():
        try:
            info = cert_info(str(cert_path))
            if info.get("not_after") and info["not_after"] > datetime.datetime.now(datetime.timezone.utc):
                return str(cert_path), str(key_path)
        except Exception:
            pass

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "FR"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "CaudyClood"),
        x509.NameAttribute(NameOID.COMMON_NAME, "CaudyClood Server"),
    ])

    san_entries = [
        x509.DNSName("localhost"),
        x509.DNSName(get_hostname()),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
        x509.IPAddress(ipaddress.ip_address("::1")),
    ]
    try:
        san_entries.append(x509.IPAddress(ipaddress.ip_address(get_local_ip())))
    except ValueError:
        pass
    try:
        fqdn = socket.getfqdn()
        if fqdn and fqdn != get_hostname():
            san_entries.append(x509.DNSName(fqdn))
    except OSError:
        pass

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )

    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    logger.info("Certificat auto-signé généré : %s", cert_path)
    return str(cert_path), str(key_path)


def cert_info(cert_path: str | None = None) -> dict:
    from cryptography import x509
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import hashes

    path = cert_path or str(CERT_DIR / "server.crt")
    if not Path(path).exists():
        return {"exists": False}
    try:
        data = Path(path).read_bytes()
        cert = x509.load_pem_x509_certificate(data, default_backend())
        return {
            "exists": True,
            "path": path,
            "subject": cert.subject.rfc4514_string(),
            "issuer": cert.issuer.rfc4514_string(),
            "not_before": cert.not_valid_before_utc,
            "not_after": cert.not_valid_after_utc,
            "self_signed": cert.issuer == cert.subject,
            "sha256": cert.fingerprint(hashes.SHA256()).hex(),
        }
    except Exception as exc:
        return {"exists": True, "path": path, "error": str(exc)}


# ---------------------------------------------------------------------------
# UPnP (IGD) - implémentation sans dépendance externe
# ---------------------------------------------------------------------------

_upnp_lock = threading.Lock()
_upnp_status = {
    "available": False,
    "mapped": False,
    "external_ip": None,
    "external_port": None,
    "internal_port": None,
    "error": None,
    "control_url": None,
    "service_type": None,
}
_upnp_thread: threading.Thread | None = None


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _ssdp_discover(timeout: float = 3.0) -> list[str]:
    message = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 2\r\n"
        "ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n"
        "\r\n"
    ).encode("ascii")
    locations: list[str] = []
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.settimeout(timeout)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        for _ in range(2):
            try:
                sock.sendto(message, ("239.255.255.250", 1900))
            except OSError:
                break
        while True:
            try:
                data, _addr = sock.recvfrom(65535)
            except socket.timeout:
                break
            text = data.decode("utf-8", "ignore")
            for line in text.splitlines():
                if line.lower().startswith("location:"):
                    loc = line.split(":", 1)[1].strip()
                    if loc and loc not in locations:
                        locations.append(loc)
    finally:
        sock.close()
    return locations


def _find_wan_service(description_url: str) -> dict | None:
    try:
        with urllib.request.urlopen(description_url, timeout=4) as response:
            xml_data = response.read()
        root = ET.fromstring(xml_data)
    except Exception:
        return None
    base = description_url
    for elem in root.iter():
        if _local_name(elem.tag) != "service":
            continue
        fields = {_local_name(child.tag): (child.text or "").strip() for child in elem}
        service_type = fields.get("serviceType", "")
        if "WANIPConnection" in service_type or "WANPPPConnection" in service_type:
            control = urllib.parse.urljoin(base, fields.get("controlURL", ""))
            return {
                "service_type": service_type,
                "control_url": control,
                "description_url": description_url,
            }
    return None


def _soap_call(control_url: str, service_type: str, action: str, args: dict) -> str:
    body_args = "".join(f"<{key}>{value}</{key}>" for key, value in args.items())
    envelope = (
        '<?xml version="1.0"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        f"<s:Body><u:{action} xmlns:u=\"{service_type}\">{body_args}</u:{action}></s:Body>"
        "</s:Envelope>"
    ).encode("utf-8")
    request = urllib.request.Request(
        control_url,
        data=envelope,
        headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPAction": f'"{service_type}#{action}"',
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.read().decode("utf-8", "ignore")


def _upnp_worker(port: int, external_port: int) -> None:
    global _upnp_status
    try:
        locations = _ssdp_discover()
        if not locations:
            raise RuntimeError("Aucune passerelle UPnP détectée sur le réseau.")
        service = None
        for location in locations:
            service = _find_wan_service(location)
            if service:
                break
        if not service:
            raise RuntimeError("La passerelle UPnP ne propose pas WANIPConnection.")
        local_ip = get_local_ip()
        ext_port = external_port or port
        args = {
            "NewRemoteHost": "",
            "NewExternalPort": str(ext_port),
            "NewProtocol": "TCP",
            "NewInternalPort": str(port),
            "NewInternalClient": local_ip,
            "NewEnabled": "1",
            "NewPortMappingDescription": "CaudyClood",
            "NewLeaseDuration": "0",
        }
        _soap_call(service["control_url"], service["service_type"], "AddPortMapping", args)
        external_ip = None
        try:
            xml_text = _soap_call(
                service["control_url"], service["service_type"], "GetExternalIPAddress", {}
            )
            match = re.search(r"<NewExternalIPAddress>([^<]+)</NewExternalIPAddress>", xml_text)
            if match:
                external_ip = match.group(1).strip()
        except Exception:
            pass
        with _upnp_lock:
            _upnp_status = {
                "available": True,
                "mapped": True,
                "external_ip": external_ip,
                "external_port": ext_port,
                "internal_port": port,
                "error": None,
                "control_url": service["control_url"],
                "service_type": service["service_type"],
            }
        logger.info("UPnP : port %s -> %s:%s (%s)", ext_port, local_ip, port, external_ip or "IP inconnue")
    except Exception as exc:
        with _upnp_lock:
            _upnp_status = {
                **_upnp_status,
                "available": False,
                "mapped": False,
                "error": str(exc),
            }
        logger.warning("UPnP indisponible : %s", exc)


def start_upnp(port: int | None = None, external_port: int | None = None) -> None:
    global _upnp_thread
    if not CONFIG.get("upnp_enabled", True):
        return
    if _upnp_thread and _upnp_thread.is_alive():
        return
    p = int(port or CONFIG.get("port", 8443))
    ext = int(external_port if external_port is not None else CONFIG.get("upnp_external_port", 0))
    _upnp_thread = threading.Thread(target=_upnp_worker, args=(p, ext), daemon=True, name="upnp")
    _upnp_thread.start()


def stop_upnp() -> None:
    with _upnp_lock:
        control = _upnp_status.get("control_url")
        service = _upnp_status.get("service_type")
        ext_port = _upnp_status.get("external_port")
        mapped = _upnp_status.get("mapped")
    if mapped and control and service and ext_port:
        try:
            _soap_call(
                control,
                service,
                "DeletePortMapping",
                {"NewRemoteHost": "", "NewExternalPort": str(ext_port), "NewProtocol": "TCP"},
            )
        except Exception:
            pass
    with _upnp_lock:
        _upnp_status["mapped"] = False


def upnp_status() -> dict:
    with _upnp_lock:
        return dict(_upnp_status)


# ---------------------------------------------------------------------------
# Cloudflare Tunnel
# ---------------------------------------------------------------------------

_cf_lock = threading.Lock()
_cf_process: subprocess.Popen | None = None
_cf_reader: threading.Thread | None = None
_cf_watchdog: threading.Thread | None = None
_cf_stop_event = threading.Event()
_cf_port = 8443
_cf_status = {
    "enabled": False,
    "running": False,
    "url": None,
    "error": None,
    "binary": None,
    "hostname": None,
    "restarts": 0,
}


def find_cloudflared() -> str | None:
    """Retourne le chemin de cloudflared, même hors du PATH du processus.

    L'installateur MSI ajoute cloudflared au PATH de la machine ; un processus
    déjà lancé (l'application) ne voit pas cette modification. On cherche donc
    aussi dans les emplacements d'installation habituels.
    """
    binary = shutil.which("cloudflared")
    if binary:
        return binary
    candidates = []
    if os.name == "nt":
        for env_name, fallback in (
            ("ProgramFiles", r"C:\Program Files"),
            ("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        ):
            base = os.environ.get(env_name, fallback)
            if base:
                candidates.append(Path(base) / "cloudflared" / "cloudflared.exe")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates.append(Path(local) / "Microsoft" / "WinGet" / "Links" / "cloudflared.exe")
    candidates.extend([
        Path.home() / "cloudflared",
        Path.home() / ".local" / "bin" / "cloudflared",
        Path("/usr/local/bin/cloudflared"),
        Path("/usr/bin/cloudflared"),
    ])
    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return None


def _cf_reader_worker(process: subprocess.Popen) -> None:
    global _cf_status
    url_pattern = re.compile(r"https://[a-zA-Z0-9.-]+trycloudflare\.com")
    try:
        assert process.stdout is not None
        for line in process.stdout:
            text = line.strip()
            if text:
                logger.info("cloudflared: %s", text)
            match = url_pattern.search(text)
            if match:
                with _cf_lock:
                    _cf_status["url"] = match.group(0)
    except Exception:
        pass
    finally:
        code = process.poll()
        with _cf_lock:
            # Un nouveau processus peut déjà avoir été lancé par le chien de
            # garde : ne pas écraser son URL avec un état périmé.
            if _cf_process is None or _cf_process is process:
                _cf_status["running"] = False
                _cf_status["url"] = None
                if code not in (0, None):
                    _cf_status["error"] = f"cloudflared s'est arrêté (code {code})."


def _cf_watchdog_worker() -> None:
    """Relance cloudflared automatiquement si le processus enfant meurt."""
    global _cf_status
    while not _cf_stop_event.wait(10):
        if not CONFIG.get("cloudflare_enabled", False):
            return
        with _cf_lock:
            process = _cf_process
        if process is not None and process.poll() is None:
            continue
        logger.warning("Cloudflare Tunnel interrompu : relance automatique…")
        with _cf_lock:
            _cf_status["url"] = None
            _cf_status["error"] = None
            _cf_status["restarts"] = int(_cf_status.get("restarts") or 0) + 1
        _launch_cloudflare()


def start_cloudflare(port: int | None = None) -> None:
    """Démarre le tunnel et son chien de garde (relance automatique)."""
    global _cf_port, _cf_watchdog
    if not CONFIG.get("cloudflare_enabled", False):
        return
    _cf_port = int(port or CONFIG.get("port", 8443))
    stop_cloudflare()
    _cf_stop_event.clear()
    binary = find_cloudflared()
    with _cf_lock:
        _cf_status = {
            "enabled": True,
            "running": False,
            "url": None,
            "error": None,
            "binary": binary,
            "hostname": CONFIG.get("cloudflare_hostname") or None,
            "restarts": 0,
        }
    _launch_cloudflare()
    if _cf_watchdog is None or not _cf_watchdog.is_alive():
        _cf_watchdog = threading.Thread(
            target=_cf_watchdog_worker, daemon=True, name="cloudflared-watchdog"
        )
        _cf_watchdog.start()


def _launch_cloudflare() -> None:
    """Lance un processus cloudflared (utilisé aussi par le chien de garde)."""
    global _cf_process, _cf_reader, _cf_status
    if not CONFIG.get("cloudflare_enabled", False):
        return
    binary = find_cloudflared()
    with _cf_lock:
        _cf_status["enabled"] = True
        _cf_status["binary"] = binary
        _cf_status["hostname"] = CONFIG.get("cloudflare_hostname") or None
    if not binary:
        with _cf_lock:
            _cf_status["error"] = "cloudflared introuvable. Installez-le et ajoutez-le au PATH."
        logger.warning("Cloudflare Tunnel : cloudflared introuvable.")
        return

    token = (CONFIG.get("cloudflare_token") or "").strip()
    p = int(_cf_port or CONFIG.get("port", 8443))
    if token:
        args = [binary, "tunnel", "--no-autoupdate", "run"]
        env = dict(os.environ)
        env["TUNNEL_TOKEN"] = token
    else:
        # Tunnel rapide : le serveur local peut être en HTTPS avec un certificat
        # auto-signé. Il faut donc viser l'origine HTTPS et ignorer la vérification
        # du certificat, sinon cloudflared parle HTTP à un port TLS.
        scheme = "https" if CONFIG.get("https_enabled", True) else "http"
        args = [
            binary, "tunnel", "--no-autoupdate", "--url",
            f"{scheme}://127.0.0.1:{p}",
        ]
        if scheme == "https":
            args.append("--no-tls-verify")
        env = dict(os.environ)
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        process = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=flags,
        )
    except Exception as exc:
        with _cf_lock:
            _cf_status["error"] = str(exc)
        return
    _cf_process = process
    hostname = (CONFIG.get("cloudflare_hostname") or "").strip()
    with _cf_lock:
        _cf_status["running"] = True
        _cf_status["error"] = None
        # Un tunnel nommé n'affiche pas d'URL publique dans ses journaux :
        # elle est connue à l'avance (nom d'hôte configuré).
        if token and hostname:
            _cf_status["url"] = "https://" + hostname
    _cf_reader = threading.Thread(target=_cf_reader_worker, args=(process,), daemon=True, name="cloudflared")
    _cf_reader.start()
    logger.info("Cloudflare Tunnel démarré (pid %s)", process.pid)


def stop_cloudflare() -> None:
    """Arrête le tunnel et son chien de garde (arrêt définitif)."""
    global _cf_process, _cf_status, _cf_watchdog
    _cf_stop_event.set()
    watchdog = _cf_watchdog
    if watchdog and watchdog.is_alive() and watchdog is not threading.current_thread():
        watchdog.join(timeout=2)
    _cf_watchdog = None
    process = _cf_process
    _cf_process = None
    if process and process.poll() is None:
        try:
            process.terminate()
            process.wait(timeout=5)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass
    with _cf_lock:
        _cf_status["running"] = False
        _cf_status["url"] = None


def cloudflare_status() -> dict:
    with _cf_lock:
        status = dict(_cf_status)
    if _cf_process is not None:
        status["running"] = _cf_process.poll() is None
    return status


# ---------------------------------------------------------------------------
# SSL
# ---------------------------------------------------------------------------


def ssl_context_for_test(cert_path: str, key_path: str) -> ssl.SSLContext:
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(cert_path, key_path)
    return ctx