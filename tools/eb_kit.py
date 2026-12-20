"""Create a deterministic diagnostic ZIP containing only approved source files."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import eb_release as eb


PLAN = Path(__file__).resolve().parents[1] / "references/eb-a556b-plan-v1.json"


def write_kit(path, module, readme):
    eb.require(module in ("eb_night", "eb_boot_check", "eb_panic_check", "eb_product_restore"), "Unknown kit")
    eb.load()
    files = {
        "__main__.py": f"from {module} import main\nraise SystemExit(main())\n".encode("ascii"),
        "README.txt": readme.encode(),
        "eb-beta1.json": eb.LOCK.read_bytes(),
    }
    modules = [module + ".py", "eb_runtime.py", "eb_release.py"]
    if module == "eb_panic_check":
        modules.extend(("eb_boot_check.py", "eb_android_evidence.py"))
    if module == "eb_product_restore":
        # It decides with the same checks as BootCheck, PanicCheck and the A556B plan.
        modules.extend(("eb_boot_check.py", "eb_panic_check.py", "eb_android_evidence.py", "eb_build_identity.py"))
        files[PLAN.name] = PLAN.read_bytes()
    for name in modules:
        files[name] = Path(__file__).with_name(name).read_bytes()
    with ZipFile(path, "x") as kit:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            kit.writestr(info, data.replace(b"\r\n", b"\n"), compress_type=ZIP_DEFLATED)
    return eb.file_hash(path)
