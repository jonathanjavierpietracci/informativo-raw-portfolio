"""Tests para save_newsletter.py — archivado de newsletters."""

import sys
import os
import json
import tempfile
from unittest.mock import patch, MagicMock
from io import StringIO
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


@pytest.fixture
def temp_archive():
    """Crea un directorio temporal para archivar."""
    with tempfile.TemporaryDirectory() as tmpdir:
        old_archive = None
        import save_newsletter
        old_archive = save_newsletter.ARCHIVE_DIR
        save_newsletter.ARCHIVE_DIR = os.path.join(tmpdir, "archivo")
        yield tmpdir
        save_newsletter.ARCHIVE_DIR = old_archive


class TestSaveNewsletter:
    def test_fecha_valida(self, temp_archive):
        """Fecha YYYY-MM-DD válida."""
        import save_newsletter
        sys.stdin = StringIO("contenido del newsletter")
        try:
            with patch.object(sys, 'argv', ['save_newsletter.py', '--tipo', 'pasquin', '--fecha', '2026-06-28']):
                save_newsletter.main()
            # Verificar que se creó el archivo
            expected_path = os.path.join(temp_archive, "archivo", "pasquin", "2026-06-28-pasquin.txt")
            assert os.path.exists(expected_path)
            with open(expected_path) as f:
                assert f.read().strip() == "contenido del newsletter"
        finally:
            sys.stdin = sys.__stdin__

    def test_fecha_invalida(self, temp_archive):
        """Fecha con formato incorrecto."""
        import save_newsletter
        sys.stdin = StringIO("contenido")
        try:
            with patch.object(sys, 'argv', ['save_newsletter.py', '--tipo', 'pasquin', '--fecha', '28-06-2026']):
                with pytest.raises(SystemExit):
                    save_newsletter.main()
        finally:
            sys.stdin = sys.__stdin__

    def test_sin_stdin(self, temp_archive):
        """Sin contenido en stdin."""
        import save_newsletter
        sys.stdin = StringIO("")
        try:
            with patch.object(sys, 'argv', ['save_newsletter.py', '--tipo', 'pasquin']):
                with pytest.raises(SystemExit):
                    save_newsletter.main()
        finally:
            sys.stdin = sys.__stdin__

    def test_tipo_invalido(self, temp_archive):
        """Tipo no válido."""
        import save_newsletter
        with patch.object(sys, 'argv', ['save_newsletter.py', '--tipo', 'invalido']):
            with pytest.raises(SystemExit):
                save_newsletter.main()

    def test_tipos_validos(self, temp_archive):
        """Todos los tipos válidos deben funcionar."""
        import save_newsletter
        for tipo in ["newsletter-bip", "pasquin", "picadito"]:
            sys.stdin = StringIO(f"contenido {tipo}")
            try:
                with patch.object(sys, 'argv', ['save_newsletter.py', '--tipo', tipo, '--fecha', '2026-06-28']):
                    save_newsletter.main()
                expected_path = os.path.join(temp_archive, "archivo", tipo, f"2026-06-28-{tipo}.txt")
                assert os.path.exists(expected_path)
            finally:
                sys.stdin = sys.__stdin__

    def test_con_ids(self, temp_archive):
        """Con --ids guarda metadata."""
        import save_newsletter
        sys.stdin = StringIO("contenido con ids")
        try:
            with patch.object(sys, 'argv', [
                'save_newsletter.py', '--tipo', 'pasquin',
                '--fecha', '2026-06-28', '--ids', '[1,2,3]'
            ]):
                save_newsletter.main()
            meta_path = os.path.join(temp_archive, "archivo", "pasquin", "2026-06-28-pasquin.meta.json")
            assert os.path.exists(meta_path)
            with open(meta_path) as f:
                meta = json.load(f)
                assert meta["articulos_ids"] == [1, 2, 3]
                assert meta["tipo"] == "pasquin"
        finally:
            sys.stdin = sys.__stdin__
