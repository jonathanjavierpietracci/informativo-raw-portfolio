#!/usr/bin/env python3
"""
sources/linkedin.py
⚠️ DEPRECADO — No usado en el pipeline de scraping activo.
    Se mantiene el código y tests por referencia, pero no se instancia
    desde ningún ciclo de scraping. Evaluar si reactivar o eliminar.

Scraper de perfiles públicos de LinkedIn usando Playwright con sesión persistente.

Sigue el patrón BaseSource:
  - Implementa scrape() que devuelve artículos en formato noticia.
  - Cada experiencia laboral nueva → un artículo ("X se unió a Y como Z").
  - Usa Playwright con auth context persistente (carpeta .linkedin_auth/).
  - Detecta cambios contra profile_history en SQLite.

Config esperada (en config.py):
  LINKEDIN: {
    "profile_urls": ["https://linkedin.com/in/...", ...],
    "auth_dir": ".linkedin_auth",  # dir con cookies persistidas
  }

Primer uso:
  1. Seteá LINKEDIN_USER y LINKEDIN_PASS como variables de entorno.
  2. Ejecutá: python3 -c "from sources.linkedin import linkedin_login; linkedin_login()"
  3. Esto abre Chromium, loguea y guarda la sesión.
  4. Después de eso, scrape() usa la sesión guardada sin re-loguear.
"""

import logging
import os
import time
from datetime import datetime
from pathlib import Path

from sources.base import BaseSource, register_source
from storage.sqlite_store import SqliteStore
from config import DB_PATH

logger = logging.getLogger(__name__)

AUTH_DIR = ".linkedin_auth"
PROFILE_CACHE_TTL = 3600 * 24  # 24h entre scrapeos del mismo perfil


def _check_playwright() -> bool:
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


def linkedin_login():
    """Abre Chromium, loguea a LinkedIn y guarda la sesión para uso futuro.

    Requiere LINKEDIN_USER y LINKEDIN_PASS en el entorno.
    Solo necesario UNA VEZ (o cuando expire la sesión).
    """
    if not _check_playwright():
        print("❌ playwright no instalado. pip install playwright")
        return

    user = os.environ.get("LINKEDIN_USER")
    password = os.environ.get("LINKEDIN_PASS")
    if not user or not password:
        print("❌ Seteá LINKEDIN_USER y LINKEDIN_PASS en el entorno")
        return

    from playwright.sync_api import sync_playwright

    auth_path = Path(AUTH_DIR)
    auth_path.mkdir(exist_ok=True)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(auth_path),
            headless=False,
            viewport={"width": 1280, "height": 800},
            locale="es-AR",
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://www.linkedin.com/login", wait_until="networkidle")
        page.fill("#username", user)
        page.fill("#password", password)
        page.click("button[type=submit]")
        page.wait_for_timeout(5000)  # esperar posible verify

        input(f"✅ Logueado. Revisá si hay captcha/verify. Presioná Enter cuando esté listo...")

        context.close()
        print(f"✅ Sesión guardada en {auth_path.absolute()}")


@register_source("LINKEDIN")
class LinkedInSource(BaseSource):
    """Scraper de perfiles LinkedIn con Playwright y detección de cambios.

    Cada perfil en config['profile_urls'] se revisa periódicamente.
    Cuando un perfil tiene una nueva experiencia laboral (comparado contra
    profile_history en SQLite), se genera un artículo.

    Artículo generado:
      title: "{name} se unió a {company} como {title}"
      url: URL del perfil
      preview: "Nuevo puesto detectado via LinkedIn."
      category: "linkedin"
      author: nombre de la persona
    """

    SCRAPE_TIMEOUT = 60000
    """Timeout por página en ms. LinkedIn es lento cargando /details/experience/."""

    def __init__(self, source_key: str, config: dict):
        super().__init__(source_key, config)
        self.profile_urls = config.get("profile_urls", [])
        self.store = SqliteStore(DB_PATH)

    def _ensure_auth_context(self):
        """Retorna un context de Playwright con sesión persistente."""
        from playwright.sync_api import sync_playwright

        auth_path = Path(AUTH_DIR)
        auth_path.mkdir(exist_ok=True)

        p = sync_playwright().__enter__()
        context = p.chromium.launch_persistent_context(
            str(auth_path),
            headless=True,
            viewport={"width": 1280, "height": 800},
            locale="es-AR",
        )
        return p, context

    def _scrape_profile(self, profile_url: str) -> dict | None:
        """Scrapea un perfil individual. Retorna datos o None.

        LinkedIn rediseñó su DOM (2025+) con clases ofuscadas/hasheadas,
        así que la extracción usa evaluate() con JS directamente en vez de
        selectores CSS frágiles.

        Flujo:
          1. Navega a main profile → extrae nombre + headline.
          2. Navega a /details/experience/ → extrae experiencias vía JS.
        """
        from playwright.sync_api import TimeoutError

        p, context = self._ensure_auth_context()
        try:
            page = context.pages[0] if context.pages else context.new_page()

            # ── Paso 1: perfil principal para nombre + headline ──────────
            page.goto(profile_url, wait_until="networkidle", timeout=self.SCRAPE_TIMEOUT)
            page.wait_for_timeout(3000)

            if "login" in page.url.lower():
                logger.warning("Login wall detectado en %s", profile_url)
                return None

            name = page.title().split(" | ")[0].strip() if page.title() else None
            if not name:
                logger.warning("No se pudo extraer nombre de %s", profile_url)
                return None

            headline = ""
            try:
                hl = page.query_selector("div.text-body-medium")
                if hl:
                    headline = hl.inner_text().strip()
            except Exception:
                pass

            # ── Paso 2: sub-página de experiencia ────────────────────────
            exp_url = profile_url.rstrip("/") + "/details/experience/"
            try:
                # Usar domcontentloaded + espera manual: networkidle nunca llega
                # por conexiones persistentes de LinkedIn
                page.goto(exp_url, wait_until="domcontentloaded", timeout=self.SCRAPE_TIMEOUT)
                page.wait_for_timeout(5000)  # esperar render JS de la SPA
            except TimeoutError:
                logger.warning("Timeout en /details/experience/ de %s", profile_url)
                experiences = []
                return {
                    "name": name,
                    "headline": headline,
                    "profile_url": profile_url,
                    "experiences": experiences,
                    "scraped_at": datetime.now().isoformat(),
                }

            experiences = page.evaluate("""() => {
                const sections = document.querySelectorAll('section');
                for (const s of sections) {
                    if (!s.textContent.includes('Experiencia')) continue;
                    const links = s.querySelectorAll('a');
                    const seen = new Set();
                    const results = [];
                    for (const link of links) {
                        const ps = link.querySelectorAll('p');
                        const texts = Array.from(ps)
                            .map(p => p.textContent.trim())
                            .filter(t => t.length > 0);
                        let title = '', company = '';
                        for (const t of texts) {
                            if (/\\d/.test(t) || t.includes('·') || t.length < 2) continue;
                            if (t === 'Experiencia' || t.includes('Volver') || t.includes('contacto')) continue;
                            if (!title) { title = t; }
                            else if (!company) { company = t; break; }
                        }
                        if (title && company) {
                            const key = title + '||' + company;
                            if (!seen.has(key)) {
                                seen.add(key);
                                results.push({ title, company });
                            }
                        }
                    }
                    return results;
                }
                return [];
            }""")

            return {
                "name": name,
                "headline": headline,
                "profile_url": profile_url,
                "experiences": experiences,
                "scraped_at": datetime.now().isoformat(),
            }

        except TimeoutError:
            logger.error("Timeout scrapeando %s", profile_url)
            return None
        except Exception as e:
            logger.error("Error scrapeando %s: %s", profile_url, e)
            return None
        finally:
            context.close()
            p.stop()

    def _get_known_experiences(self, profile_url: str) -> set:
        """Recupera experiencias conocidas desde profile_history."""
        try:
            return self.store.get_known_experiences(profile_url)
        except Exception:
            return set()

    def _save_experience(self, profile_url: str, experience_key: str,
                         name: str, company: str, title: str):
        """Guarda una experiencia en profile_history."""
        try:
            self.store.save_profile_experience(
                profile_url, experience_key, name, company, title,
            )
        except Exception as e:
            logger.debug("Error guardando experience: %s", e)

    def scrape(self) -> list[dict]:
        """Scrapea todos los perfiles configurados.

        Returns:
            list[dict]: Artículos para cada experiencia NUEVA detectada.
        """
        if not _check_playwright():
            logger.error("playwright no instalado")
            return []

        if not self.profile_urls:
            logger.warning("[LINKEDIN] No hay profile_urls configurados")
            return []

        articles = []

        for profile_url in self.profile_urls:
            logger.info("[LINKEDIN] Scrapeando %s", profile_url)

            profile = self._scrape_profile(profile_url)
            if not profile:
                continue

            known = self._get_known_experiences(profile_url)
            name = profile["name"]

            for exp in profile.get("experiences", []):
                company = exp.get("company", "")
                title = exp.get("title", "")
                experience_key = f"{company}||{title}"

                if experience_key in known:
                    continue

                # Generar artículo
                news_title = f"{name} se unió a {company} como {title}" if title else f"{name} se unió a {company}"
                article = self.normalize({
                    "title": news_title,
                    "url": profile_url,
                    "preview": f"Nuevo puesto detectado via LinkedIn. {name} ahora trabaja en {company}." + (f" Como {title}." if title else ""),
                    "category": "linkedin",
                    "author": name,
                    "published_at": datetime.now().isoformat(),
                })
                articles.append(article)

                # Guardar en profile_history
                self._save_experience(profile_url, experience_key, name, company, title)
                logger.info("[LINKEDIN] Nuevo: %s", news_title)

            if not profile.get("experiences"):
                logger.info("[LINKEDIN] %s: sin experiencias detectadas", name)

        return articles
