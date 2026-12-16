"""End-to-end checks on a dedicated local service center instance."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
import unittest
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

ORIGIN = os.environ.get("SERVICE_CENTER_TEST_ORIGIN", "").rstrip("/")
PREFIX = "/api/service-center"


@unittest.skipUnless(ORIGIN, "테스트할 전용 로컬 주소를 SERVICE_CENTER_TEST_ORIGIN에 지정해 주세요.")
class ServiceCenterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parsed = urlsplit(ORIGIN)
        if parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1"):
            raise RuntimeError("전용 로컬 시연에서만 레코드를 등록하는 테스트입니다.")

    def call(self, path, role="center", body=None, status=200):
        headers = {"X-RepairLens-Center-Role": role}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(ORIGIN + PREFIX + path, json.dumps(body).encode() if body is not None else None, headers)
        try:
            with build_opener(ProxyHandler({})).open(request, timeout=12) as response:
                response_status, value = response.status, json.load(response)
        except HTTPError as error:
            with error:
                response_status, value = error.code, json.load(error)
        self.assertEqual(response_status, status, (path, value))
        return value

    def create(self, repairable):
        payload = {"model_id": 1, "zone_id": 1, "issue": "검증용 배수 불량", "submission": str(uuid4())}
        number = self.call("/requests", "customer-a", payload)["id"]
        self.assertEqual(self.call("/requests", "customer-a", payload)["id"], number)
        path = f"/requests/{number}"
        self.call(path, "customer-b", status=404)
        self.call(path + "/assign", "customer-a", {"technician_id": "tech-a"}, status=403)
        self.call(path + "/assign", body={"technician_id": "tech-a"})
        self.call(path, "tech-b", status=404)
        tech = self.call(path, "tech-a")
        self.assertTrue(any(part["bin"] == "A-01" for part in tech["parts"]))
        self.assertNotIn("parts", self.call(path, "customer-a"))
        self.call(path + "/visit", "tech-a", {"stage": "on_site"}, status=409)
        self.call(path + "/visit", "tech-a", {"stage": "en_route"})
        visible = self.call(path, "customer-a")
        self.assertEqual(visible["ticket"]["status"], "en_route")
        self.assertIn("동부 시연 구역", visible["events"][-1]["message"])
        self.call(path + "/visit", "tech-a", {"stage": "on_site"})
        self.call(path + "/diagnose", "tech-a", {"repairable": repairable, "note": "시연용 진단"})
        return path

    def test_payment_reservation_completion_and_center_totals(self):
        self.assertEqual(self.call("/health")["database"], "repairlens_service_center")
        before = self.call("/dashboard")
        initial = next(part for part in before["stock"] if part["id"] == 1)
        path = self.create(True)
        self.call(path + "/quote", body={"part_id": 3, "quantity": 1}, status=409)
        self.call(path + "/quote", body={"part_id": 1, "quantity": 1})
        self.call(path + "/quote", body={"part_id": 1, "quantity": 1})
        self.call(path + "/payment", "customer-a", {"revision": 1}, status=409)
        self.call(path + "/complete", "tech-a", {"note": "검증용 조치", "used": 1}, status=409)
        with ThreadPoolExecutor(max_workers=2) as workers:
            for result in workers.map(lambda _: self.call(path + "/payment", "customer-a", {"revision": 2}), range(2)):
                self.assertGreater(result["id"], 0)
        paid = self.call("/dashboard")
        stock = next(part for part in paid["stock"] if part["id"] == 1)
        self.assertEqual(stock["reserved"], initial["reserved"] + 1)
        self.assertEqual(paid["payments"]["amount"], before["payments"]["amount"] + 40000)
        self.assertEqual(paid["payments"]["count"], before["payments"]["count"] + 1)
        self.call(path + "/complete", "tech-a", {"note": "검증용 조치", "used": 0}, status=422)
        with ThreadPoolExecutor(max_workers=2) as workers:
            for result in workers.map(lambda _: self.call(path + "/complete", "tech-a", {"note": "검증용 조치", "used": 1}), range(2)):
                self.assertGreater(result["id"], 0)
        after = self.call("/dashboard")
        before_used = next((item["used"] for item in before["usage"] if item["code"] == "RL-DRN-H100"), 0)
        self.assertEqual(next(item["used"] for item in after["usage"] if item["code"] == "RL-DRN-H100"), before_used + 1)
        self.assertEqual(next(part for part in after["stock"] if part["id"] == 1)["reserved"], initial["reserved"])
        self.assertEqual(next(part for part in after["stock"] if part["id"] == 1)["available"], initial["available"] - 1)
        self.assertEqual(after["counts"]["completed"], before["counts"]["completed"] + 1)
        self.assertEqual(self.call(path, "customer-a")["ticket"]["status"], "completed")

    def test_unrepairable_and_replacement(self):
        before = self.call("/dashboard")
        path = self.create(False)
        self.call(path + "/payment", "customer-a", {"revision": 1}, status=409)
        self.call(path + "/recommend", body={"model_id": 3, "reason": "시연용 교체 제안"}, status=422)
        self.call(path + "/recommend", body={"model_id": 2, "reason": "시연용 교체 제안"})
        detail = self.call(path, "customer-a")
        self.assertEqual(detail["ticket"]["status"], "unrepairable")
        self.assertEqual(detail["recommendation"]["code"], "RL-WASH-200")
        self.assertIsNone(detail["payment"])
        after = self.call("/dashboard")
        self.assertEqual(after["counts"]["unrepairable"], before["counts"]["unrepairable"] + 1)
        self.assertEqual(after["payments"], before["payments"])


if __name__ == "__main__":
    unittest.main()
