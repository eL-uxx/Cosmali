import os
from dataclasses import dataclass
from typing import FrozenSet, Optional, Tuple, Union


def _default_allowed_ips() -> FrozenSet[str]:
    env_val = os.getenv("COSMALI_ALLOWED_IPS")
    if env_val:
        items = [x.strip() for x in env_val.split(",") if x.strip()]
        return frozenset(items)
    return frozenset({"127.0.0.1", "::1"})


@dataclass
class Settings:
    host_url: str = "http://127.0.0.1"
    host_port: int = 8000
    rate_limit: int = int(os.getenv("COSMALI_RATE_LIMIT", "8"))
    allowed_ips: FrozenSet[str] = _default_allowed_ips()
    debug: bool = False
    # Absolute path to PowerCrypt executable (Windows only). Example:
    # r"C:\\Users\\you\\Desktop\\Software\\Cosmali\\src\\powercrypt\\PowerCrypt.exe"
    # Obfuscation will be disabled unless this is set to a valid .exe path on Windows.
    # powercrypt_path: Optional[str] = None
    powercrypt_path: Optional[str] = (
        r"C:\\Users\\this1\\Desktop\\Software\\Cosmali\\src\\powercrypt\\PowerCrypt.exe"
    )

    @staticmethod
    def _normalize_ip(ip: Union[str, Tuple[str, int], None]) -> Optional[str]:
        if ip is None:
            return None
        if isinstance(ip, tuple) and len(ip) >= 1:
            return ip[0]
        if isinstance(ip, str):
            if ip.count(":") == 1 and ip.rsplit(":", 1)[1].isdigit():
                return ip.rsplit(":", 1)[0]
            return ip
        return None

    @classmethod
    def is_ip_allowed(cls, ip: Union[str, Tuple[str, int], None]) -> bool:
        norm = cls._normalize_ip(ip)
        return bool(norm) and norm in cls.allowed_ips
