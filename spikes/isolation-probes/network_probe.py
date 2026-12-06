import json
import socket


def attempt(host: str, port: int) -> str:
    try:
        socket.create_connection((host, port), timeout=3).close()
    except OSError as exc:
        return f"blocked: {type(exc).__name__}"
    return "connected"


def resolve(host: str) -> str:
    try:
        socket.getaddrinfo(host, 443)
    except OSError as exc:
        return f"blocked: {type(exc).__name__}"
    return "resolved"


print(
    json.dumps(
        {
            "tcp_public_ip": attempt("1.1.1.1", 443),
            "tcp_host_gateway": attempt("host.docker.internal", 2375),
            "dns": resolve("example.com"),
            "interfaces": sorted(name for _, name in socket.if_nameindex()),
        }
    )
)
