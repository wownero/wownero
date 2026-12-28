# SPDX-License-Identifier: BSD-3-Clause
"""A fresh offline Wownero regtest must accept its own genesis block."""

import http.client
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time


def rpc(port, method, **params):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        client.request("POST", "/json_rpc", json.dumps({
            "jsonrpc": "2.0", "id": "0", "method": method, "params": params,
        }), {"Content-Type": "application/json"})
        reply = json.load(client.getresponse())
        if "error" in reply:
            raise RuntimeError(f"{method} failed: {reply['error']}")
        return reply["result"]
    finally:
        client.close()


def check_genesis(daemon, directory):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    config = directory / "empty.conf"
    config.touch()
    args = [
        daemon, "--non-interactive", "--regtest", "--offline", "--no-zmq",
        "--disable-dns-checkpoints", "--check-updates", "disabled",
        "--config-file", str(config), "--data-dir", str(directory),
        "--log-file", str(directory / "daemon.log"), "--rpc-ssl", "disabled",
        "--rpc-bind-ip", "127.0.0.1", "--rpc-bind-port", str(port),
    ]
    with subprocess.Popen(args, cwd=directory, stdin=subprocess.DEVNULL) as proc:
        try:
            deadline = time.monotonic() + 30
            while proc.poll() is None:
                try:
                    info = rpc(port, "get_info")
                    break
                except (OSError, http.client.HTTPException):
                    if time.monotonic() > deadline:
                        raise RuntimeError("Timed out waiting for regtest RPC")
                    time.sleep(0.1)
            else:
                raise RuntimeError(f"Regtest exited during startup ({proc.returncode})")

            if info["nettype"] != "fakechain" or not info["offline"] or info["height"] != 1:
                raise RuntimeError("Expected an offline regtest chain with only genesis")
            header = rpc(port, "get_block_header_by_height", height=0)["block_header"]
            if header["major_version"] != 7 or header["hash"] != info["top_block_hash"]:
                raise RuntimeError("Expected Wownero's version 7 genesis as the chain tip")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="wow-regtest-") as folder:
        check_genesis(str(Path(sys.argv[1]).resolve()), Path(folder).resolve())
