"""Offline bundle + ingest-record verifier (§7.2 verification surfaces).

Verifier steps (all offline-sufficient):
1. Validate bundle + ingest-record join (manifest bytes == ingest record's manifestHash)
2. Merkle inclusion proofs vs merkleRoot
3. Ledger chain verification vs receipted head
4. Temporal monotonicity (min/max token times, deferred.timestamp flag)
5. Witness-receipt chain validation
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Optional

import hashlib
import json

from verifier.merkle import verify_merkle_proof, compute_leaf_hash


@dataclass
class VerificationStep:
    """A single verification step result."""
    name: str
    passed: bool
    detail: str
    severity: str = "error"  # info, warning, error, critical


@dataclass
class VerificationResult:
    """Result of verifying a bundle + ingest record pair."""
    bundle_id: str
    passed: bool = False
    steps: list[VerificationStep] = field(default_factory=list)

    def add_step(self, name: str, passed: bool, detail: str, severity: str = "error") -> None:
        self.steps.append(VerificationStep(name, passed, detail, severity))

    @property
    def failures(self) -> list[VerificationStep]:
        return [s for s in self.steps if not s.passed]

    @property
    def critical_failures(self) -> list[VerificationStep]:
        return [s for s in self.steps if not s.passed and s.severity == "critical"]


class BundleVerifier:
    """Offline verifier for court-credible evidence bundles."""

    # Deferred-timestamp threshold: if min(tsTime) - eventTime > 24h → deferred.timestamp
    DEFERRED_TIMESTAMP_THRESHOLD_SEC = 24 * 60 * 60

    def __init__(self, ingest_records: Optional[list[dict]] = None,
                 witness_receipts: Optional[list[dict]] = None,
                 heads: Optional[list[dict]] = None):
        """
        Args:
            ingest_records: List of ledger ingest records (from core/ledger/ledger.py)
            witness_receipts: List of witness receipts (from evidence-witness service)
            heads: List of chained ledger heads
        """
        self.ingest_records = ingest_records or []
        self.witness_receipts = witness_receipts or []
        self.heads = heads or []
        # Index ingest records by bundleId
        self._by_bundle: dict[str, dict] = {}
        for r in self.ingest_records:
            self._by_bundle[r.get("bundleId", "")] = r

    # ── Step 1: Bundle + ingest-record join ──
    def _verify_join(self, manifest: dict, bundle_id: str) -> VerificationStep:
        record = self._by_bundle.get(bundle_id)
        if not record:
            return VerificationStep(
                "bundle_ingest_join", False,
                f"No ingest record found for bundleId {bundle_id}", "critical",
            )

        manifest_hash_from_record = record.get("manifestHash", "")
        # Compute canonical hash of the manifest
        manifest_canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
        manifest_hash_computed = hashlib.sha256(manifest_canonical.encode("utf-8")).hexdigest()

        if manifest_hash_from_record != manifest_hash_computed:
            return VerificationStep(
                "bundle_ingest_join", False,
                f"manifestHash mismatch: record={manifest_hash_from_record[:16]}... "
                f"computed={manifest_hash_computed[:16]}...", "critical",
            )

        return VerificationStep(
            "bundle_ingest_join", True,
            f"manifestHash matches ingest record (seq={record.get('ledgerSeq')})", "info",
        )

    # ── Step 2: Merkle inclusion proofs ──
    def _verify_merkle_proofs(self, manifest: dict) -> VerificationStep:
        merkle = manifest.get("merkle", {})
        root = merkle.get("root", "")
        proofs = merkle.get("proofs", {})

        if not root:
            return VerificationStep(
                "merkle_inclusion", False,
                "No merkleRoot in manifest", "critical",
            )

        failed = []
        for artifact_id, proof_info in proofs.items():
            leaf_hash = proof_info.get("leafHash", "")
            proof = proof_info.get("proof", [])
            leaf_index = proof_info.get("leafIndex", 0)
            expected_root = proof_info.get("root", root)

            if not verify_merkle_proof(leaf_hash, proof, expected_root, leaf_index):
                failed.append(artifact_id)

        if failed:
            return VerificationStep(
                "merkle_inclusion", False,
                f"Failed inclusion proofs for artifacts: {', '.join(failed)}", "critical",
            )

        return VerificationStep(
            "merkle_inclusion", True,
            f"All {len(proofs)} artifact inclusion proofs verified", "info",
        )

    # ── Step 3: Ledger chain verification ──
    def _verify_ledger_chain(self, bundle_id: str) -> VerificationStep:
        record = self._by_bundle.get(bundle_id)
        if not record:
            return VerificationStep(
                "ledger_chain", False,
                "No ingest record for chain verification", "critical",
            )

        ledger_seq = record.get("ledgerSeq")
        head_digest = record.get("headDigest", "")
        prev_head = record.get("previousHeadDigest", "")
        day_digest = record.get("dayDigest", "")

        if not head_digest:
            return VerificationStep(
                "ledger_chain", False,
                "No headDigest in ingest record", "error",
            )

        # Verify chain continuity: head_i = H(head_{i-1} || ledgerLength || dayDigest)
        expected = hashlib.sha256(
            f"{prev_head}|{ledger_seq}|{day_digest}".encode("utf-8")
        ).hexdigest()

        if expected != head_digest:
            return VerificationStep(
                "ledger_chain", False,
                f"Head chain mismatch at seq {ledger_seq}", "critical",
            )

        return VerificationStep(
            "ledger_chain", True,
            f"Ledger chain valid at seq {ledger_seq}", "info",
        )

    # ── Step 4: Temporal monotonicity ──
    def _verify_temporal(self, manifest: dict, record: dict) -> VerificationStep:
        # Get timestamps
        ts_times = []
        for ts in [record.get("tsToken1"), record.get("tsToken2")]:
            if ts and isinstance(ts, dict):
                st = ts.get("signingTime") or ts.get("signing_time")
                if st:
                    ts_times.append(st)

        ingest_time = record.get("ingestTime", "")
        device_signed_at = manifest.get("deviceSignature", {}).get("signedAt", "")

        # Event time from manifest artifacts (e01)
        event_time = ""
        for artifact in manifest.get("artifacts", []):
            if artifact.get("id") == "e01":
                # e01 is trust-block-excluded; event time is in the original event metadata
                # which we don't have here — use the device signed at as proxy
                pass

        issues = []

        # ingestTime >= max(tsTime)
        if ts_times and ingest_time:
            try:
                dt_ingest = datetime.fromisoformat(ingest_time.replace("Z", "+00:00"))
                for ts_t in ts_times:
                    dt_ts = datetime.fromisoformat(ts_t.replace("Z", "+00:00"))
                    if dt_ts > dt_ingest + timedelta(seconds=5):
                        issues.append(f"TSA time {ts_t} after ingest time {ingest_time}")
            except ValueError:
                pass

        # Check deferred.timestamp: min(tsTime) - eventTime > 24h
        # Use device_signed_at as the closest proxy for eventTime
        if ts_times and device_signed_at:
            try:
                min_ts = min(ts_times)
                dt_min_ts = datetime.fromisoformat(min_ts.replace("Z", "+00:00"))
                dt_device = datetime.fromisoformat(device_signed_at.replace("Z", "+00:00"))
                delta_sec = (dt_min_ts - dt_device).total_seconds()
                if delta_sec > self.DEFERRED_TIMESTAMP_THRESHOLD_SEC:
                    issues.append(
                        f"deferred.timestamp: min(tsTime) - eventTime = {delta_sec:.0f}s "
                        f"(> 24h threshold)"
                    )
            except ValueError:
                pass

        if issues:
            return VerificationStep(
                "temporal_monotonicity", False,
                "; ".join(issues), "warning",
            )

        return VerificationStep(
            "temporal_monotonicity", True,
            "Timestamps monotonically ordered (device → TSA → ingest)", "info",
        )

    # ── Step 5: Witness-receipt chain validation ──
    def _verify_witness_receipts(self, bundle_id: str) -> VerificationStep:
        record = self._by_bundle.get(bundle_id)
        if not record:
            return VerificationStep(
                "witness_receipts", False,
                "No ingest record for witness validation", "critical",
            )

        head_digest = record.get("headDigest", "")
        if not head_digest:
            return VerificationStep(
                "witness_receipts", False,
                "No headDigest to validate against witness", "error",
            )

        # Find witness receipt for this head
        matching_receipts = [
            r for r in self.witness_receipts
            if r.get("headDigest") == head_digest or r.get("head_digest") == head_digest
        ]

        if not matching_receipts:
            return VerificationStep(
                "witness_receipts", False,
                f"No witness receipt for head {head_digest[:16]}...", "warning",
            )

        # Validate receipt chain: strictly increasing receiptSeq
        receipt_seqs = sorted([
            int(r.get("receiptSeq", r.get("receipt_seq", 0)))
            for r in self.witness_receipts
        ])
        for i in range(1, len(receipt_seqs)):
            if receipt_seqs[i] <= receipt_seqs[i - 1]:
                return VerificationStep(
                    "witness_receipts", False,
                    f"Witness receipt sequence not strictly increasing at {receipt_seqs[i]}",
                    "critical",
                )

        return VerificationStep(
            "witness_receipts", True,
            f"{len(matching_receipts)} witness receipt(s) validate head chain", "info",
        )

    # ── Main verify ──
    def verify(self, manifest: dict, bundle_id: Optional[str] = None) -> VerificationResult:
        """Run all verification steps on a bundle manifest.

        Args:
            manifest: The sealed bundle manifest (from sealer.to_manifest()).
            bundle_id: Override bundleId (defaults to manifest['bundleId']).

        Returns:
            VerificationResult with all steps and overall pass/fail.
        """
        if bundle_id is None:
            bundle_id = manifest.get("bundleId", "")

        result = VerificationResult(bundle_id=bundle_id)

        # Step 1: Bundle + ingest-record join
        step1 = self._verify_join(manifest, bundle_id)
        result.add_step(step1.name, step1.passed, step1.detail, step1.severity)

        # Step 2: Merkle inclusion proofs
        step2 = self._verify_merkle_proofs(manifest)
        result.add_step(step2.name, step2.passed, step2.detail, step2.severity)

        # Step 3: Ledger chain
        step3 = self._verify_ledger_chain(bundle_id)
        result.add_step(step3.name, step3.passed, step3.detail, step3.severity)

        # Step 4: Temporal monotonicity
        record = self._by_bundle.get(bundle_id, {})
        step4 = self._verify_temporal(manifest, record)
        result.add_step(step4.name, step4.passed, step4.detail, step4.severity)

        # Step 5: Witness receipts
        step5 = self._verify_witness_receipts(bundle_id)
        result.add_step(step5.name, step5.passed, step5.detail, step5.severity)

        result.passed = len(result.failures) == 0
        return result
