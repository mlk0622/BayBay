"""Chargement securise de la configuration SSH depuis .env (authentification par cle)."""

import getpass
import os
import pathlib
import paramiko

_ENV_PATH = pathlib.Path(__file__).resolve().parent / ".env"


def _load_dotenv(env_path: pathlib.Path = _ENV_PATH) -> dict:
    values = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        values[key] = val
    return values


def get_ssh_settings() -> dict:
    dotenv_vals = _load_dotenv()

    def _get(name: str, default: str = "") -> str:
        return os.environ.get(name) or dotenv_vals.get(name, default)

    host = _get("SSH_HOST")
    if not host:
        raise RuntimeError(
            "Variable SSH_HOST manquante dans .env (voir .env.example)."
        )

    port = int(_get("SSH_PORT", "22"))
    username = _get("SSH_USER")
    if not username:
        raise RuntimeError("Variable SSH_USER manquante dans .env.")

    default_key = str(pathlib.Path.home() / ".ssh" / "id_ed25519_mb_site")
    key_path = os.path.expanduser(_get("SSH_KEY_PATH", default_key))
    sudo_password = _get("SSH_SUDO_PASSWORD", "")

    return {
        "host": host,
        "port": port,
        "username": username,
        "key_path": key_path,
        "sudo_password": sudo_password,
    }


def get_sudo_password(settings: dict | None = None) -> str:
    if settings is None:
        settings = get_ssh_settings()
    pwd = settings.get("sudo_password") or ""
    if not pwd:
        pwd = getpass.getpass("Mot de passe sudo distant : ")
        settings["sudo_password"] = pwd
    return pwd


def connect_ssh(timeout: int = 15) -> tuple[paramiko.SSHClient, dict]:
    settings = get_ssh_settings()
    key_path = settings["key_path"]
    if not os.path.isfile(key_path):
        raise FileNotFoundError(
            f"Cle SSH privee introuvable : {key_path}. Verifiez SSH_KEY_PATH dans .env."
        )

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        settings["host"],
        port=settings["port"],
        username=settings["username"],
        key_filename=key_path,
        look_for_keys=False,
        allow_agent=False,
        timeout=timeout,
    )
    return client, settings


def exec_sudo(
    client: paramiko.SSHClient, cmd: str, settings: dict | None = None
) -> tuple[int, str, str]:
    """Execute une commande avec sudo -S en passant le mot de passe via stdin (jamais dans la commande)."""
    sudo_cmd = cmd if "sudo -S" in cmd else f"sudo -S {cmd}"
    stdin, stdout, stderr = client.exec_command(sudo_cmd)
    stdin.write(get_sudo_password(settings) + "\n")
    stdin.flush()
    status = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    return status, out, err
