"""Grant the remote ``brillix`` account inherited modify access to new content."""

from __future__ import annotations

from typing import Any


def icacls_command(path: str, *, directory: bool, recursive: bool = False) -> str:
    """Build a Windows command that grants ``brillix`` modify access."""
    normalized = path.replace("/", "\\")
    if (
        len(normalized) < 3
        or normalized[1:3] != ":\\"
        or any(ch in normalized for ch in '"\r\n')
    ):
        raise ValueError("remote path must be an absolute Windows path")
    permission = "brillix:(OI)(CI)M" if directory else "brillix:M"
    recurse = " /T" if directory and recursive else ""
    return f'icacls.exe "{normalized}" /grant "{permission}"{recurse} /C'


def grant_with_client(
    client: Any, path: str, *, directory: bool, recursive: bool = False
) -> None:
    """Run the ACL update over an existing Paramiko SSH connection."""
    command = icacls_command(path, directory=directory, recursive=recursive)
    _stdin, stdout, stderr = client.exec_command(command, timeout=30, get_pty=False)
    status = stdout.channel.recv_exit_status()
    output = stdout.read().decode("utf-8", errors="replace").strip()
    error = stderr.read().decode("utf-8", errors="replace").strip()
    if status != 0:
        detail = error or output
        raise RuntimeError(f"could not grant brillix permissions on remote path (exit {status}): {detail}")


def grant_via_remote(remote: Any, path: str, *, directory: bool, recursive: bool = False) -> None:
    """Grant permissions through a remote adapter that exposes ``run``."""
    remote.run(icacls_command(path, directory=directory, recursive=recursive))
