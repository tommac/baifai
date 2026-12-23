#!/usr/bin/env python3
"""AWS Marketplace Commercial Packaging & Catalog API Automation for BAIFAI OS + Beacon.

Modes:
  --check-seller     : Verify AWS account identity, AWS Marketplace Catalog API connectivity,
                       CloudFormation template validity (`aws cloudformation validate-template`),
                       `AWSMarketplaceAMIScan` IAM role status, and full AMI compliance (`verify_ami.py`).
  --render-changeset : Render `target/os-aws/marketplace-changeset.json` populated with the verified
                       ARM64 UEFI AMI ID, account ID, version title, and `AWSMarketplaceAMIScan` role ARN.
  --submit           : Submit `aws marketplace-catalog start-change-set` (requires explicit
                       `--confirm-commercial-release` flag after Seller Portal tax/banking registration).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

THIS_DIR = Path(__file__).resolve().parent
ROOT = THIS_DIR.parents[2]
OUT = ROOT / "target/os-aws"
sys.path.insert(0, str(THIS_DIR))

import verify_ami  # noqa: E402


def run_aws(args: list[str], region: str = "us-east-1") -> tuple[int, str, str]:
    cmd = ["aws", "--region", region, "--output", "json"] + args
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def check_seller_and_package(region: str, ami_id: str | None) -> dict:
    # 1. STS Caller Identity
    rc, out, err = run_aws(["sts", "get-caller-identity"], region)
    if rc != 0:
        raise RuntimeError(f"aws sts get-caller-identity failed: {err}")
    ident = json.loads(out)
    account_id = ident["Account"]

    # 2. Validate CloudFormation 1-Click template via AWS CloudFormation API
    cfn_path = THIS_DIR / "cloudformation.yaml"
    rc_cfn, out_cfn, err_cfn = run_aws(
        ["cloudformation", "validate-template", "--template-body", f"file://{cfn_path}"],
        region,
    )
    cfn_valid = rc_cfn == 0
    cfn_detail = json.loads(out_cfn) if cfn_valid else {"error": err_cfn}

    # 3. Check AWS Marketplace Catalog API connectivity (`AmiProduct`)
    rc_mp, out_mp, err_mp = run_aws(
        ["marketplace-catalog", "list-entities", "--catalog", "AWSMarketplace", "--entity-type", "AmiProduct"],
        "us-east-1",
    )
    mp_api_ok = rc_mp == 0
    existing_products = json.loads(out_mp).get("EntitySummaryList", []) if mp_api_ok else []

    # 4. Check `AWSMarketplaceAMIScan` IAM role
    role_spec = json.loads((THIS_DIR / "iam-marketplace-scan-role.json").read_text())
    role_name = role_spec["RoleName"]
    rc_role, out_role, _ = run_aws(["iam", "get-role", "--role-name", role_name], region)
    scan_role_exists = rc_role == 0
    scan_role_arn = (
        json.loads(out_role)["Role"]["Arn"]
        if scan_role_exists
        else f"arn:aws:iam::{account_id}:role/{role_name}"
    )

    # 5. Run full Marketplace AMI compliance audit
    ami_audit = verify_ami.scan_ami(region, ami_id)

    report = {
        "account_id": account_id,
        "caller_arn": ident["Arn"],
        "region": region,
        "ami_id": ami_audit["ami_id"],
        "ami_marketplace_compliant": ami_audit["marketplace_ready"],
        "cloudformation_template_valid": cfn_valid,
        "cloudformation_parameters": [p["ParameterKey"] for p in cfn_detail.get("Parameters", [])] if cfn_valid else [],
        "marketplace_catalog_api_accessible": mp_api_ok,
        "existing_ami_products": existing_products,
        "marketplace_scan_iam_role": {
            "role_name": role_name,
            "exists": scan_role_exists,
            "role_arn": scan_role_arn,
        },
        "remaining_portal_steps_for_public_sale": [
            "Complete AWS Marketplace Seller tax, banking, and public seller profile in AWS Marketplace Management Portal (if not yet enrolled as a paid seller).",
            "Upload 150x150 product logo to S3 HTTPS URL and pass --logo-url when rendering the final public changeset.",
            "Ensure IAM role AWSMarketplaceAMIScan exists (--ensure-scan-role) and run publish.py --submit --confirm-commercial-release.",
        ],
    }
    (OUT / "marketplace_readiness.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def render_changeset(
    region: str,
    ami_id: str | None,
    logo_url: str,
    docs_url: str,
    version_title: str,
) -> Path:
    rc, out, err = run_aws(["sts", "get-caller-identity"], region)
    if rc != 0:
        raise RuntimeError(err)
    account_id = json.loads(out)["Account"]
    build_report = json.loads((OUT / "build.json").read_text())
    if not ami_id:
        ami_id = json.loads((OUT / "ami.json").read_text())["ami_id"]

    tpl = (THIS_DIR / "product-changeset.json").read_text()
    rendered = (
        tpl.replace("__AMI_ID__", ami_id)
        .replace("__ACCOUNT_ID__", account_id)
        .replace("__ACCESS_ROLE_ARN__", f"arn:aws:iam::{account_id}:role/AWSMarketplaceAMIScan")
        .replace("__SELLER_LOGO_S3_HTTPS_URL__", logo_url)
        .replace("__PUBLIC_DOCS_HTTPS_URL__", docs_url)
        .replace("__VERSION_TITLE__", version_title)
        .replace("__EFI_SHA256__", build_report["efi"]["efi_sha256"][:16])
    )
    parsed = json.loads(rendered)
    dest = OUT / "marketplace-changeset.json"
    dest.write_text(json.dumps(parsed, indent=2) + "\n")
    return dest


def ensure_scan_role(region: str) -> str:
    spec = json.loads((THIS_DIR / "iam-marketplace-scan-role.json").read_text())
    role_name = spec["RoleName"]
    rc, out, _ = run_aws(["iam", "get-role", "--role-name", role_name], region)
    if rc == 0:
        return json.loads(out)["Role"]["Arn"]
    rc_c, out_c, err_c = run_aws(
        [
            "iam",
            "create-role",
            "--role-name",
            role_name,
            "--description",
            spec["Description"],
            "--assume-role-policy-document",
            json.dumps(spec["TrustPolicy"]),
            "--tags",
            "Key=Project,Value=BAIFAI-OS",
        ],
        region,
    )
    if rc_c != 0:
        raise RuntimeError(f"Failed creating {role_name}: {err_c}")
    role_arn = json.loads(out_c)["Role"]["Arn"]
    rc_a, _, err_a = run_aws(
        [
            "iam",
            "attach-role-policy",
            "--role-name",
            role_name,
            "--policy-arn",
            spec["ManagedPolicyArn"],
        ],
        region,
    )
    if rc_a != 0:
        raise RuntimeError(f"Failed attaching policy to {role_name}: {err_a}")
    return role_arn


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--ami-id", default=None)
    ap.add_argument("--check-seller", action="store_true", help="Run seller, CloudFormation, and AMI readiness audit")
    ap.add_argument("--render-changeset", action="store_true", help="Render concrete AmiProduct@1.0 changeset JSON")
    ap.add_argument("--ensure-scan-role", action="store_true", help="Create AWSMarketplaceAMIScan IAM role if absent")
    ap.add_argument("--submit", action="store_true", help="Submit StartChangeSet to AWS Marketplace Catalog API")
    ap.add_argument("--confirm-commercial-release", action="store_true", help="Explicit confirmation gate for --submit")
    ap.add_argument("--logo-url", default="https://example.com/baifai-os-logo-150x150.png")
    ap.add_argument("--docs-url", default="https://github.com/tommaciejewski/baifai")
    ap.add_argument("--version-title", default="2.0.0")
    args = ap.parse_args(argv)

    result: dict[str, object] = {}
    if args.ensure_scan_role:
        result["scan_role_arn"] = ensure_scan_role(args.region)
    if args.check_seller or not (args.render_changeset or args.submit or args.ensure_scan_role):
        result["readiness"] = check_seller_and_package(args.region, args.ami_id)
    if args.render_changeset or args.submit:
        cs_path = render_changeset(args.region, args.ami_id, args.logo_url, args.docs_url, args.version_title)
        result["rendered_changeset"] = str(cs_path)
    if args.submit:
        if not args.confirm_commercial_release:
            raise RuntimeError("Refusing to submit live AWS Marketplace commercial changeset without --confirm-commercial-release")
        cs_doc = json.loads((OUT / "marketplace-changeset.json").read_text())
        rc, out, err = run_aws(
            [
                "marketplace-catalog",
                "start-change-set",
                "--catalog",
                cs_doc["Catalog"],
                "--change-set-name",
                cs_doc["ChangeSetName"],
                "--change-set",
                json.dumps(cs_doc["ChangeSet"]),
            ],
            "us-east-1",
        )
        if rc != 0:
            raise RuntimeError(f"start-change-set failed: {err}")
        result["submitted_changeset"] = json.loads(out)

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
