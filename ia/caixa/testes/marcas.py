"""Marcas dos testes que só rodam na máquina da caixa (na nuvem).

No computador local não há Linux, poppler, root nem KVM: esses testes são pulados
aqui e rodam na nuvem.
"""

import os
import shutil
import sys

import pytest

_LINUX = sys.platform.startswith("linux")

requer_linux = pytest.mark.skipif(not _LINUX, reason="requer Linux")

requer_poppler = pytest.mark.skipif(
    shutil.which("pdfinfo") is None or shutil.which("pdftoppm") is None,
    reason="requer o poppler (pdfinfo e pdftoppm no PATH)")

requer_root = pytest.mark.skipif(
    not (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="requer root")

requer_kvm = pytest.mark.skipif(
    not (_LINUX and os.path.exists("/dev/kvm")),
    reason="requer /dev/kvm")
