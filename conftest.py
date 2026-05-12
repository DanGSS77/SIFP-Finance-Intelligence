"""pytest conftest.py — fixtures globais do SIFP."""
import sys
from pathlib import Path

# Garante que o pacote core seja importável durante os testes
sys.path.insert(0, str(Path(__file__).parent))
