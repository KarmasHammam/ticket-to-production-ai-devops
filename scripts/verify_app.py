#!/usr/bin/env python3
"""Uses the application like a visitor, through its public address."""
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request


def call(base, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def expect(label, condition):
    if not condition:
        raise AssertionError(label)
    print(f"OK: {label}")


def wait_until_ready(base, attempts=12, delay=5):
    for _ in range(attempts):
        try:
            if call(base, "GET", "/health")[0] == 200:
                return
        except OSError:
            pass
        time.sleep(delay)
    raise AssertionError("the application does not answer")


def is_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=4):
            return True
    except OSError:
        return False


def check_crud(base):
    item = {"name": "hackshield-check", "description": "automatic check", "quantity": 1, "price": 2.5}
    status, text = call(base, "POST", "/api/items", item)
    expect("create", status == 201)
    path = f"/api/items/{json.loads(text)['id']}"
    try:
        status, text = call(base, "GET", path)
        expect("read", status == 200 and json.loads(text)["name"] == item["name"])
        status, text = call(base, "PUT", path, {**item, "quantity": 7})
        expect("update", status == 200 and json.loads(text)["quantity"] == 7)
    finally:
        status, _ = call(base, "DELETE", path)
    expect("delete", status == 204 and call(base, "GET", path)[0] == 404)


def main():
    host = os.environ["PUBLIC_IP"]
    base = os.environ.get("BASE_URL") or f"http://{host}"
    try:
        wait_until_ready(base)
        health = json.loads(call(base, "GET", "/health")[1])
        expect("API and database are healthy", health["database"] == "ok")
        expect("expected version is online", health["version"] == os.environ["RELEASE_ID"])
        status, page = call(base, "GET", "/")
        expect("front page", status == 200 and "Inventaire" in page)
        status, config = call(base, "GET", "/config.js")
        expect("front uses the same address for the API",
               status == 200 and 'window.API_URL = "";' in config)
        check_crud(base)
        for port in (8000, 5432):
            expect(f"port {port} is closed", not is_open(host, port))
    except (AssertionError, OSError, ValueError, KeyError) as error:
        print(f"##vso[task.logissue type=error]VERIFY_FAILED: {error}")
        return 1
    print("APPLICATION VERIFIED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
