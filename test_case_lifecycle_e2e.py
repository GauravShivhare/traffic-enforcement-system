"""End-to-end test for §8 Case Lifecycle + Notices integration."""
import json, uuid, urllib.request, urllib.error, sys

BASE = "http://127.0.0.1:8080"
failures = []


def post(path, data=None, headers=None):
    body = json.dumps(data).encode() if data else None
    method = "POST" if data or headers else "GET"
    req = urllib.request.Request(BASE + path, data=body, headers=headers or {}, method=method)
    if data and "Content-Type" not in (headers or {}):
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"_raw": raw}


def check(cond, msg):
    if cond:
        print(f"  PASS: {msg}")
    else:
        print(f"  FAIL: {msg}")
        failures.append(msg)


event_id = "evt-e2e-" + str(uuid.uuid4())[:8]
bundle_id = "bnd-e2e-" + str(uuid.uuid4())[:8]

metadata = {
    "eventId": event_id,
    "bundleId": bundle_id,
    "deviceId": "cam-01",
    "siteId": "site-north-01",
    "vehicle": {"plate": "KA01AB1234", "class": "car", "color": "silver", "lane": 1},
    "enforcement": {"detectedSpeedKmh": 87, "postedLimitKmh": 60, "toleranceKmh": 5},
    "speedKmph": 87,
    "limitKmph": 60,
    "lane": 1,
    "timestampIso": "2026-12-11T10:00:00Z",
    "geo": {"lat": 12.9716, "lon": 77.5946},
    "severity": "major",
}
bundle = {
    "bundleId": bundle_id,
    "eventId": event_id,
    "sealedAt": "2026-12-11T10:00:05Z",
    "artifacts": [],
    "merkle": {"root": "0" * 64},
    "deviceSignature": {"signature": "ed25519-sim", "signed_by": "cam-01"},
    "tsToken1": None,
    "tsToken2": None,
    "hmacSeal": "sim-hmac",
}

# Step 1: Send metadata
s, r = post("/v1/violations", metadata,
            {"X-Device-Id": "cam-01", "X-Event-Id": event_id, "X-Monotonic-Counter": "1"})
check(s == 200, f"violations accepted ({s})")

# Step 2: Send bundle
s, r = post("/v1/bundles", bundle, {"X-Event-Id": event_id, "X-Device-Id": "cam-01"})
check(s == 200, f"bundle ingested ({s})")
check(r.get("status") == "sealed_and_ingested", "bundle status sealed_and_ingested")

# Step 3: Get pending cases
s, r = post("/v1/cases/pending")
cases = r if isinstance(r, list) else []
check(len(cases) >= 1, f"pending case exists ({len(cases)} found)")
case = cases[0]
item_id = case["item_id"]
case_id = case["case_id"]
check(case["status"] == "review_pending", f"case status review_pending (got {case['status']})")
print(f"  case_id={case_id} item_id={item_id}")

# Step 4: Approve via adjudication
s, r = post("/v1/adjudicate/item/" + item_id + "/approve",
            {"reviewer_id": "reviewer-gaurav"}, {})
check(s == 200, f"adjudicate approve ({s})")

# Step 5: Check ready-for-notice
s, r = post("/v1/cases/ready-for-notice")
ready = r if isinstance(r, list) else []
check(any(c["case_id"] == case_id for c in ready), "case in ready-for-notice list")

# Step 6: Issue owner notice
s, r = post("/v1/notices/issue/owner/" + item_id,
            {"reviewer_id": "reviewer-gaurav", "notes": "Verified speeding 87 in 60 zone"}, {})
check(s == 200, f"owner notice issued ({s})")
if s == 200:
    owner_notice_id = r.get("notice_id")
    check(owner_notice_id is not None, "owner notice has notice_id")
    print(f"  owner_notice_id={owner_notice_id}")
else:
    print(f"  owner notice error body: {r}")
    owner_notice_id = None

# Step 7: Verify case transitioned to OWNER_NOTICE_ISSUED
s, r = post("/v1/cases/" + case_id)
check(s == 200, f"get case record ({s})")
if s == 200:
    check(r["status"] == "owner_notice_issued",
          f"case status owner_notice_issued (got {r['status']})")
    check(r.get("ownerNoticeId") == owner_notice_id,
          f"ownerNoticeId linked ({r.get('ownerNoticeId')} == {owner_notice_id})")

# Step 8: Corroborate identity
s, r = post("/v1/cases/" + case_id + "/corroborate",
            {"actor": "reviewer-gaurav",
             "extra": {"method": "1:1",
                       "driver_identity": {"name": "Rahul Sharma", "dl": "DL01234567"}}}, {})
check(s == 200, f"identity corroborated ({s})")

# Step 9: Issue driver notice
s, r = post("/v1/notices/issue/driver/" + item_id,
            {"reviewer_id": "reviewer-gaurav", "notes": "Identity corroborated"}, {})
check(s == 200, f"driver notice issued ({s})")
if s == 200:
    driver_notice_id = r.get("notice_id")
    print(f"  driver_notice_id={driver_notice_id}")

# Step 10: Verify final case state
s, r = post("/v1/cases/" + case_id)
if s == 200:
    check(r["status"] == "driver_notice_issued",
          f"final status driver_notice_issued (got {r['status']})")
    check(r.get("driverNoticeId") is not None, "driverNoticeId set")
    print(f"  final case: status={r['status']}, ownerNoticeId={r.get('ownerNoticeId')}, driverNoticeId={r.get('driverNoticeId')}")

# Step 11: Stats
s, r = post("/v1/cases/stats")
check(s == 200, f"case stats ({s})")
if s == 200:
    print(f"  stats: {json.dumps(r)}")

print()
if failures:
    print(f"FAILED: {len(failures)} failure(s)")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
else:
    print("ALL E2E TESTS PASSED")
