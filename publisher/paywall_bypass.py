#!/usr/bin/env python3
"""
paywall_bypass.py — Cascada de técnicas para extraer contenido de sitios con paywall.

Técnicas (en orden):
  1. Bot UA spoof (Googlebot)        → cronista.com (artículo completo, ~17500 chars)
  2. Mobile UA
  3. JSON-LD / Structured Data
  4. Next.js __NEXT_DATA__
  5. AMP page extraction             → perfil.com (artículo completo, ~5400 chars)
  6. 12ft.io proxy
  7. Playwright con stealth           → disponible si las anteriores fallan

Integración:
  fetch_sources.fetch_page() llama a fetch_paywalled() como fallback cuando
  detecta indicadores de paywall en el HTML.

Uso directo:
  from paywall_bypass import fetch_paywalled
  text = fetch_paywalled("https://cronista.com/...", "CRONISTA")
"""

import json
import logging
import re
import sys

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 15
MIN_CONTENT_CHARS = 200  # mínimo de caracteres para considerar éxito

# ── UA spoof ──────────────────────────────────────────────────────────────────
BOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 9) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.6422.0 Mobile Safari/537.36"
)

# ── Playwright ────────────────────────────────────────────────────────────────
_HAS_PLAYWRIGHT = None


def _check_playwright() -> bool:
    global _HAS_PLAYWRIGHT
    if _HAS_PLAYWRIGHT is not None:
        return _HAS_PLAYWRIGHT
    try:
        import playwright  # noqa: F401
        _HAS_PLAYWRIGHT = True
    except ImportError:
        _HAS_PLAYWRIGHT = False
    return _HAS_PLAYWRIGHT


# ═══════════════════════════════════════════════════════════════════════════════
#  UTILIDADES
# ═══════════════════════════════════════════════════════════════════════════════


def _es_contenido_completo(text: str) -> bool:
    """Determina si el texto parece contenido real (no teaser/paywall)."""
    if len(text) < MIN_CONTENT_CHARS:
        return False
    # Si el texto es muy corto o tiene patrones de teaser, asumir paywall
    teaser_patterns = [
        r"para\s+seguir\s+leyendo",
        r"acceso\s+exclusivo",
        r"acceso\s+ilimitado",
        r"suscribite",
        r"suscríbete",
        r"membership",
        r"plan\s+premium",
    ]
    first_500 = text[:500].lower()
    for pat in teaser_patterns:
        if re.search(pat, first_500):
            return False
    return True


def _extraer_jsonld(html: str) -> dict | None:
    """Extrae el primer bloque JSON-LD de la página."""
    m = re.search(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
        html,
        re.DOTALL,
    )
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def _extraer_nextjs_data(html: str) -> dict | None:
    """Extrae el __NEXT_DATA__ de páginas Next.js."""
    m = re.search(
        r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        html,
        re.DOTALL,
    )
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def _html_to_text(html: str) -> str:
    """Convierte HTML a texto plano."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup.find_all(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    return re.sub(r'\s+', ' ', text).strip()


# ═══════════════════════════════════════════════════════════════════════════════
#  TÉCNICAS NIVEL 1 — Sin autenticación
# ═══════════════════════════════════════════════════════════════════════════════


def _try_bot_ua(url: str) -> str | None:
    """1. User-Agent de Googlebot.

    Muchos servidores sirven contenido completo a crawlers de Google.
    """
    try:
        resp = requests.get(
            url,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": BOT_UA},
            allow_redirects=True,
        )
        if resp.status_code != 200:
            return None
        text = _html_to_text(resp.text)
        return text if _es_contenido_completo(text) else None
    except requests.RequestException:
        return None


def _try_mobile_ua(url: str) -> str | None:
    """1b. User-Agent mobile (algunos sitios no bloquean mobile)."""
    try:
        resp = requests.get(
            url,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": MOBILE_UA},
            allow_redirects=True,
        )
        if resp.status_code != 200:
            return None
        text = _html_to_text(resp.text)
        return text if _es_contenido_completo(text) else None
    except requests.RequestException:
        return None


def _try_jsonld(url: str) -> str | None:
    """2. JSON-LD / Structured Data.

    Muchos sitios embed el articleBody completo para SEO.
    """
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        if resp.status_code != 200:
            return None
    except requests.RequestException:
        return None

    data = _extraer_jsonld(resp.text)
    if not data:
        return None

    # Buscar articleBody en el JSON-LD principal o en @graph
    for obj in [data] + data.get("@graph", []):
        body = obj.get("articleBody")
        if body and isinstance(body, str) and len(body) > MIN_CONTENT_CHARS:
            return body.strip()

    return None


def _try_nextjs_data(url: str) -> str | None:
    """3. Next.js __NEXT_DATA__.

    Cronista usa Next.js. El estado inicial de la app contiene el artículo.
    """
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        if resp.status_code != 200:
            return None
    except requests.RequestException:
        return None

    data = _extraer_nextjs_data(resp.text)
    if not data:
        return None

    # Buscar en props -> pageProps -> article -> content
    # (recorrido genérico por keys comunes)
    def _deep_search(obj, keys):
        if isinstance(obj, dict):
            for k in keys:
                if k in obj:
                    val = obj[k]
                    if isinstance(val, str) and len(val) > MIN_CONTENT_CHARS:
                        return val
                    if isinstance(val, dict):
                        result = _deep_search(val, keys)
                        if result:
                            return result
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    result = _deep_search(v, keys)
                    if result:
                        return result
        elif isinstance(obj, list):
            for item in obj:
                result = _deep_search(item, keys)
                if result:
                    return result
        return None

    content_keys = [
        "articleBody", "content", "body", "articleContent",
        "text", "description", "article_text",
    ]
    result = _deep_search(data, content_keys)
    if result:
        return result.strip()

    return None


def _try_amp(url: str) -> str | None:
    """4. AMP page extraction.

    Busca la versión AMP de la URL (suelen tener contenido completo).
    """
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        if resp.status_code != 200:
            return None
    except requests.RequestException:
        return None

    # Buscar link rel="amphtml"
    soup = BeautifulSoup(resp.text, "lxml")
    amp_link = soup.find("link", rel="amphtml")
    if amp_link and amp_link.get("href"):
        amp_url = amp_link["href"]
        try:
            amp_resp = requests.get(amp_url, timeout=REQUEST_TIMEOUT)
            if amp_resp.status_code == 200:
                text = _html_to_text(amp_resp.text)
                if _es_contenido_completo(text):
                    return text
        except requests.RequestException:
            pass

    # También probar /amp/ en la URL
    amp_url2 = re.sub(r'(https?://[^/]+)', r'\1/amp', url)
    if amp_url2 != url:
        try:
            amp_resp = requests.get(amp_url2, timeout=REQUEST_TIMEOUT)
            if amp_resp.status_code == 200:
                text = _html_to_text(amp_resp.text)
                if _es_contenido_completo(text):
                    return text
        except requests.RequestException:
            pass

    return None


def _try_12ft_proxy(url: str) -> str | None:
    """5. 12ft.io proxy — fallback universal.

    https://12ft.io/proxy?q=URL elimina paywalls de la mayoría de sitios.
    """
    proxy_url = f"https://12ft.io/proxy?q={url}"
    try:
        resp = requests.get(
            proxy_url,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": BOT_UA},
        )
        if resp.status_code != 200:
            return None
        text = _html_to_text(resp.text)
        return text if _es_contenido_completo(text) else None
    except requests.RequestException:
        return None


# ═══════════════════════════════════════════════════════════════════════════════
#  TÉCNICAS NIVEL 2 — Con browser real
# ═══════════════════════════════════════════════════════════════════════════════


def _try_playwright(url: str, source: str = "") -> str | None:
    """6. Playwright con stealth — browser real.

    Abre la URL con un navegador headless Chromium,
    espera que cargue el contenido y extrae el texto.
    Bloquea scripts de paywall (Piano.io, TinyPass, etc.).
    """
    if not _check_playwright():
        logger.debug("Playwright no disponible")
        return None

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None

    PAYWALL_URLS = [
        "*.piano.io/*",
        "*.tinypass.com/*",
        "*.poool.fr/*",
        "*.evolok.net/*",
        "*.qiota.com/*",
        "*.cxense.com/*",
        "*.blueconic.net/*",
    ]

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox"],
            )
            context = browser.new_context(
                user_agent=BOT_UA,
                viewport={"width": 1920, "height": 1080},
                locale="es-AR",
            )
            # Bloquear scripts de paywall
            context.route(
                "**/*",
                lambda route, request: (
                    route.abort()
                    if any(pw in request.url for pw in
                           ["piano.io", "tinypass.com", "poool.fr",
                            "evolok.net", "qiota.com", "cxense.com",
                            "blueconic.net"])
                    else route.continue_()
                ),
            )
            page = context.new_page()
            try:
                page.goto(url, wait_until="networkidle", timeout=30000)
            except Exception:
                page.goto(url, wait_until="load", timeout=30000)

            # Esperar contenido
            page.wait_for_timeout(3000)

            # Extraer texto del body
            text = page.inner_text("body")
            browser.close()
            if _es_contenido_completo(text):
                return text
            return None
    except Exception as e:
        logger.debug("Playwright falló: %s", e)
        return None


# ═══════════════════════════════════════════════════════════════════════════════
#  ORQUESTADOR
# ═══════════════════════════════════════════════════════════════════════════════

def fetch_paywalled(url: str, source: str = "") -> str | None:
    """Cascada de técnicas para extraer contenido de sitios con paywall.

    Prueba cada técnica en orden. Apenas una devuelve contenido, para.
    Si todas fallan, retorna None.

    Resultados conocidos:
      - cronista.com → Googlebot UA (artículo completo, ~17500 chars)
      - perfil.com   → AMP (artículo completo, ~5400 chars)

    Args:
        url: URL del artículo
        source: Nombre de la fuente (para logging)

    Returns:
        str con el texto del artículo, o None si no se pudo
    """
    tag = source or url

    # Nivel 1a: Bot UA (Googlebot)
    logger.info("[%s] Intentando bot_ua...", tag)
    text = _try_bot_ua(url)
    if text:
        logger.info("✓ bot_ua OK (%d chars)", len(text))
        return text

    # Nivel 1b: Mobile UA
    logger.info("[%s] Intentando mobile_ua...", tag)
    text = _try_mobile_ua(url)
    if text:
        logger.info("✓ mobile_ua OK (%d chars)", len(text))
        return text

    # Nivel 2: JSON-LD
    logger.info("[%s] Intentando jsonld...", tag)
    text = _try_jsonld(url)
    if text:
        logger.info("✓ jsonld OK (%d chars)", len(text))
        return text

    # Nivel 3: Next.js __NEXT_DATA__
    logger.info("[%s] Intentando nextjs_data...", tag)
    text = _try_nextjs_data(url)
    if text:
        logger.info("✓ nextjs_data OK (%d chars)", len(text))
        return text

    # Nivel 4: AMP
    logger.info("[%s] Intentando amp...", tag)
    text = _try_amp(url)
    if text:
        logger.info("✓ amp OK (%d chars)", len(text))
        return text

    # Nivel 5: 12ft.io
    logger.info("[%s] Intentando 12ft_proxy...", tag)
    text = _try_12ft_proxy(url)
    if text:
        logger.info("✓ 12ft_proxy OK (%d chars)", len(text))
        return text

    # Nivel 6: Playwright
    logger.info("[%s] Intentando playwright...", tag)
    text = _try_playwright(url, source)
    if text:
        logger.info("✓ playwright OK (%d chars)", len(text))
        return text

    logger.warning("✗ Todas las técnicas fallaron para %s", tag)
    return None


# ═══════════════════════════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if len(sys.argv) < 2:
        print("Uso: python3 paywall_bypass.py <url> [source_name]")
        sys.exit(1)

    url = sys.argv[1]
    source = sys.argv[2] if len(sys.argv) > 2 else ""
    text = fetch_paywalled(url, source)
    if text:
        print(f"\n{'='*60}")
        print(f"✅ CONTENIDO EXTRAÍDO ({len(text)} chars)")
        print(f"{'='*60}")
        print(text[:2000])
        if len(text) > 2000:
            print(f"\n... ({len(text) - 2000} chars más)")
    else:
        print(f"\n❌ No se pudo extraer contenido de {url}")
        sys.exit(1)


if __name__ == "__main__":
    main()
