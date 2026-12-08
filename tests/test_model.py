"""Offline tests for the vCenter version an environment reports:
env.yaml vcsim.version (vcsim_lab.config) and stamping it into a saved
model (vcsim_lab.model, scripts/finish_model.py)."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from vcsim_lab import config, model  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")

# The <about> block as govc object.save writes it from vcsim v0.56.2
# (started with -api-version 8.0.3), plus a DVS-style <version> outside
# it that must not be touched.
SERVICE_INSTANCE = """<?xml version="1.0" encoding="UTF-8"?>
<ObjectContent>
  <obj type="ServiceInstance">ServiceInstance</obj>
  <propSet>
    <name>content</name>
    <val>
      <about>
        <name>VMware vCenter Server</name>
        <fullName>VMware vCenter Server 6.5.0 build-5973321 (govmomi simulator)</fullName>
        <vendor>VMware, Inc.</vendor>
        <version>6.5.0</version>
        <build>5973321</build>
        <apiType>VirtualCenter</apiType>
        <apiVersion>8.0.3</apiVersion>
        <licenseProductName>VMware VirtualCenter Server</licenseProductName>
        <licenseProductVersion>6.0</licenseProductVersion>
      </about>
      <productInfo><version>6.5.0</version></productInfo>
    </val>
  </propSet>
</ObjectContent>
"""


def _model(tmp_path):
    d = tmp_path / "model" / "alpha"
    d.mkdir(parents=True)
    (d / model.SERVICE_INSTANCE).write_text(SERVICE_INSTANCE, encoding="utf-8")
    return d


def _write_env(root, name, **vcsim):
    env_dir = root / name
    env_dir.mkdir(parents=True)
    data = {"name": name, "port": 8989}
    if vcsim:
        data["vcsim"] = vcsim
    (env_dir / "env.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


def test_stamp_version_rewrites_only_about(tmp_path):
    d = _model(tmp_path)
    model.stamp_version(d, "8.0.3")
    text = (d / model.SERVICE_INSTANCE).read_text(encoding="utf-8")
    assert "<version>8.0.3</version>" in text
    assert "VMware vCenter Server 8.0.3 build-5973321 (govmomi simulator)" in text
    assert "<licenseProductVersion>8.0</licenseProductVersion>" in text
    # The API version, the build and other objects' versions are kept.
    assert "<apiVersion>8.0.3</apiVersion>" in text
    assert "<build>5973321</build>" in text
    assert "<productInfo><version>6.5.0</version></productInfo>" in text
    assert model.saved_version(d) == "8.0.3"


def test_stamp_version_is_repeatable(tmp_path):
    d = _model(tmp_path)
    model.stamp_version(d, "7.0.3")
    model.stamp_version(d, "8.0.2")
    assert model.saved_version(d) == "8.0.2"
    text = (d / model.SERVICE_INSTANCE).read_text(encoding="utf-8")
    assert "VMware vCenter Server 8.0.2 build-5973321" in text


def test_stamp_version_missing_model(tmp_path):
    with pytest.raises(model.ModelError, match="not found"):
        model.stamp_version(tmp_path / "nope", "8.0.3")
    assert model.saved_version(tmp_path / "nope") is None


def test_stamp_version_without_about(tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    (d / model.SERVICE_INSTANCE).write_text("<ObjectContent/>", encoding="utf-8")
    with pytest.raises(model.ModelError, match="no <about>"):
        model.stamp_version(d, "8.0.3")


def test_version_defaults_and_is_not_a_flag(tmp_path):
    _write_env(tmp_path, "alpha")
    env = config.load_environment("alpha", tmp_path)
    assert env.vcenter_version == "8.0.3"
    assert "-version" not in env.vcsim_args()
    assert "8.0.3" in env.vcsim_args()  # the -api-version value only
    assert env.vcsim_args().count("8.0.3") == 1


def test_version_from_env_yaml(tmp_path):
    _write_env(tmp_path, "alpha", version="7.0.3")
    assert config.load_environment("alpha", tmp_path).vcenter_version == "7.0.3"


@pytest.mark.parametrize("bad", ["8", "8.0", "v8.0.3", "8.0.3.0", 8, ""])
def test_version_must_be_a_vcenter_version(tmp_path, bad):
    _write_env(tmp_path, "alpha", version=bad)
    with pytest.raises(config.ConfigError, match="vcsim.version"):
        config.list_environments(tmp_path)


def test_real_environments_report_vcenter_8():
    for env in config.list_environments(os.path.join(ROOT, "environments")):
        assert env.vcenter_version.startswith("8."), env.name


def test_env_info_and_finish_script(tmp_path):
    out = subprocess.run(
        [sys.executable, "scripts/env_info.py", "--env", "dev"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr
    assert "ENV_VCENTER_VERSION=8.0.3" in out.stdout.splitlines()

    d = _model(tmp_path)
    stamped = subprocess.run(
        [sys.executable, "scripts/finish_model.py", "--env", "dev", "--model-dir", str(d)],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert stamped.returncode == 0, stamped.stderr
    assert model.saved_version(d) == "8.0.3"
    assert "0 host storage system(s) added" in stamped.stdout

    missing = subprocess.run(
        [sys.executable, "scripts/finish_model.py", "--env", "dev", "--model-dir", str(tmp_path / "x")],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert missing.returncode == 2
    assert "not found" in missing.stderr


# A saved HostSystem as govc object.save writes it (trimmed): the
# storage system reference, and config.storageDevice /
# config.fileSystemVolume with the xsi prefix declared on <val>.
HOST = """<ObjectContent>
  <obj type="HostSystem">host-27</obj>
  <propSet>
    <name>configManager</name>
    <val xmlns:_XMLSchema-instance="http://www.w3.org/2001/XMLSchema-instance" _XMLSchema-instance:type="HostConfigManager">
      <storageSystem type="HostStorageSystem">hoststoragesystem-25</storageSystem>
    </val>
  </propSet>
  <propSet>
    <name>config</name>
    <val xmlns:_XMLSchema-instance="http://www.w3.org/2001/XMLSchema-instance" _XMLSchema-instance:type="HostConfigInfo">
      <storageDevice>
        <hostBusAdapter _XMLSchema-instance:type="HostParallelScsiHba"><device>vmhba0</device></hostBusAdapter>
        <multipathInfo><lun><id>mpx.vmhba0:C0:T0:L0</id></lun></multipathInfo>
        <softwareInternetScsiEnabled>false</softwareInternetScsiEnabled>
      </storageDevice>
      <fileSystemVolume>
        <volumeTypeList>VMFS</volumeTypeList>
      </fileSystemVolume>
    </val>
  </propSet>
</ObjectContent>
"""


def test_add_storage_systems_copies_host_storage(tmp_path):
    (tmp_path / "0066-HostSystem-host-27.xml").write_text(HOST, encoding="utf-8")
    assert model.add_storage_systems(tmp_path) == 1
    out = tmp_path / "90066-HostStorageSystem-hoststoragesystem-25.xml"
    text = out.read_text(encoding="utf-8")
    assert '<obj type="HostStorageSystem">hoststoragesystem-25</obj>' in text
    assert "<name>storageDeviceInfo</name>" in text
    assert '_XMLSchema-instance:type="HostStorageDeviceInfo"' in text
    assert "<id>mpx.vmhba0:C0:T0:L0</id>" in text
    assert "<softwareInternetScsiEnabled>false</softwareInternetScsiEnabled>" in text
    assert "<name>fileSystemVolumeInfo</name>" in text
    assert "<volumeTypeList>VMFS</volumeTypeList>" in text
    # It sorts after every object govc saved (the host loads first).
    assert sorted(p.name for p in tmp_path.iterdir())[-1] == out.name
    # Re-running rewrites the same file, no duplicates.
    assert model.add_storage_systems(tmp_path) == 1
    assert len(list(tmp_path.glob("*-HostStorageSystem-*.xml"))) == 1


def test_add_storage_systems_keeps_a_saved_one(tmp_path):
    (tmp_path / "0066-HostSystem-host-27.xml").write_text(HOST, encoding="utf-8")
    (tmp_path / "0067-HostStorageSystem-hoststoragesystem-25.xml").write_text("<x/>", encoding="utf-8")
    assert model.add_storage_systems(tmp_path) == 0


def test_add_storage_systems_needs_the_host_config(tmp_path):
    host = HOST.replace("<fileSystemVolume>", "<other>").replace("</fileSystemVolume>", "</other>")
    (tmp_path / "0066-HostSystem-host-27.xml").write_text(host, encoding="utf-8")
    with pytest.raises(model.ModelError, match="config.fileSystemVolume"):
        model.add_storage_systems(tmp_path)
