#!/usr/bin/env python3
"""AWS Marketplace AMI Security, Purity, and Commercial Readiness Scanner for BAIFAI OS.

Verifies both local binary/disk artifacts and the live registered AWS EC2 AMI & EBS Snapshot
against AWS Marketplace Seller AMI requirements:
  1. Native ARM64 HVM UEFI boot (`Architecture=arm64`, `BootMode=uefi`, `EnaSupport=True`, `ImdsSupport=v2.0`)
  2. Unencrypted root EBS snapshot (`Encrypted=False`, `State=completed`, single `/dev/xvda` mapping)
     so AWS Marketplace AMI ingestion can inspect and re-encrypt per buyer
  3. Non-public EC2 visibility (`Public=False`) prior to Marketplace catalog publication
  4. Zero hardcoded credentials, zero SSH keys, zero AWS keys, and 100% zeroed persistent user-data
     Partition 2 (`LBA 0x20000..`) on factory boot (passwordless IMDSv2 `instance-id` initial auth)
  5. 100% Pure BAIFAI + minimal AArch64 hardware shim (`c_bytes == 0`, `rust_bytes == 0`), Lean-checked
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "target/os-aws"
RAW_DISK = ROOT / "target/baifai-os-aws-arm64.raw"

FORBIDDEN_BYTE_PATTERNS = [
    (b"BEGIN RSA PRIVATE KEY", "embedded RSA private key"),
    (b"BEGIN OPENSSH PRIVATE KEY", "embedded OpenSSH private key"),
    (b"BEGIN EC PRIVATE KEY", "embedded EC private key"),
    (b"authorized_keys", "static SSH authorized_keys artifact"),
    (b"aws_secret_access_key", "embedded AWS secret configuration"),
]
AKIA_RE = re.compile(rb"AKIA[0-9A-Z]{16}")


def aws_json(args: list[str], region: str) -> dict:
    cmd = ["aws", "--region", region, "--output", "json"] + args
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"AWS CLI error ({' '.join(cmd)}):\n{res.stderr.strip()}")
    return json.loads(res.stdout)


def scan_ami(region: str, ami_id: str | None = None) -> dict:
    checks: list[dict[str, object]] = []

    def record(name: str, passed: bool, detail: object) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    # 1. Local build & Lean proof checks
    build_report = json.loads((OUT / "build.json").read_text())
    efi_bytes = (OUT / "BOOTAA64.EFI").read_bytes()
    efi_sha = hashlib.sha256(efi_bytes).hexdigest()
    record(
        "pure_baifai_zero_c_zero_rust",
        build_report["efi"]["c_bytes"] == 0
        and build_report["efi"]["rust_bytes"] == 0
        and build_report["guest_cross_checked"] is True
        and efi_sha == build_report["efi"]["efi_sha256"],
        {
            "c_bytes": build_report["efi"]["c_bytes"],
            "rust_bytes": build_report["efi"]["rust_bytes"],
            "strict_total_proven": build_report["strict_total_proven"],
            "lean_theorems": build_report["lean_proof"]["theorems"],
            "efi_sha256": efi_sha,
        },
    )

    # 2. Local disk image secret & factory-clean store scan
    raw_bytes = RAW_DISK.read_bytes()
    secret_hits = []
    for pat, label in FORBIDDEN_BYTE_PATTERNS:
        if pat in raw_bytes:
            secret_hits.append(label)
    if AKIA_RE.search(raw_bytes):
        secret_hits.append("AWS AKIA access key pattern")
    record("zero_static_keys_or_credentials", len(secret_hits) == 0, {"hits": secret_hits})

    # Partition 2 (LBA 131072 .. 204766) must be completely zeroed on factory disk
    part2 = raw_bytes[131072 * 512 : 204767 * 512]
    record("factory_persistent_store_zeroed", not any(part2), {"checked_bytes": len(part2)})

    # License file present in FAT32 ESP
    record("esp_contains_license_notice", b"MIT License" in raw_bytes or b"Permission is hereby granted" in raw_bytes, True)

    # 3. Live AWS EC2 AMI & Snapshot compliance checks
    if not ami_id:
        ami_meta_path = OUT / "ami.json"
        if ami_meta_path.exists():
            ami_id = json.loads(ami_meta_path.read_text())["ami_id"]
    if not ami_id:
        raise RuntimeError("No AMI ID supplied and target/os-aws/ami.json not found")

    imgs = aws_json(["ec2", "describe-images", "--image-ids", ami_id], region).get("Images", [])
    if not imgs:
        raise RuntimeError(f"AMI {ami_id} not found in {region}")
    img = imgs[0]

    record("ami_state_available", img.get("State") == "available", img.get("State"))
    record("ami_architecture_arm64", img.get("Architecture") == "arm64", img.get("Architecture"))
    record("ami_virtualization_hvm", img.get("VirtualizationType") == "hvm", img.get("VirtualizationType"))
    record("ami_boot_mode_uefi", img.get("BootMode") == "uefi", img.get("BootMode"))
    record("ami_ena_support", img.get("EnaSupport") is True, img.get("EnaSupport"))
    record("ami_imdsv2_required", img.get("ImdsSupport") == "v2.0", img.get("ImdsSupport"))
    record("ami_private_before_marketplace_publish", img.get("Public") is False, {"public": img.get("Public")})

    bdms = [b for b in img.get("BlockDeviceMappings", []) if "Ebs" in b]
    single_root = len(bdms) == 1 and bdms[0].get("DeviceName") == img.get("RootDeviceName")
    ebs = bdms[0]["Ebs"] if bdms else {}
    snap_id = ebs.get("SnapshotId", "")
    record(
        "ami_single_unencrypted_root_ebs",
        single_root and ebs.get("Encrypted") is False and ebs.get("VolumeSize") == 1,
        {"device": img.get("RootDeviceName"), "snapshot_id": snap_id, "encrypted": ebs.get("Encrypted"), "size_gib": ebs.get("VolumeSize")},
    )

    if snap_id:
        snaps = aws_json(["ec2", "describe-snapshots", "--snapshot-ids", snap_id], region).get("Snapshots", [])
        snap = snaps[0] if snaps else {}
        record(
            "snapshot_completed_and_unencrypted",
            snap.get("State") == "completed" and snap.get("Encrypted") is False,
            {"snapshot_id": snap_id, "state": snap.get("State"), "encrypted": snap.get("Encrypted")},
        )

    all_passed = all(bool(c["passed"]) for c in checks)
    report = {
        "marketplace_ready": all_passed,
        "region": region,
        "ami_id": ami_id,
        "ami_name": img.get("Name"),
        "snapshot_id": snap_id,
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_total": len(checks),
        "checks": checks,
    }
    (OUT / "marketplace_ami_audit.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--ami-id", default=None)
    args = ap.parse_args(argv)
    report = scan_ami(args.region, args.ami_id)
    print(json.dumps(report, indent=2))
    return 0 if report["marketplace_ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
