"""Verify the public center flow and browser isolation with fictional inputs."""

import argparse
from http.cookies import SimpleCookie
from http.cookiejar import CookieJar
import json
from time import sleep
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener
from uuid import uuid4


class Browser:
    def __init__(self, origin: str, proxy_host: str | None):
        self.base = origin.rstrip("/") + "/api/service-center"
        self.proxy_host = proxy_host
        self.cookie = ""
        self.client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def call(self, path, role="center", body=None, status=200):
        headers = {"X-RepairLens-Center-Role": role}
        if self.proxy_host:
            headers |= {"Host": self.proxy_host, "X-Forwarded-Proto": "https"}
            if self.cookie:
                headers["Cookie"] = self.cookie
        if body is not None:
            headers |= {"Content-Type": "application/json", "Origin": f"https://{self.proxy_host}" if self.proxy_host else self.base.split("/api/")[0]}
        request = Request(self.base + path, json.dumps(body).encode() if body is not None else None, headers)
        try:
            with self.client.open(request, timeout=15) as response:
                attribute = response.headers.get("Set-Cookie")
                if attribute:
                    parsed = SimpleCookie(attribute)["__Host-repairlens-center-demo"]
                    assert parsed["secure"] and parsed["httponly"] and parsed["samesite"].lower() == "strict"
                    self.cookie = parsed.key + "=" + parsed.value
                received, data = response.status, json.load(response)
        except HTTPError as error:
            with error:
                received, data = error.code, json.load(error)
        if received != status:
            raise AssertionError(f"{path}: HTTP {received}, expected {status} ({data})")
        if not self.proxy_host:
            sleep(0.22)
        return data


def verify(origin: str, proxy_host: str | None):
    browser, visitor = Browser(origin, proxy_host), Browser(origin, proxy_host)
    catalog = browser.call("/catalog")
    texts = catalog["publicText"]
    assert texts and len(catalog["models"]) == 6
    browser.call("/dashboard", status=401)
    browser.call("/session", body={})
    visitor.call("/session", body={})
    baseline = browser.call("/dashboard")
    assert baseline["counts"]["total"] == 0 and baseline["payments"]["count"] == 0
    starting_stock = next(part["available"] for part in baseline["stock"] if part["code"] == "RL-DRN-H100")
    payload = {"submission": str(uuid4()), "model_id": 1, "zone_id": 1, "issue": texts["issue"][0]}
    browser.call("/requests", "customer-a", {**payload, "issue": "선택지 검증을 위한 임의 문구"}, status=422)
    number = browser.call("/requests", "customer-a", payload)["id"]
    assert browser.call("/requests", "customer-a", payload)["id"] == number
    path = f"/requests/{number}"
    visitor.call(path, status=404)
    browser.call(path, "customer-b", status=404)
    browser.call(path + "/assign", body={"technician_id": "tech-a"})
    browser.call(path, "tech-b", status=404)
    browser.call(path + "/visit", "tech-a", {"stage": "en_route"})
    assert browser.call(path, "customer-a")["ticket"]["status"] == "en_route"
    browser.call(path + "/visit", "tech-a", {"stage": "on_site"})
    browser.call(path + "/diagnose", "tech-a", {"repairable": True, "note": texts["diagnosis"][0]})
    browser.call(path + "/quote", body={"part_id": 1, "quantity": 1})
    browser.call(path + "/payment", "customer-a", {"revision": 1})
    browser.call(path + "/payment", "customer-a", {"revision": 1})
    browser.call(path + "/complete", "tech-a", {"note": texts["repair"][0], "used": 1})
    record = browser.call(path, "customer-a")
    assert record["ticket"]["status"] == "completed" and record["payment"]["amount"] == 40000
    assert "parts" not in record
    board = browser.call("/dashboard")
    assert board["counts"]["completed"] == 1 and board["payments"]["count"] == 1
    assert board["usage"][0]["used"] == 1 and board["stock"][0]["available"] == starting_stock - 1
    other = visitor.call("/dashboard")
    assert other["counts"]["total"] == 0 and other["payments"]["count"] == 0
    assert other["stock"][0]["available"] == starting_stock and not other["usage"] and not other["recent"]

    alternative = browser.call("/requests", "customer-a", {**payload, "submission": str(uuid4())})["id"]
    path = f"/requests/{alternative}"
    browser.call(path + "/assign", body={"technician_id": "tech-a"})
    browser.call(path + "/visit", "tech-a", {"stage": "en_route"})
    browser.call(path + "/visit", "tech-a", {"stage": "on_site"})
    browser.call(path + "/diagnose", "tech-a", {"repairable": False, "note": texts["diagnosis"][1]})
    browser.call(path + "/recommend", body={"model_id": 2, "reason": texts["replacement"][0]})
    record = browser.call(path, "customer-a")
    assert record["recommendation"]["code"] == "RL-WASH-200" and record["payment"] is None
    print("SERVICE_CENTER_PUBLIC_FLOW_AND_ISOLATION_OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--proxy-host", help="Simulate the trusted HTTPS proxy on a dedicated loopback test instance")
    args = parser.parse_args()
    url = urlsplit(args.origin)
    if args.proxy_host and (url.scheme != "http" or url.hostname != "127.0.0.1"):
        parser.error("--proxy-host requires a loopback test origin.")
    if not args.proxy_host and (url.scheme != "https" or not url.hostname or not url.hostname.endswith(".cloudapp.azure.com")):
        parser.error("Use the approved Azure HTTPS address.")
    verify(args.origin, args.proxy_host)
