"""Tests para config.py — configuración global, GPU detection, rutas."""

import sys
import os
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


class TestGpuDetection:
    @patch("subprocess.run")
    def test_gpu_presente(self, mock_run):
        """nvidia-smi exitoso → _HAS_GPU = True."""
        mock_run.return_value = MagicMock(returncode=0)
        # Recargar config para que corra _detect_gpu
        import importlib
        import config
        importlib.reload(config)
        assert config._HAS_GPU is True

    @patch("subprocess.run")
    def test_gpu_ausente(self, mock_run):
        """nvidia-smi falla → _HAS_GPU = False."""
        mock_run.side_effect = FileNotFoundError("nvidia-smi not found")
        import importlib
        import config
        importlib.reload(config)
        assert config._HAS_GPU is False

    @patch("subprocess.run")
    def test_gpu_timeout(self, mock_run):
        """nvidia-smi timeout → _HAS_GPU = False."""
        import subprocess
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="nvidia-smi", timeout=5)
        import importlib
        import config
        importlib.reload(config)
        assert config._HAS_GPU is False


class TestWhisperModel:
    @patch("subprocess.run")
    def test_gpu_turbo(self, mock_run):
        """Con GPU, WHISPER_MODEL = 'turbo'."""
        mock_run.return_value = MagicMock(returncode=0)
        import importlib
        import config
        importlib.reload(config)
        # Puede estar override por env var
        if "WHISPER_MODEL" not in os.environ:
            assert config.WHISPER_MODEL == "turbo"

    @patch("subprocess.run")
    def test_no_gpu_tiny(self, mock_run):
        """Sin GPU, WHISPER_MODEL = 'tiny'."""
        mock_run.side_effect = FileNotFoundError("nvidia-smi not found")
        import importlib
        import config
        importlib.reload(config)
        if "WHISPER_MODEL" not in os.environ:
            assert config.WHISPER_MODEL == "tiny"

    @patch.dict(os.environ, {"WHISPER_MODEL": "medium"}, clear=False)
    def test_env_override(self):
        """Variable de entorno WHISPER_MODEL tiene prioridad."""
        import importlib
        import config
        importlib.reload(config)
        assert config.WHISPER_MODEL == "medium"


class TestConstants:
    def test_db_path_exists(self):
        """DB_PATH apunta a un archivo .db válido."""
        import config
        assert config.DB_PATH.endswith(".db")
        assert os.path.isabs(config.DB_PATH)

    def test_user_agent_definido(self):
        import config
        assert len(config.USER_AGENT) > 10
        assert "Mozilla" in config.USER_AGENT

    def test_timeout_positivo(self):
        import config
        assert config.TIMEOUT > 0

    def test_max_workers_positivo(self):
        import config
        assert config.MAX_SCRAPE_WORKERS > 0
        assert config.MAX_SCRAPE_WORKERS <= 32

    def test_tier_frequencies(self):
        import config
        for tier, freq in config.TIER_SCRAPE_FREQUENCY.items():
            assert freq >= 1, f"{tier} debe tener frecuencia >= 1"
        assert config.TIER_SCRAPE_FREQUENCY["cables"] == 1
        assert config.TIER_SCRAPE_FREQUENCY["comunitarias"] >= 2
