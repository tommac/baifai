#!/usr/bin/env python3
"""Register a native ARM64 UEFI BAIFAI OS + Beacon AMI via AWS EBS Direct APIs and verify on EC2 Graviton.

Subcommands:
  - register-ami : Upload 1 GiB GPT+FAT32+BAIFAI-Store sparse snapshot blocks via `aws ebs`
                   and register a clean factory ARM64 UEFI AMI (`imds-support=v2.0`, `ena-support`).
  - verify-live  : Boot a real `t4g.nano` Graviton instance in an isolated security group,
                   capture hardware PL011 serial console logs, deploy a multi-page website over
                   live MCP (`POST /mcp`) + REST, cold-stop and cold-start the instance onto fresh
                   Nitro hardware, verify EBS NVMe persistence across reboot, save complete evidence
                   to `os/aws/live_aws_evidence.json`, and terminate the temporary test instance.
  - launch       : Launch a customer/developer BAIFAI OS + Beacon EC2 instance and optionally sync
                   a local website directory immediately on boot.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

THIS_DIR = Path(__file__).resolve().parent
ROOT = THIS_DIR.parents[1]
OUT = ROOT / "target/os-aws"
sys.path.insert(0, str(THIS_DIR))

import ai_configure  # noqa: E402
import disk  # noqa: E402

PROJECT_TAG = "BAIFAI-OS"
MANAGED_BY = "baifai-os-aws"
SG_NAME = "baifai-os-beacon-sg"


def aws_json(args: list[str], region: str) -> dict | list:
    cmd = ["aws", "--region", region, "--output", "json"] + args
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"AWS CLI failed ({' '.join(cmd)}):\n{res.stderr.strip()}")
    out = res.stdout.strip()
    return json.loads(out) if out else {}


def find_public_subnet(region: str) -> tuple[str, str]:
    """Select an isolated public subnet with an active Internet Gateway without touching named app VPCs."""
    # 1. Prefer account default VPC if one exists
    default_vpcs = aws_json(
        ["ec2", "describe-vpcs", "--filters", "Name=is-default,Values=true"], region
    ).get("Vpcs", [])
    candidate_vpcs = [v["VpcId"] for v in default_vpcs]

    # 2. Otherwise select an untagged general-purpose VPC with an active igw-* route
    if not candidate_vpcs:
        all_vpcs = aws_json(["ec2", "describe-vpcs"], region).get("Vpcs", [])
        for v in all_vpcs:
            tags = {t["Key"]: t["Value"] for t in (v.get("Tags") or [])}
            if not tags or tags.get("Project") == PROJECT_TAG:
                candidate_vpcs.append(v["VpcId"])

    for vpc_id in candidate_vpcs:
        rts = aws_json(
            ["ec2", "describe-route-tables", "--filters", f"Name=vpc-id,Values={vpc_id}"], region
        ).get("RouteTables", [])
        has_igw = any(
            str(r.get("GatewayId", "")).startswith("igw-") and r.get("State") == "active"
            for rt in rts
            for r in rt.get("Routes", [])
        )
        if not has_igw:
            continue
        subnets = aws_json(
            ["ec2", "describe-subnets", "--filters", f"Name=vpc-id,Values={vpc_id}"], region
        ).get("Subnets", [])
        pub = [s for s in subnets if s.get("MapPublicIpOnLaunch") and s.get("State") == "available"]
        pub.sort(key=lambda s: s.get("AvailabilityZone", ""))
        if pub:
            return vpc_id, pub[0]["SubnetId"]

    raise RuntimeError(f"No public subnet with an active Internet Gateway found in {region}")


def ensure_isolated_security_group(region: str, vpc_id: str) -> str:
    """Create or reuse dedicated `baifai-os-beacon-sg` (TCP :80 + ICMP Echo only)."""
    sgs = aws_json(
        [
            "ec2",
            "describe-security-groups",
            "--filters",
            f"Name=vpc-id,Values={vpc_id}",
            f"Name=group-name,Values={SG_NAME}",
        ],
        region,
    ).get("SecurityGroups", [])
    if sgs:
        sg = sgs[0]
        tags = {t["Key"]: t["Value"] for t in (sg.get("Tags") or [])}
        if tags.get("Project") != PROJECT_TAG:
            raise RuntimeError(f"Refusing to reuse existing non-BAIFAI security group {sg['GroupId']}")
        return sg["GroupId"]

    created = aws_json(
        [
            "ec2",
            "create-security-group",
            "--group-name",
            SG_NAME,
            "--description",
            "BAIFAI OS + Beacon Bare-Metal HTTP and MCP (TCP 80 + ICMP)",
            "--vpc-id",
            vpc_id,
            "--tag-specifications",
            f"ResourceType=security-group,Tags=[{{Key=Name,Value={SG_NAME}}},{{Key=Project,Value={PROJECT_TAG}}},{{Key=ManagedBy,Value={MANAGED_BY}}}]",
        ],
        region,
    )
    sg_id = created["GroupId"]
    aws_json(
        [
            "ec2",
            "authorize-security-group-ingress",
            "--group-id",
            sg_id,
            "--ip-permissions",
            json.dumps(
                [
                    {
                        "IpProtocol": "tcp",
                        "FromPort": 80,
                        "ToPort": 80,
                        "IpRanges": [{"CidrIp": "0.0.0.0/0", "Description": "Beacon HTTP and MCP"}],
                    },
                    {
                        "IpProtocol": "icmp",
                        "FromPort": 8,
                        "ToPort": -1,
                        "IpRanges": [{"CidrIp": "0.0.0.0/0", "Description": "ICMP Echo Ping"}],
                    },
                ]
            ),
        ],
        region,
    )
    return sg_id


def register_ami(region: str, name_prefix: str = "baifai-os-2.0-beacon-arm64", reuse_snapshot_id: str | None = None) -> dict:
    build_report = json.loads((OUT / "build.json").read_text())
    efi_bytes = (OUT / "BOOTAA64.EFI").read_bytes()
    efi_sha = hashlib.sha256(efi_bytes).hexdigest()
    if efi_sha != build_report["efi"]["efi_sha256"]:
        raise RuntimeError("BOOTAA64.EFI SHA-256 does not match target/os-aws/build.json")
    if build_report["efi"]["c_bytes"] != 0 or build_report["efi"]["rust_bytes"] != 0:
        raise RuntimeError("Impure build rejected: c_bytes and rust_bytes must both be 0")

    license_bytes = (ROOT / "LICENSE").read_bytes()
    sparse_blocks = disk.build_ebs_1gib_blocks(efi_bytes, license_bytes)

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    short_sha = efi_sha[:12]
    ami_name = f"{name_prefix}-{short_sha}-{ts}"
    desc = f"BAIFAI OS 2.0 + Beacon Webserver (Pure BAIFAI ARM64 UEFI, 0B C, 0B Rust, {short_sha})"

    block_digests: dict[str, str] = {
        str(b_idx): hashlib.sha256(b_data).hexdigest() for b_idx, b_data in sparse_blocks.items()
    }
    if reuse_snapshot_id:
        snap_id = reuse_snapshot_id
        print(f"[1-3/4] Reusing completed EBS snapshot {snap_id}...", file=sys.stderr)
    else:
        print(f"[1/4] Starting 1 GiB EBS snapshot in {region} ({len(sparse_blocks)} sparse 512 KiB blocks)...", file=sys.stderr)
        snap_start = aws_json(
            [
                "ebs",
                "start-snapshot",
                "--volume-size",
                "1",
                "--description",
                desc,
                "--tags",
                f"Key=Name,Value={ami_name}",
                f"Key=Project,Value={PROJECT_TAG}",
                f"Key=ManagedBy,Value={MANAGED_BY}",
                f"Key=EfiSha256,Value={efi_sha}",
                f"Key=ProgramId,Value={build_report['program_id']}",
            ],
            region,
        )
        snap_id = snap_start["SnapshotId"]

        print(f"[2/4] Uploading {len(sparse_blocks)} SHA-256 verified blocks to {snap_id}...", file=sys.stderr)
        with tempfile.TemporaryDirectory() as td:
            tp = Path(td)
            for b_idx, b_data in sparse_blocks.items():
                raw_digest = hashlib.sha256(b_data).digest()
                b64_digest = base64.b64encode(raw_digest).decode("ascii")
                blk_file = tp / f"blk_{b_idx}.bin"
                blk_file.write_bytes(b_data)
                aws_json(
                    [
                        "ebs",
                        "put-snapshot-block",
                        "--snapshot-id",
                        snap_id,
                        "--block-index",
                        str(b_idx),
                        "--block-data",
                        str(blk_file),
                        "--data-length",
                        str(len(b_data)),
                        "--checksum",
                        b64_digest,
                        "--checksum-algorithm",
                        "SHA256",
                    ],
                    region,
                )

        aws_json(
            [
                "ebs",
                "complete-snapshot",
                "--snapshot-id",
                snap_id,
                "--changed-blocks-count",
                str(len(sparse_blocks)),
            ],
            region,
        )

        print(f"[3/4] Waiting for EBS snapshot {snap_id} completion...", file=sys.stderr)
        deadline = time.monotonic() + 240.0
        while time.monotonic() < deadline:
            snaps = aws_json(["ec2", "describe-snapshots", "--snapshot-ids", snap_id], region).get("Snapshots", [])
            state = snaps[0]["State"] if snaps else "pending"
            if state == "completed":
                break
            if state == "error":
                raise RuntimeError(f"Snapshot {snap_id} entered error state: {snaps[0]}")
            time.sleep(3.0)
        else:
            raise RuntimeError(f"Timed out waiting for snapshot {snap_id} to complete")

    print(f"[4/4] Registering ARM64 UEFI Graviton AMI {ami_name}...", file=sys.stderr)
    bdm = [
        {
            "DeviceName": "/dev/xvda",
            "Ebs": {
                "SnapshotId": snap_id,
                "VolumeSize": 1,
                "VolumeType": "gp3",
                "DeleteOnTermination": True,
            },
        }
    ]
    reg = aws_json(
        [
            "ec2",
            "register-image",
            "--name",
            ami_name,
            "--description",
            desc,
            "--architecture",
            "arm64",
            "--virtualization-type",
            "hvm",
            "--boot-mode",
            "uefi",
            "--ena-support",
            "--imds-support",
            "v2.0",
            "--root-device-name",
            "/dev/xvda",
            "--block-device-mappings",
            json.dumps(bdm),
            "--tag-specifications",
            (
                f"ResourceType=image,Tags=["
                f"{{Key=Name,Value={ami_name}}},"
                f"{{Key=Project,Value={PROJECT_TAG}}},"
                f"{{Key=ManagedBy,Value={MANAGED_BY}}},"
                f"{{Key=ProgramId,Value={build_report['program_id']}}},"
                f"{{Key=EfiSha256,Value={efi_sha}}},"
                f"{{Key=ZeroCRust,Value=true}}]"
            ),
        ],
        region,
    )
    ami_id = reg["ImageId"]

    # Wait until AMI state is available
    for _ in range(40):
        imgs = aws_json(["ec2", "describe-images", "--image-ids", ami_id], region).get("Images", [])
        if imgs and imgs[0].get("State") == "available":
            break
        time.sleep(2.0)

    record = {
        "region": region,
        "ami_id": ami_id,
        "ami_name": ami_name,
        "snapshot_id": snap_id,
        "architecture": "arm64",
        "boot_mode": "uefi",
        "virtualization_type": "hvm",
        "ena_support": True,
        "imds_support": "v2.0",
        "volume_size_gib": 1,
        "sparse_blocks_uploaded": len(sparse_blocks),
        "sparse_block_indices": [int(k) for k in block_digests],
        "sparse_block_sha256": block_digests,
        "efi_sha256": efi_sha,
        "program_id": build_report["program_id"],
        "compiler_sha256": build_report["compiler_sha256"],
        "c_bytes": 0,
        "rust_bytes": 0,
        "registered_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    (OUT / "ami.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def wait_instance_state(region: str, instance_id: str, target_state: str, timeout_sec: float = 180.0) -> dict:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        res = aws_json(["ec2", "describe-instances", "--instance-ids", instance_id], region)
        inst = res["Reservations"][0]["Instances"][0]
        st = inst["State"]["Name"]
        if st == target_state:
            if target_state != "running" or inst.get("PublicIpAddress"):
                return inst
        time.sleep(3.0)
    raise RuntimeError(f"Timed out waiting for {instance_id} to enter {target_state}")


def poll_console_output(region: str, instance_id: str, expected_substr: str, timeout_sec: float = 45.0) -> str:
    deadline = time.monotonic() + timeout_sec
    latest_text = ""
    while time.monotonic() < deadline:
        res = aws_json(["ec2", "get-console-output", "--instance-id", instance_id, "--latest"], region)
        out = res.get("Output", "")
        if not out:
            res2 = aws_json(["ec2", "get-console-output", "--instance-id", instance_id], region)
            out = res2.get("Output", "")
        if out:
            latest_text = out
            if expected_substr in out:
                return out
        time.sleep(4.0)
    return latest_text


def build_sample_customer_website(dest: Path, instance_id: str) -> dict[str, str]:
    """Create a rich multi-page customer website (HTML + >3.5 KiB CSS + SVG + binary PNG) to deploy over MCP."""
    (dest / "pricing").mkdir(parents=True, exist_ok=True)
    (dest / "assets").mkdir(parents=True, exist_ok=True)

    (dest / "index.html").write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>BAIFAI OS Cloud — Live on AWS Graviton</title>
  <link rel="stylesheet" href="/assets/site.css">
</head>
<body>
  <header class="hero">
    <img src="/assets/badge.svg" alt="BAIFAI OS Badge" width="48" height="48">
    <h1>Pure BAIFAI Operating System + Beacon Webserver</h1>
    <p>Running bare-metal on AWS Graviton (<code>{instance_id}</code>) with 0 bytes of C and 0 bytes of Rust.</p>
    <nav><a href="/pricing/">View Pricing</a> · <a href="/.well-known/baifai.json">Discovery Manifest</a></nav>
  </header>
</body>
</html>
""",
        encoding="utf-8",
    )

    (dest / "pricing/index.html").write_text(
        """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>BAIFAI OS on AWS — Instance Tiers</title>
  <link rel="stylesheet" href="/assets/site.css">
</head>
<body>
  <main class="card">
    <h1>BAIFAI OS + Beacon AWS Instance Tiers</h1>
    <ul>
      <li><strong>t4g.nano / t4g.micro</strong> — Personal sites, docs, &amp; MCP-managed landing pages</li>
      <li><strong>c7g.medium / c7g.large</strong> — High-throughput bare-metal Beacon static &amp; API edge</li>
    </ul>
    <p><a href="/">Back to Home</a></p>
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )

    (dest / "404.html").write_text(
        """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>404 — BAIFAI OS Live</title></head>
<body><h1>Custom 404 — Configured Remotely via MCP</h1><p><a href="/">Home</a></p></body>
</html>
""",
        encoding="utf-8",
    )

    # Multi-segment (>3.5 KiB) stylesheet exercising multi-packet TCP RX & TX windowing on real AWS Nitro ENA!
    css_rules = [
        ":root{--bg:#070b18;--fg:#eef4ff;--accent:#38bdf8;--card:#101935}",
        "body{margin:0;font-family:system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--fg);line-height:1.6}",
        ".hero,.card{max-width:52rem;margin:3rem auto;padding:2.5rem;background:var(--card);border-radius:16px;border:1px solid #233567}",
        "a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}",
    ]
    for idx in range(1, 95):
        css_rules.append(f".bf-grid-{idx}{{display:grid;gap:{idx % 5 + 1}rem;padding:{idx % 4}px}}")
    (dest / "assets/site.css").write_text("\n".join(css_rules) + "\n", encoding="utf-8")

    (dest / "assets/badge.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<rect width="64" height="64" rx="14" fill="#0ea5e9"/>'
        '<text x="32" y="41" font-size="24" text-anchor="middle" fill="#fff" font-family="monospace">BF</text>'
        "</svg>\n",
        encoding="utf-8",
    )

    # Valid binary 1x1 PNG (67 bytes with NULs & high bits) exercising binary REST PUT + NVMe persistence
    png_1x1 = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )
    (dest / "assets/icon.png").write_bytes(png_1x1)

    return {
        "/" + p.relative_to(dest).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(dest.rglob("*"))
        if p.is_file()
    }


def verify_live(region: str, ami_id: str | None = None, instance_type: str = "t4g.nano", keep_running: bool = False) -> dict:
    if not ami_id:
        ami_meta = json.loads((OUT / "ami.json").read_text())
        ami_id = ami_meta["ami_id"]

    vpc_id, subnet_id = find_public_subnet(region)
    sg_id = ensure_isolated_security_group(region, vpc_id)

    print(f"[LIVE 1/6] Launching {instance_type} from {ami_id} in {subnet_id} ({sg_id})...", file=sys.stderr)
    run_res = aws_json(
        [
            "ec2",
            "run-instances",
            "--image-id",
            ami_id,
            "--instance-type",
            instance_type,
            "--subnet-id",
            subnet_id,
            "--security-group-ids",
            sg_id,
            "--associate-public-ip-address",
            "--metadata-options",
            "HttpTokens=required,HttpEndpoint=enabled,HttpPutResponseHopLimit=1",
            "--tag-specifications",
            (
                f"ResourceType=instance,Tags=["
                f"{{Key=Name,Value=baifai-os-beacon-live-verify}},"
                f"{{Key=Project,Value={PROJECT_TAG}}},"
                f"{{Key=ManagedBy,Value={MANAGED_BY}}}]"
            ),
        ],
        region,
    )
    instance_id = run_res["Instances"][0]["InstanceId"]

    try:
        inst = wait_instance_state(region, instance_id, "running")
        pub_ip_boot1 = inst["PublicIpAddress"]
        priv_ip_boot1 = inst.get("PrivateIpAddress", "")
        print(f"[LIVE 2/6] Instance {instance_id} running at http://{pub_ip_boot1} — waiting for bare-metal Beacon...", file=sys.stderr)

        client = ai_configure.BaifaiAwsClient(f"http://{pub_ip_boot1}", token=instance_id, timeout=10.0)
        health_boot1 = client.wait_ready(timeout_sec=90.0, poll_sec=2.0)
        print(f"[LIVE 2/6] Bare-metal BAIFAI OS responded! {json.dumps(health_boot1)}", file=sys.stderr)

        # Verify public discovery, default Beacon routes, and auth guards
        disc = client.discover()
        if health_boot1.get("c_bytes") != 0 or health_boot1.get("rust_bytes") != 0 or not health_boot1.get("gen2_verified"):
            raise RuntimeError(f"Unexpected health telemetry: {health_boot1}")
        if health_boot1.get("instance_id") != instance_id:
            raise RuntimeError(f"IMDSv2 instance_id mismatch: expected {instance_id}, got {health_boot1.get('instance_id')}")
        if not health_boot1.get("nvme_ready"):
            raise RuntimeError(f"Bare-metal NVMe controller did not initialize: {health_boot1}")

        # Verify unauthenticated and wrong-token MCP calls return 401
        unauth_client = ai_configure.BaifaiAwsClient(f"http://{pub_ip_boot1}", token="wrong-token-12345")
        st_401, _, _ = unauth_client.request(
            "POST",
            "/mcp",
            body=b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"baifai_commit","arguments":{}}}',
            headers={"Content-Type": "application/json"},
            auth=True,
        )
        if st_401 != 401:
            raise RuntimeError(f"Expected 401 for wrong bearer token, got {st_401}")

        # Verify MCP initialize & 8 tools
        mcp_init = client.mcp_initialize()
        mcp_tools = client.mcp_list_tools()
        if len(mcp_tools) != 8:
            raise RuntimeError(f"Expected 8 MCP tools, got {len(mcp_tools)}")

        print(f"[LIVE 3/6] Deploying custom multi-page website over live MCP + REST to {instance_id}...", file=sys.stderr)
        with tempfile.TemporaryDirectory() as td:
            site_dir = Path(td)
            expected_hashes = build_sample_customer_website(site_dir, instance_id)
            sync_report = client.sync_directory(site_dir, prune=True, csp_strict=True, cache_mode=2, verify_live=True)

        # Verify directory 301 redirect (/pricing -> /pricing/) and custom /404.html on missing route
        st_301, hdrs_301, _ = client.request("GET", "/pricing")
        if st_301 != 301 or hdrs_301.get("location") != "/pricing/":
            raise RuntimeError(f"Expected 301 -> /pricing/, got {st_301} ({hdrs_301})")
        st_404, hdrs_404, body_404 = client.request("GET", "/does-not-exist")
        if st_404 != 404 or b"Configured Remotely via MCP" not in body_404:
            raise RuntimeError(f"Expected custom 404 page, got {st_404}")

        _, _, raw_pre_reboot = client.request("GET", "/_baifai/health")
        health_pre_reboot = json.loads(raw_pre_reboot.decode("utf-8"))
        pre_reboot_reqs = int(health_pre_reboot.get("http_requests", 0))

        print(f"[LIVE 4/6] Force-stopping {instance_id} (pre-reboot http_requests={pre_reboot_reqs}, nvme_commits={health_pre_reboot.get('nvme_commits')}) to test cold power-off EBS NVMe persistence...", file=sys.stderr)
        aws_json(["ec2", "stop-instances", "--force", "--instance-ids", instance_id], region)
        wait_instance_state(region, instance_id, "stopped", timeout_sec=450.0)
        console_boot1 = poll_console_output(region, instance_id, "[BEACON] Live on TCP :80", timeout_sec=30.0)

        print(f"[LIVE 5/6] Cold-starting {instance_id} onto fresh Graviton hardware...", file=sys.stderr)
        aws_json(["ec2", "start-instances", "--instance-ids", instance_id], region)
        inst2 = wait_instance_state(region, instance_id, "running", timeout_sec=240.0)
        pub_ip_boot2 = inst2["PublicIpAddress"]

        client2 = ai_configure.BaifaiAwsClient(f"http://{pub_ip_boot2}", token=instance_id, timeout=10.0)
        health_boot2 = client2.wait_ready(timeout_sec=120.0, poll_sec=2.0)
        print(f"[LIVE 5/6] Cold reboot live at http://{pub_ip_boot2}! {json.dumps(health_boot2)}", file=sys.stderr)

        if health_boot2.get("active_bank") != 1 or health_boot2.get("generation") != 1:
            raise RuntimeError(f"Expected NVMe bank=1 generation=1 after cold reboot, got {health_boot2}")
        if health_boot2.get("instance_id") != instance_id or health_boot2.get("auth_mode") != 1:
            raise RuntimeError(f"Expected IMDSv2 instance_id={instance_id} and auth_mode=1 on cold reboot, got {health_boot2}")

        # Verify authenticated MCP tool access ALSO works immediately after cold reboot!
        boot2_catalog = client2.list_files()
        if len(boot2_catalog) != len(expected_hashes):
            raise RuntimeError(f"Post-reboot MCP catalog count mismatch: {boot2_catalog}")

        # Verify every single uploaded file (HTML, CSS, SVG, binary PNG) survived cold power-off bit-for-bit!
        persisted_hashes: dict[str, str] = {}
        for route, exp_sha in expected_hashes.items():
            exp_st = 404 if route == "/404.html" else 200
            st, _, raw = client2.request("GET", route)
            got_sha = hashlib.sha256(raw).hexdigest()
            if st != exp_st or got_sha != exp_sha:
                raise RuntimeError(f"Post-reboot persistence mismatch on {route}: HTTP {st}, {got_sha} != {exp_sha}")
            persisted_hashes[route] = got_sha

        console_boot2 = poll_console_output(region, instance_id, "[NVME] Persistent storage bank=1 gen=1", timeout_sec=25.0)

        evidence = {
            "verified_at_utc": datetime.now(timezone.utc).isoformat(),
            "region": region,
            "ami_id": ami_id,
            "instance_id": instance_id,
            "instance_type": instance_type,
            "vpc_id": vpc_id,
            "subnet_id": subnet_id,
            "security_group_id": sg_id,
            "boot1": {
                "public_ip": pub_ip_boot1,
                "private_ip": priv_ip_boot1,
                "health": health_boot1,
                "well_known": disc["well_known"],
                "mcp_server_info": mcp_init.get("serverInfo"),
                "mcp_tools": [t["name"] for t in mcp_tools],
                "unauth_guard_http_status": st_401,
                "dir_redirect_301": {"status": st_301, "location": hdrs_301.get("location")},
                "custom_404_verified": True,
                "sync_report": sync_report,
                "serial_console": console_boot1,
            },
            "cold_reboot_boot2": {
                "public_ip": pub_ip_boot2,
                "health": health_boot2,
                "persisted_file_sha256": persisted_hashes,
                "all_files_matched_pre_reboot": persisted_hashes == expected_hashes,
                "serial_console": console_boot2,
            },
            "instance_terminated_after_verify": not keep_running,
        }
    except Exception as exc:
        print(f"[DIAG] Live verification failed ({exc}); polling EC2 serial console before cleanup...", file=sys.stderr)
        diag_console = poll_console_output(region, instance_id, "___NEVER___", timeout_sec=20.0)
        print(f"[DIAG] EC2 Serial Console ({instance_id}):\n{diag_console}", file=sys.stderr)
        raise
    finally:
        if not keep_running:
            print(f"[LIVE 6/6] Terminating temporary verification instance {instance_id}...", file=sys.stderr)
            aws_json(["ec2", "terminate-instances", "--instance-ids", instance_id], region)

    evidence_path = THIS_DIR / "live_aws_evidence.json"
    evidence_path.write_text(json.dumps(evidence, indent=2) + "\n")
    return evidence


def launch_customer_instance(
    region: str,
    ami_id: str | None,
    instance_type: str,
    name: str,
    custom_token: str | None,
    sync_dir: Path | None,
) -> dict:
    if not ami_id:
        ami_id = json.loads((OUT / "ami.json").read_text())["ami_id"]
    vpc_id, subnet_id = find_public_subnet(region)
    sg_id = ensure_isolated_security_group(region, vpc_id)

    cmd = [
        "ec2",
        "run-instances",
        "--image-id",
        ami_id,
        "--instance-type",
        instance_type,
        "--subnet-id",
        subnet_id,
        "--security-group-ids",
        sg_id,
        "--associate-public-ip-address",
        "--metadata-options",
        "HttpTokens=required,HttpEndpoint=enabled,HttpPutResponseHopLimit=1",
        "--tag-specifications",
        (
            f"ResourceType=instance,Tags=["
            f"{{Key=Name,Value={name}}},"
            f"{{Key=Project,Value={PROJECT_TAG}}},"
            f"{{Key=ManagedBy,Value={MANAGED_BY}}}]"
        ),
    ]
    if custom_token:
        cmd.extend(["--user-data", f"BAIFAI_TOKEN={custom_token}\n"])

    run_res = aws_json(cmd, region)
    instance_id = run_res["Instances"][0]["InstanceId"]
    inst = wait_instance_state(region, instance_id, "running")
    pub_ip = inst["PublicIpAddress"]
    active_tok = custom_token or instance_id

    client = ai_configure.BaifaiAwsClient(f"http://{pub_ip}", token=active_tok)
    health = client.wait_ready(timeout_sec=180.0)
    sync_res = client.sync_directory(sync_dir) if sync_dir else None

    return {
        "instance_id": instance_id,
        "instance_type": instance_type,
        "ami_id": ami_id,
        "public_ip": pub_ip,
        "website_url": f"http://{pub_ip}/",
        "mcp_endpoint": f"http://{pub_ip}/mcp",
        "discovery_url": f"http://{pub_ip}/.well-known/baifai.json",
        "auth_mode": "user_data_token" if custom_token else "imdsv2_instance_id",
        "health": health,
        "synced_site": sync_res,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--region", default="us-east-1", help="AWS region (default: us-east-1)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_reg = sub.add_parser("register-ami", help="Upload 1 GiB EBS snapshot blocks and register ARM64 UEFI AMI")
    p_reg.add_argument("--name-prefix", default="baifai-os-2.0-beacon-arm64")
    p_reg.add_argument("--reuse-snapshot-id", default=None)

    p_ver = sub.add_parser("verify-live", help="Boot real Graviton EC2 instance, verify MCP deploy + cold reboot NVMe")
    p_ver.add_argument("--ami-id", default=None)
    p_ver.add_argument("--instance-type", default="t4g.nano")
    p_ver.add_argument("--keep-running", action="store_true")

    p_run = sub.add_parser("launch", help="Launch a live BAIFAI OS + Beacon EC2 instance")
    p_run.add_argument("--ami-id", default=None)
    p_run.add_argument("--instance-type", default="t4g.nano")
    p_run.add_argument("--name", default="baifai-os-beacon")
    p_run.add_argument("--token", default=None, help="Optional initial BAIFAI_TOKEN passed via User-Data")
    p_run.add_argument("--sync-dir", type=Path, default=None, help="Optional local website folder to deploy on boot")

    args = ap.parse_args(argv)
    if args.cmd == "register-ami":
        out = register_ami(args.region, name_prefix=args.name_prefix, reuse_snapshot_id=args.reuse_snapshot_id)
    elif args.cmd == "verify-live":
        out = verify_live(args.region, ami_id=args.ami_id, instance_type=args.instance_type, keep_running=args.keep_running)
    elif args.cmd == "launch":
        out = launch_customer_instance(
            args.region,
            ami_id=args.ami_id,
            instance_type=args.instance_type,
            name=args.name,
            custom_token=args.token,
            sync_dir=args.sync_dir,
        )
    else:
        raise RuntimeError(f"Unknown command {args.cmd}")

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
