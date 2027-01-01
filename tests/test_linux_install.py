import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.skipif(sys.platform != "linux" or getattr(os, "geteuid", lambda: 0)() == 0,
                    reason="requires an unprivileged Linux user")
def test_linux_install_offline():
    subprocess.run(["bash", str(Path(__file__).with_name("linux_install.sh"))],
                   check=True, timeout=45)
