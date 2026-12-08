"""Saved vcsim models: what ``govc object.save`` leaves out.

Two fixes run on every saved model (tools/save-model.sh, through
scripts/finish_model.py), so a ``vcsim -load`` lab serves what a
freshly built one does:

* **The vCenter version.** vcsim always reports vCenter 6.5.0 in
  ``AboutInfo`` (govmomi v0.56.2 has no flag for it; ``-api-version``
  only changes the API version). ``-load`` takes ``AboutInfo`` from the
  model's saved ServiceInstance, so the version from env.yaml
  ``vcsim.version`` is written there.
* **The host storage systems.** ``object.save`` does not save the
  HostStorageSystem objects, so after ``-load`` every
  ``host.configManager.storageSystem`` points at nothing (govc
  host.storage.info fails; multipath, topology and the software-iSCSI
  flag disappear). Each host's saved ``config.storageDevice`` and
  ``config.fileSystemVolume`` hold the same data, so one
  HostStorageSystem per host is written from them.
"""

from __future__ import annotations

import re
from pathlib import Path

SERVICE_INSTANCE = "0000-ServiceInstance-ServiceInstance.xml"

# vcsim's own fullName: "VMware vCenter Server 6.5.0 build-5973321
# (govmomi simulator)". Only the version part is replaced; the build
# and the "(govmomi simulator)" marker (which tools such as preflight
# read to recognise a simulator) are kept.
_FULL_NAME = re.compile(r"(<fullName>VMware vCenter Server )[^ <]+( )")


class ModelError(Exception):
    """A saved model that cannot be stamped."""


def _replace_about_tag(about: str, tag: str, value: str) -> str:
    new, count = re.subn(rf"<{tag}>[^<]*</{tag}>", f"<{tag}>{value}</{tag}>", about, count=1)
    if count != 1:
        raise ModelError(f"<{tag}> not found in the saved AboutInfo")
    return new


def stamp_version(model_dir: str | Path, version: str) -> Path:
    """Make the saved model in ``model_dir`` report vCenter ``version``
    (``AboutInfo.version``, the version in ``fullName``, and
    ``licenseProductVersion`` as major.minor). The API version is left
    as saved: it comes from the environment's ``-api-version`` flag.
    Only the ``<about>`` block is touched — other objects in the file
    are not rewritten. Returns the ServiceInstance file's path."""
    path = Path(model_dir) / SERVICE_INSTANCE
    if not path.is_file():
        raise ModelError(f"{path} not found: is {model_dir} a model saved by govc object.save?")
    text = path.read_text(encoding="utf-8")
    match = re.search(r"<about>.*?</about>", text, flags=re.S)
    if match is None:
        raise ModelError(f"no <about> block in {path}")
    about = match.group(0)
    about = _replace_about_tag(about, "version", version)
    about, count = _FULL_NAME.subn(rf"\g<1>{version}\g<2>", about, count=1)
    if count != 1:
        raise ModelError(f"unexpected <fullName> in {path}")
    major_minor = ".".join(version.split(".")[:2])
    about = _replace_about_tag(about, "licenseProductVersion", major_minor)
    path.write_text(text[: match.start()] + about + text[match.end():], encoding="utf-8", newline="")
    return path


def saved_version(model_dir: str | Path) -> str | None:
    """The vCenter version a saved model reports, or None when the
    model or its AboutInfo is missing."""
    path = Path(model_dir) / SERVICE_INSTANCE
    if not path.is_file():
        return None
    match = re.search(r"<about>.*?<version>([^<]*)</version>", path.read_text(encoding="utf-8"), flags=re.S)
    return match.group(1) if match else None


_XSI = "http://www.w3.org/2001/XMLSchema-instance"
_HOST_FILE = re.compile(r"^(\d+)-HostSystem-(.+)\.xml$")
_STORAGE_REF = re.compile(r'<storageSystem type="HostStorageSystem">([^<]+)</storageSystem>')

# HostStorageSystem property <- the host config element holding the same data.
_STORAGE_PROPS = (
    ("storageDeviceInfo", "storageDevice", "HostStorageDeviceInfo"),
    ("fileSystemVolumeInfo", "fileSystemVolume", "HostFileSystemVolumeInfo"),
)


def add_storage_systems(model_dir: str | Path) -> int:
    """Write a HostStorageSystem object for every saved host whose
    storage system is missing from the model, copying the host's saved
    ``config.storageDevice`` / ``config.fileSystemVolume`` into its
    ``storageDeviceInfo`` / ``fileSystemVolumeInfo``. The file sorts
    after every saved object (prefix 9), so the loader has registered
    the host before it. Re-running replaces the files it wrote.
    Returns the number written."""
    model_dir = Path(model_dir)
    written = 0
    for host_file in sorted(model_dir.glob("*-HostSystem-*.xml")):
        match = _HOST_FILE.match(host_file.name)
        if match is None:
            continue
        text = host_file.read_text(encoding="utf-8")
        ref = _STORAGE_REF.search(text)
        if ref is None:
            continue
        storage_ref = ref.group(1)
        existing = [
            p for p in model_dir.glob(f"*-HostStorageSystem-{storage_ref}.xml")
            if not p.name.startswith("9")
        ]
        if existing:
            continue  # saved by govc after all: leave it alone
        props = []
        for prop, element, xsi_type in _STORAGE_PROPS:
            found = re.search(rf"<{element}>(.*?)</{element}>", text, flags=re.S)
            if found is None:
                raise ModelError(f"{host_file.name}: no config.{element} to copy")
            props.append(
                f"  <propSet>\n    <name>{prop}</name>\n"
                f'    <val xmlns:_XMLSchema-instance="{_XSI}" '
                f'_XMLSchema-instance:type="{xsi_type}">{found.group(1)}</val>\n'
                "  </propSet>\n"
            )
        out = model_dir / f"9{match.group(1)}-HostStorageSystem-{storage_ref}.xml"
        out.write_text(
            "<ObjectContent>\n"
            f'  <obj type="HostStorageSystem">{storage_ref}</obj>\n'
            + "".join(props)
            + "</ObjectContent>\n",
            encoding="utf-8",
            newline="",
        )
        written += 1
    return written
