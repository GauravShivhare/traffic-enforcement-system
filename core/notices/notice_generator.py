"""Notice generator — builds court-admissible notice packets from approved adjudication items.

Per SYSTEM_PLAN.md §12.4:
- Owner notice (K9a): plate crop + violation specifics + §136A defence instruction
  (furnish driver identity via authenticated portal/OTP/DigiLocker) + payment options
  + appeal rights + statutory citations (§136A/§133/§200) + lapse consequence
  (deemed owner liability per §8.2 OWNER_LIABLE path)
- Driver notice (K9b, after IDENTITY_CORROBORATED): full evidence via portal

Court-admissible: SHA-256 notice hash, Ed25519 device signature inherited from bundle,
RFC 3161 timestamps carried through from sealed bundle.
"""

import uuid
from datetime import datetime, timezone
from typing import Optional

from adjudication.review_queue import ReviewItem, ReviewStatus
from .notice_store import Notice, NoticeStatus


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class NoticeGenerator:
    """Generates notice packets from approved adjudication items."""

    # Default statutory windows (pack-configurable)
    DEFAULT_OWNER_RESPONSE_WINDOW_HOURS = 72   # §136A: furnish driver identity within 72 h
    DEFAULT_DRIVER_NOTICE_WINDOW_DAYS = 30     # Statutory driver-notice window

    def __init__(self, store=None):
        self.store = store

    def generate_owner_notice(
        self,
        item: ReviewItem,
        bundle: dict,
        metadata: dict,
        site_pack: Optional[dict] = None,
    ) -> Notice:
        """Build an owner notice (§136A) from an approved adjudication item."""
        site_pack = site_pack or {}
        enforcement = metadata.get("enforcement", {})
        vehicle = metadata.get("vehicle", {})
        evidence = metadata.get("evidence", {})

        speed_kmh = float(enforcement.get("detectedSpeedKmh", metadata.get("speedKmh", 0)))
        speed_limit = float(enforcement.get("postedLimitKmh", metadata.get("speedLimitKmh", 50)))
        tolerance = float(enforcement.get("toleranceKmh", 5))
        lane = vehicle.get("lane")
        direction = vehicle.get("direction")

        # Evidence references from bundle
        artifacts = bundle.get("artifacts", [])
        plate_capture = {}
        driver_capture = {}
        for a in artifacts:
            if a.get("type") == "plate":
                plate_capture = a
            elif a.get("type") == "driver":
                driver_capture = a

        device_signature = bundle.get("deviceSignature", {})
        ts_tokens = [bundle.get("tsToken1"), bundle.get("tsToken2")]
        ts_tokens = [t for t in ts_tokens if t]

        merkle_root = bundle.get("merkle", {}).get("root", "")
        manifest_hash = bundle.get("manifestHash", "")

        # §136A defence paragraph
        response_window = site_pack.get("ownerResponseWindowHours", self.DEFAULT_OWNER_RESPONSE_WINDOW_HOURS)
        section_136a_defence = (
            f"Under Section 136A (Motor Vehicles Act, 2019 Amendment), the registered owner "
            f"of the vehicle is required to furnish the identity of the driver at the time of "
            f"the alleged violation within {response_window} hours of receiving this notice, "
            f"via the authenticated enforcement portal (OTP/DigiLocker verification) or the "
            f"prescribed physical form, together with a signed declaration. Failure to furnish "
            f"driver identity within the prescribed window will result in deemed owner liability "
            f"and compounding under the applicable State schedule (§133/§200)."
        )

        lapse_consequence = (
            "If driver identity is not furnished within the prescribed window, deemed owner "
            "liability applies under §8.2 OWNER_LIABLE path — the notice converts to an "
            "owner-liability challan with compounding per the State schedule."
        )

        statutory_citations = [
            "MVA §183 (speeding — driver liability)",
            "MVA §136A (2019 Amendment) — notice-to-owner with defence",
            "MVA §133 — owner's information duty",
            "MVA §200 — compounding per State schedule",
        ]

        payment_options = {
            "portalUrl": "https://enforcement.example.gov.in/pay",
            "methods": ["UPI", "creditCard", "debitCard", "netBanking"],
            "challanId": f"CH-{item.bundle_id[:8]}",
        }

        appeal_rights = (
            "You may appeal this notice within 30 days of issue via the authenticated portal. "
            "Appeals are reviewed by a human adjudicator before any escalation to court."
        )

        notice = Notice(
            notice_id=str(uuid.uuid4()),
            item_id=item.item_id,
            bundle_id=item.bundle_id,
            event_id=item.event_id,
            device_id=item.device_id,
            site_id=item.site_id,
            notice_type="owner",
            status=NoticeStatus.ISSUED,
            violation_type="speeding",
            speed_kmh=speed_kmh,
            speed_limit_kmh=speed_limit,
            tolerance_kmh=tolerance,
            lane=lane,
            direction=direction,
            timestamp_utc=metadata.get("timestampUtc", metadata.get("timestamp", _utc_now())),
            weather=metadata.get("weather"),
            plate_capture=plate_capture,
            driver_capture={},  # Owner notice: plate crop + links only, driver photo masked
            merkle_root=merkle_root,
            manifest_hash=manifest_hash,
            device_signature=device_signature,
            ts_tokens=ts_tokens,
            section_136a_defence_paragraph=section_136a_defence,
            owner_response_window_hours=response_window,
            driver_notice_window_days=site_pack.get("driverNoticeWindowDays", self.DEFAULT_DRIVER_NOTICE_WINDOW_DAYS),
            payment_options=payment_options,
            appeal_rights=appeal_rights,
            statutory_citations=statutory_citations,
            lapse_consequence=lapse_consequence,
        )
        notice.notice_hash = notice.compute_hash()

        if self.store:
            self.store.add(notice)

        return notice

    def generate_driver_notice(
        self,
        item: ReviewItem,
        bundle: dict,
        metadata: dict,
        site_pack: Optional[dict] = None,
        driver_identity: Optional[dict] = None,
    ) -> Notice:
        """Build a driver notice (K9b) — only after identity corroboration."""
        site_pack = site_pack or {}
        enforcement = metadata.get("enforcement", {})
        vehicle = metadata.get("vehicle", {})

        speed_kmh = float(enforcement.get("detectedSpeedKmh", metadata.get("speedKmh", 0)))
        speed_limit = float(enforcement.get("postedLimitKmh", metadata.get("speedLimitKmh", 50)))

        artifacts = bundle.get("artifacts", [])
        plate_capture = {}
        driver_capture = {}
        for a in artifacts:
            if a.get("type") == "plate":
                plate_capture = a
            elif a.get("type") == "driver":
                driver_capture = a

        device_signature = bundle.get("deviceSignature", {})
        ts_tokens = [bundle.get("tsToken1"), bundle.get("tsToken2")]
        ts_tokens = [t for t in ts_tokens if t]

        merkle_root = bundle.get("merkle", {}).get("root", "")
        manifest_hash = bundle.get("manifestHash", "")

        driver_name = driver_identity.get("name", "Driver") if driver_identity else "Driver"
        driver_license = driver_identity.get("licenseNumber", "Not furnished") if driver_identity else "Not furnished"

        statutory_citations = [
            "MVA §183 (speeding — driver liability)",
            "MVA §136A (2019 Amendment) — driver identity furnished",
        ]

        notice = Notice(
            notice_id=str(uuid.uuid4()),
            item_id=item.item_id,
            bundle_id=item.bundle_id,
            event_id=item.event_id,
            device_id=item.device_id,
            site_id=item.site_id,
            notice_type="driver",
            status=NoticeStatus.ISSUED,
            violation_type="speeding",
            speed_kmh=speed_kmh,
            speed_limit_kmh=speed_limit,
            lane=vehicle.get("lane"),
            direction=vehicle.get("direction"),
            timestamp_utc=metadata.get("timestampUtc", metadata.get("timestamp", _utc_now())),
            plate_capture=plate_capture,
            driver_capture=driver_capture,  # Driver notice: full evidence via portal
            merkle_root=merkle_root,
            manifest_hash=manifest_hash,
            device_signature=device_signature,
            ts_tokens=ts_tokens,
            section_136a_defence_paragraph="Driver identity has been corroborated. This notice is issued directly to the identified driver.",
            owner_response_window_hours=0,
            driver_notice_window_days=site_pack.get("driverNoticeWindowDays", self.DEFAULT_DRIVER_NOTICE_WINDOW_DAYS),
            payment_options={
                "portalUrl": "https://enforcement.example.gov.in/pay",
                "methods": ["UPI", "creditCard", "debitCard", "netBanking"],
                "challanId": f"CH-{item.bundle_id[:8]}",
                "driverName": driver_name,
                "driverLicense": driver_license,
            },
            appeal_rights=(
                "You may appeal this notice within 30 days of issue via the authenticated portal. "
                "Appeals are reviewed by a human adjudicator before any escalation to court."
            ),
            statutory_citations=statutory_citations,
            lapse_consequence="Unpaid notices may be escalated to the competent court per applicable State rules.",
        )
        notice.notice_hash = notice.compute_hash()

        if self.store:
            self.store.add(notice)

        return notice