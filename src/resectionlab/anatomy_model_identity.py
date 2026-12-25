"""Preserve model identity across audited non-inference source changes."""

from hashlib import file_digest, sha256
from pathlib import Path


LEGACY_POC_LAUNCHER_SHA = "081620aca0fd0f4fe3b9d9ceda541686743392d454b6beb5134c00e45de83e0a"
PRE_RECOVERY_LAUNCHER_SHA = "065caba2b0e2073b660f346913cd1bb073f9a5c00e0e439b92f1a9418156a756"
PRE_RECOVERY_SUPERVISOR_SHA = "b671b9ae08a1ee1f29051a2f60fa4ae69684b7d68ea3551393b4d3d220eb2003"
AUDITED_LAUNCHER_SHA = "37daaec45a62bc64ee64a5a0b89620a85883f5dede9e06d6640b68d067a124dc"
AUDITED_SUPERVISOR_SHA = "f4f43e1962894a14737298993e6ea01ca630dd45fb807237063f40f391fb5a0a"
AUDITED_CT_RECOVERY_SHA = "4a52194e8c722b8aa8660897da0406512f23dc10b9069100716b50b28113a2da"
# Adding CUDA left Metal and CPU inference unchanged: each file keeps the identity it had before.
BEFORE_CUDA = {
    "d26d185faabd969ee1a61f099e9610973342909d0efdd4f55c2008e390f27650": "37daaec45a62bc64ee64a5a0b89620a85883f5dede9e06d6640b68d067a124dc",  # poc_models.py
    "3ad708b13eff87aad112702cf19c06718983c9d381e553b5e642fd26a4b72660": "f4f43e1962894a14737298993e6ea01ca630dd45fb807237063f40f391fb5a0a",  # poc_worker_supervision.py
    "f6b07c74f36e283991b03896d8f4cb9714a2683213de740cf1125d3c517bbac1": "6593e2cca605d832298118eeda38a3db89f06e1c7a9bc4218d9f6321a4d0246b",  # anatomy_models.py
    "b2ebe7496ddfebc654f3c4e4dd39c04c0131cb655f9c5c7a847bde4d64d1183f": "228ca8ba264f2824c6f771121961df07cc232b895260a4aafeb1fc8fe7e1322a",  # anatomy_model_registry.py
    "53d11ff527e32b49bf55c0795aef390f1923f776d626c4791c277422590c1696": "824b26c9b2f815027cff8fe9fc72c5bd341e0138e58a5498507fa021220de23e",  # siam_worker.py
    "8e13fc3109b684a8898ae7b1acfd7275b35251d62345bb4cebaa4c8c2eeef83a": "adfac0694dc2d5d052f203767d0d600c8a910a95ed825d6912473f2917b26faa",  # anatomy_siam.py
    "86e9c3a92aa9cd381745235fe54ca93736f06f7702fe0a1f031b8dcc4260a309": "edddcfe7719708449c01d382469ef58a8fecd35404337e283e5dec9392b181ac",  # anatomy_brats.py
    "cb8525d31cdb88b1ad46ec6477f79c550b180208d449951600171ed47758d2dc": "b1ccd87c056b8ca3355f5ac651ec1d89fdd9b383fad62fd31b406aff28b7c226",  # head_segmentation.py
    "355304f11f02d35ca510b5418a42f4affcc15073e1422e8d5a15d4a6f5a868c0": "4967b028d28e5b3b58b36ab21b67c344b80b3847afd70816f1818357986b0b3d",  # poc_brats_inference.py
}


def before_cuda(checksum):
    return BEFORE_CUDA.get(checksum, checksum)


def _module_sha(name):
    with Path(__file__).with_name(name).open("rb") as stream:
        return before_cuda(file_digest(stream, "sha256").hexdigest())


def poc_worker_identity(launcher_sha256):
    launcher_sha256 = before_cuda(launcher_sha256)
    if launcher_sha256 == LEGACY_POC_LAUNCHER_SHA:
        return launcher_sha256
    supervisor = _module_sha("poc_worker_supervision.py")
    if (launcher_sha256, supervisor) == (PRE_RECOVERY_LAUNCHER_SHA, PRE_RECOVERY_SUPERVISOR_SHA):
        return LEGACY_POC_LAUNCHER_SHA
    recovery = _module_sha("poc_ct_recovery.py")
    # Only supervision and recovery changed. The actual model workers and
    # preprocessing are byte-identical. Unknown changes get fresh keys.
    if ((launcher_sha256, supervisor, recovery)
            == (AUDITED_LAUNCHER_SHA, AUDITED_SUPERVISOR_SHA, AUDITED_CT_RECOVERY_SHA)):
        return LEGACY_POC_LAUNCHER_SHA
    return sha256((launcher_sha256 + supervisor + recovery).encode("ascii")).hexdigest()


def retained_ct_runner(launcher_sha256, runner_sha256):
    """Accept the audited failed attempt and the current completion checkpoint."""
    return (runner_sha256 == LEGACY_POC_LAUNCHER_SHA
            and before_cuda(launcher_sha256) in {PRE_RECOVERY_LAUNCHER_SHA, AUDITED_LAUNCHER_SHA})


# The model runtime is identical across this admission-only pair. Crop metadata
# is backfilled separately, with its own key and without changing inferred arrays.
LEGACY_ADAPTER_SHA = "580eb66da25c2001c2960bdc1606ed9b2e1fc9a2472eac1112f1c3005f1f1cd8"
AUDITED_CROP_ADAPTER_SHA = "ea7076f62cf8c47dabb187e628c065c6f009a58a69bcc51721b5eb263c23c032"
AUDITED_CROP_HELPER_SHA = "2d8cd7f8c64bfafe2822f0eb7cbbd07fede6e1f316bb93ca43dd80f123d55901"


# The SIAM dispatch and multi-series scheduler leave inference for previously
# eligible jobs unchanged. Source series, model options and weights are still
# hashed separately. New SIAM runs retain both their adapter and worker hashes.
SIAM_DISPATCH_SHA = "6593e2cca605d832298118eeda38a3db89f06e1c7a9bc4218d9f6321a4d0246b"
MULTISERIES_REGISTRY_SHA = "66756f751cb8f85cc2f61664c971ac28f27349959c3519a66b2009eb8e140d7b"
PREVIOUS_REGISTRY_SHA = "c3e2d789fbc383e2e41f92ad26cf62a8045283794073ee156a6473b12ae2cbc6"


# Adding the opt-in four-channel stage leaves the existing inference paths unchanged.
BRATS_REGISTRY_SHA = "228ca8ba264f2824c6f771121961df07cc232b895260a4aafeb1fc8fe7e1322a"


def preparation_asset_identities(files):
    files = {role: before_cuda(checksum) for role, checksum in files.items()}
    identities = dict(files)
    if "brats_worker" not in files and files.get("registry") == BRATS_REGISTRY_SHA:
        identities["registry"] = MULTISERIES_REGISTRY_SHA
    if "poc_worker" in files:
        identities["poc_worker"] = poc_worker_identity(files["poc_worker"])
    if "siam_worker" not in files:
        if identities.get("registry") == MULTISERIES_REGISTRY_SHA:
            identities["registry"] = PREVIOUS_REGISTRY_SHA
        if files.get("adapter") == SIAM_DISPATCH_SHA:
            identities["adapter"] = AUDITED_CROP_ADAPTER_SHA
    if identities.get("adapter") == AUDITED_CROP_ADAPTER_SHA:
        crop = _module_sha("anatomy_tumor_coverage.py")
        identities["adapter"] = (LEGACY_ADAPTER_SHA if crop == AUDITED_CROP_HELPER_SHA
                                 else sha256((AUDITED_CROP_ADAPTER_SHA + crop).encode("ascii")).hexdigest())
    return identities
