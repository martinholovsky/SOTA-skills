"""Known-bad for the ruff gate. Each line carries the rule CI requires ruff to report; never imported."""
import subprocess


def run(cmd):
    subprocess.run(cmd, shell=True)      # S602
    return undefined_name                # F821


def later():
    return [lambda: i for i in range(3)]  # B023
