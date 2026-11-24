"""Migration-relevant lab dimensions (entry 28): boot-disk controller
types, Linux initramfs virtio state, static IP / DHCP + manual MACs,
snapshot consolidation need, and CPU topology + reservations.

Offline tests — no vCenter needed. Run from the project root:

    python -m pytest tests/ -q
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pyVmomi import vim  # noqa: E402

from vcsim_lab import config, devices, query, specs, verify  # noqa: E402

LAB = os.path.join(os.path.dirname(__file__), "..", "environments", "default", "vms.yaml")

MINIMAL_VM = {
    "name": "x",
    "guest_id": "ubuntu64Guest",
    "firmware": "efi",
    "disks": [{"size_gb": 10}],
    "nics": [{"network": "prod"}],
}


def _load_vm(**overrides):
    raw = dict(MINIMAL_VM)
    raw.update(overrides)
    return config._load_vm(raw, [])


def _vm_spec(**overrides):
    base = dict(
        name="test-vm",
        guest_id="ubuntu64Guest",
        cpus=4,
        cores_per_socket=2,
        memory_mb=8192,
        hardware_version="vmx-20",
        firmware="efi",
        disks=[config.DiskSpec(size_gb=100, controller="pvscsi", datastore="LocalDS_0")],
        nics=[config.NicSpec(network="prod", type="vmxnet3")],
        boot_order=["disk"],
    )
    base.update(overrides)
    return config.VmSpec(**base)


def _refs():
    net = MagicMock(spec=vim.Network)
    net.name = "VM Network"
    return specs.ResolvedRefs(
        folder=MagicMock(), resource_pool=MagicMock(), datastores={},
        networks={"prod": net}, network_types={"prod": "standard"},
    )


def _extra(cfg):
    return {o.key: o.value for o in (cfg.extraConfig or [])}


def _live(**overrides):
    base = {
        "name": "test-vm",
        "guest_id": "ubuntu64Guest",
        "cpus": 4,
        "cores_per_socket": 2,
        "memory_mb": 8192,
        "firmware": "efi",
        "hardware_version": "vmx-20",
        "power": "poweredOn",
        "boot_order": ["disk"],
        "template": False,
        "vapp": None,
        "disks": [
            {
                "capacity_gb": 100, "datastore": "LocalDS_0", "thin": True,
                "disk_mode": "persistent", "backing": "vmdk", "shared": False,
                "rdm_compatibility": None, "controller": "pvscsi",
            }
        ],
        "nics": [
            {
                "label": "Network adapter 1", "index": 0,
                "type": "vim.vm.device.VirtualVmxnet3",
                "mac": "00:0c:29:aa:bb:cc", "address_type": "generated",
                "ip_mode": None,
            }
        ],
        "cdrom": False,
        "video_3d": False,
        "tpm": False,
        "secure_boot": False,
        "gpus": [],
        "cbt": True,
        "boot_delay_ms": 0,
        "tools_status": "toolsOk",
        "disk_enable_uuid": True,
        "initramfs_virtio": True,
        "consolidation_needed": False,
        "cpu_reservation_mhz": 0,
        "memory_reservation_mb": 0,
    }
    base.update(overrides)
    return base


def _assigned(**overrides):
    base = dict(
        cbt=True, power_state="poweredOn", fast_boot=True,
        tools_status="toolsOk", disk_enable_uuid=True,
    )
    base.update(overrides)
    return config.ResolvedAssignment(**base)


def _mock_vm(extra_config=(), hw_devices=(), cpu_alloc=None, mem_alloc=None):
    vm = MagicMock()
    vm.name = "test-vm"
    vm.config.files.vmPathName = "[LocalDS_0] test-vm/test-vm.vmx"
    vm.config.hardware.device = list(hw_devices)
    vm.config.hardware.numCPU = 8
    vm.config.hardware.numCoresPerSocket = 2
    vm.config.hardware.memoryMB = 32768
    vm.config.guestId = "rhel9_64Guest"
    vm.config.guestFullName = "Red Hat Enterprise Linux 9 (64-bit)"
    vm.config.annotation = ""
    vm.config.version = "vmx-20"
    vm.config.firmware = "efi"
    vm.config.template = False
    vm.config.bootOptions = None
    vm.config.vAppConfig = None
    vm.config.extraConfig = [
        SimpleNamespace(key=k, value=v) for k, v in extra_config
    ]
    vm.config.cpuHotAddEnabled = False
    vm.config.memoryHotAddEnabled = False
    vm.config.nestedHVEnabled = False
    vm.config.changeTrackingEnabled = True
    vm.config.cpuAllocation = cpu_alloc
    vm.config.memoryAllocation = mem_alloc
    vm.datastore = []
    return vm


def _controller(cls, key):
    ctrl = cls()
    ctrl.key = key
    return ctrl


def _disk(key, controller_key, label="Hard disk 1"):
    disk = vim.vm.device.VirtualDisk()
    disk.key = key
    disk.controllerKey = controller_key
    disk.unitNumber = 0
    disk.capacityInKB = 100 * 1024 * 1024
    info = vim.Description()
    info.label = label
    disk.deviceInfo = info
    flat = vim.vm.device.VirtualDisk.FlatVer2BackingInfo()
    flat.diskMode = "persistent"
    flat.thinProvisioned = True
    flat.fileName = "[LocalDS_0] test-vm/test-vm.vmdk"
    disk.backing = flat
    return disk


def _nic(label="Network adapter 1", mac="00:0c:29:aa:bb:cc", address_type="generated"):
    card = vim.vm.device.VirtualE1000()
    card.key = 400
    info = vim.Description()
    info.label = label
    card.deviceInfo = info
    card.macAddress = mac
    card.addressType = address_type
    backing = vim.vm.device.VirtualEthernetCard.NetworkBackingInfo()
    net = MagicMock(spec=vim.Network)
    net.name = "VM Network"
    backing.network = net
    card.backing = backing
    return card


class TestControllerKinds(unittest.TestCase):
    def test_ide_and_buslogic_load(self):
        vm = _load_vm(disks=[{"size_gb": 10, "controller": "ide"}])
        self.assertEqual(vm.disks[0].controller, "ide")
        vm = _load_vm(disks=[{"size_gb": 10, "controller": "buslogic"}])
        self.assertEqual(vm.disks[0].controller, "buslogic")

    def test_unknown_controller_rejected(self):
        with self.assertRaises(config.ConfigError):
            _load_vm(disks=[{"size_gb": 10, "controller": "megasas"}])

    def test_build_controller_classes(self):
        self.assertIsInstance(
            devices.build_controller("ide", -100).device,
            vim.vm.device.VirtualIDEController,
        )
        self.assertIsInstance(
            devices.build_controller("buslogic", -100).device,
            vim.vm.device.VirtualBusLogicController,
        )

    def test_buslogic_is_scsi(self):
        self.assertTrue(devices.is_scsi_controller("buslogic"))
        self.assertFalse(devices.is_scsi_controller("ide"))
        self.assertFalse(devices.is_scsi_controller("nvme"))

    def test_controller_kind_for_class(self):
        self.assertEqual(
            devices.controller_kind_for_class("vim.vm.device.VirtualLsiLogicController"),
            "lsi-logic",
        )
        self.assertEqual(
            devices.controller_kind_for_class("vim.vm.device.ParaVirtualSCSIController"),
            "pvscsi",
        )
        self.assertEqual(
            devices.controller_kind_for_class("vim.vm.device.VirtualIDEController"),
            "ide",
        )
        self.assertEqual(
            devices.controller_kind_for_class("vim.vm.device.VirtualBusLogicController"),
            "buslogic",
        )
        # vcsim serves NVMe controllers back as the base type: no kind.
        self.assertEqual(
            devices.controller_kind_for_class("vim.vm.device.VirtualController"),
            "unknown",
        )
        self.assertEqual(devices.controller_kind_for_class(None), "unknown")
        self.assertEqual(
            devices.controller_kind_for_class("vim.vm.device.VirtualPCIController"),
            "unknown",
        )


class TestInitramfsVirtio(unittest.TestCase):
    def test_loads_on_linux(self):
        vm = _load_vm(initramfs_virtio=True)
        self.assertIs(vm.initramfs_virtio, True)
        vm = _load_vm(initramfs_virtio=False)
        self.assertIs(vm.initramfs_virtio, False)

    def test_defaults_to_unset(self):
        self.assertIsNone(_load_vm().initramfs_virtio)

    def test_rejected_on_non_linux(self):
        for guest_id in (
            "windows11_64Guest",
            "freebsd13_64Guest",
            "solaris11_64Guest",
            "otherGuest64",
        ):
            with self.assertRaises(config.ConfigError, msg=guest_id):
                _load_vm(guest_id=guest_id, initramfs_virtio=True)

    def test_rejected_when_not_bool(self):
        with self.assertRaises(config.ConfigError):
            _load_vm(initramfs_virtio="yes")

    def test_is_linux_guest(self):
        for guest_id in (
            "ubuntu64Guest",
            "debian12_64Guest",
            "rhel9_64Guest",
            "centos8_64Guest",
            "sles15_64Guest",
            "vmwarePhoton64Guest",
            "otherLinux64Guest",
        ):
            self.assertTrue(config.is_linux_guest(guest_id), guest_id)
        for guest_id in (
            "windows11_64Guest",
            "freebsd13_64Guest",
            "solaris11_64Guest",
            "otherGuest",
        ):
            self.assertFalse(config.is_linux_guest(guest_id), guest_id)


class TestNicIpModeAndMac(unittest.TestCase):
    def test_ip_mode_loads(self):
        vm = _load_vm(nics=[{"network": "prod", "ip_mode": "static"}])
        self.assertEqual(vm.nics[0].ip_mode, "static")
        self.assertIsNone(_load_vm().nics[0].ip_mode)

    def test_bad_ip_mode_rejected(self):
        with self.assertRaises(config.ConfigError):
            _load_vm(nics=[{"network": "prod", "ip_mode": "pppoe"}])

    def test_mac_loads_lowercased(self):
        # Fourth octet 0x3A is inside the manual range (<= 0x3F).
        vm = _load_vm(nics=[{"network": "prod", "mac": "00:50:56:3A:BC:DE"}])
        self.assertEqual(vm.nics[0].mac, "00:50:56:3a:bc:de")

    def test_mac_shape_rejected(self):
        for bad in ("00:50:56:11:22", "00-50-56-11-22-33", "not-a-mac", 123):
            with self.assertRaises(config.ConfigError, msg=repr(bad)):
                _load_vm(nics=[{"network": "prod", "mac": bad}])

    def test_mac_range_rejected(self):
        # Outside VMware's manual range 00:50:56:00:00:00-00:50:56:3F:FF:FF.
        for bad in ("00:50:57:11:22:33", "00:0c:29:11:22:33", "00:50:56:40:00:00"):
            with self.assertRaises(config.ConfigError, msg=bad):
                _load_vm(nics=[{"network": "prod", "mac": bad}])
        # Boundary values are fine.
        _load_vm(nics=[{"network": "prod", "mac": "00:50:56:00:00:00"}])
        _load_vm(nics=[{"network": "prod", "mac": "00:50:56:3f:ff:ff"}])

    def test_mac_with_sriov_rejected(self):
        with self.assertRaises(config.ConfigError):
            _load_vm(nics=[{"network": "prod", "sriov": True, "mac": "00:50:56:11:22:33"}])

    def test_duplicate_mac_rejected(self):
        text = """lab:
  datacenter: DC0
  cluster: DC0_C0
networks:
  prod:
    name: DC0_DVPG0
    type: dvpg
vms:
  - name: a
    guest_id: ubuntu64Guest
    disks: [{size_gb: 10}]
    nics: [{network: prod, mac: "00:50:56:11:22:33"}]
  - name: b
    guest_id: ubuntu64Guest
    disks: [{size_gb: 10}]
    nics: [{network: prod, mac: "00:50:56:11:22:33"}]
"""
        tmp = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
        tmp.write(text)
        tmp.close()
        try:
            with self.assertRaises(config.ConfigError):
                config.load_lab(tmp.name)
        finally:
            os.unlink(tmp.name)

    def test_build_nic_manual_mac(self):
        net = MagicMock(spec=vim.Network)
        net.name = "VM Network"
        nic = config.NicSpec(network="prod", type="e1000", mac="00:50:56:11:22:33")
        card = devices.build_nic(nic, -400, net, "standard").device
        self.assertEqual(card.addressType, "manual")
        self.assertEqual(card.macAddress, "00:50:56:11:22:33")

    def test_build_nic_generated_by_default(self):
        net = MagicMock(spec=vim.Network)
        net.name = "VM Network"
        nic = config.NicSpec(network="prod", type="e1000")
        card = devices.build_nic(nic, -400, net, "standard").device
        self.assertEqual(card.addressType, "generated")


class TestConsolidationAndReservations(unittest.TestCase):
    def test_consolidation_loads_and_defaults_false(self):
        self.assertIs(_load_vm(consolidation_needed=True).consolidation_needed, True)
        self.assertIs(_load_vm().consolidation_needed, False)

    def test_consolidation_must_be_bool(self):
        with self.assertRaises(config.ConfigError):
            _load_vm(consolidation_needed="yes")

    def test_reservations_load(self):
        vm = _load_vm(cpu_reservation_mhz=1000, memory_reservation_mb=2048)
        self.assertEqual(vm.cpu_reservation_mhz, 1000)
        self.assertEqual(vm.memory_reservation_mb, 2048)

    def test_reservation_validation(self):
        with self.assertRaises(config.ConfigError):
            _load_vm(cpu_reservation_mhz=-1)
        with self.assertRaises(config.ConfigError):
            _load_vm(cpu_reservation_mhz="fast")
        with self.assertRaises(config.ConfigError):
            _load_vm(memory_reservation_mb=-1)
        # A memory reservation cannot exceed the VM's memory.
        with self.assertRaises(config.ConfigError):
            _load_vm(memory_mb=4096, memory_reservation_mb=8192)

    def test_memory_reservation_rejected_on_passthrough_gpu(self):
        gpu = {
            "mode": "passthrough",
            "vendor": "nvidia",
            "model": "T4",
            "vendor_id": "0x10de",
            "device_id": "0x1eb8",
        }
        with self.assertRaises(config.ConfigError):
            _load_vm(gpu=gpu, memory_reservation_mb=1024)
        # ... but allowed on a vGPU VM (no automatic reservation there).
        vm = _load_vm(
            gpu={"mode": "vgpu", "vendor": "nvidia", "model": "A100",
                 "profile": "nvidia_a100-40c"},
            memory_reservation_mb=1024,
        )
        self.assertEqual(vm.memory_reservation_mb, 1024)

    def test_expected_memory_reservation(self):
        plain = _vm_spec()
        self.assertIsNone(config.expected_memory_reservation_mb(plain))
        explicit = _vm_spec(memory_reservation_mb=2048)
        self.assertEqual(config.expected_memory_reservation_mb(explicit), 2048)
        gpu = _vm_spec(
            gpu=config.GpuSpec(mode="passthrough", vendor_id="0x10de", device_id="0x1eb8")
        )
        self.assertEqual(config.expected_memory_reservation_mb(gpu), 8192)
        dynamic = _vm_spec(
            gpu=config.GpuSpec(mode="dynamic", vendor_id="0x10de", device_id="0x1eb8")
        )
        self.assertEqual(config.expected_memory_reservation_mb(dynamic), 8192)
        vgpu = _vm_spec(
            gpu=config.GpuSpec(mode="vgpu", profile="nvidia_a100-40c")
        )
        self.assertIsNone(config.expected_memory_reservation_mb(vgpu))


class TestCreateSpecStamps(unittest.TestCase):
    def test_initramfs_and_consolidation_stamped(self):
        spec = _vm_spec(initramfs_virtio=True, consolidation_needed=True)
        cfg = specs.build_create_spec(spec, specs.plan_vm(spec), _refs())
        extra = _extra(cfg)
        self.assertEqual(extra["lab.initramfsVirtio"], "TRUE")
        self.assertEqual(extra["lab.consolidationNeeded"], "TRUE")

    def test_initramfs_false_stamped_consolidation_always(self):
        spec = _vm_spec(initramfs_virtio=False)
        cfg = specs.build_create_spec(spec, specs.plan_vm(spec), _refs())
        extra = _extra(cfg)
        self.assertEqual(extra["lab.initramfsVirtio"], "FALSE")
        self.assertEqual(extra["lab.consolidationNeeded"], "FALSE")

    def test_initramfs_unset_stamps_no_key(self):
        spec = _vm_spec()
        cfg = specs.build_create_spec(spec, specs.plan_vm(spec), _refs())
        extra = _extra(cfg)
        self.assertNotIn("lab.initramfsVirtio", extra)
        # Consolidation is always stamped, like disk.EnableUUID.
        self.assertEqual(extra["lab.consolidationNeeded"], "FALSE")

    def test_nic_ip_modes_stamped_per_nic(self):
        spec = _vm_spec(nics=[
            config.NicSpec(network="prod", type="vmxnet3", ip_mode="static"),
            config.NicSpec(network="prod", type="vmxnet3", ip_mode="dhcp"),
            config.NicSpec(network="prod", type="vmxnet3"),
        ])
        cfg = specs.build_create_spec(spec, specs.plan_vm(spec), _refs())
        extra = _extra(cfg)
        self.assertEqual(extra["lab.nic0.ipMode"], "static")
        self.assertEqual(extra["lab.nic1.ipMode"], "dhcp")
        self.assertNotIn("lab.nic2.ipMode", extra)

    def test_reservations_in_create_spec(self):
        spec = _vm_spec(cpu_reservation_mhz=1000, memory_reservation_mb=2048)
        cfg = specs.build_create_spec(spec, specs.plan_vm(spec), _refs())
        self.assertEqual(cfg.cpuAllocation.reservation, 1000)
        self.assertTrue(cfg.cpuAllocation.expandableReservation)
        self.assertEqual(cfg.memoryAllocation.reservation, 2048)
        self.assertTrue(cfg.memoryAllocation.expandableReservation)

    def test_no_reservations_by_default(self):
        spec = _vm_spec()
        cfg = specs.build_create_spec(spec, specs.plan_vm(spec), _refs())
        self.assertIsNone(cfg.cpuAllocation)
        self.assertIsNone(cfg.memoryAllocation)

    def test_gpu_full_reservation_still_applies(self):
        spec = _vm_spec(
            gpu=config.GpuSpec(mode="passthrough", vendor_id="0x10de", device_id="0x1eb8")
        )
        cfg = specs.build_create_spec(spec, specs.plan_vm(spec), _refs())
        self.assertEqual(cfg.memoryAllocation.reservation, 8192)
        self.assertFalse(cfg.memoryAllocation.expandableReservation)


class TestQuerySummary(unittest.TestCase):
    def test_boot_disk_controller_from_live_class(self):
        vm = _mock_vm(hw_devices=[
            _controller(vim.vm.device.VirtualLsiLogicController, 1000),
            _disk(2000, 1000),
            _nic(),
        ])
        summary = query.summarize_vm(vm)
        self.assertEqual(summary["boot_disk_controller"], "lsi-logic")
        self.assertEqual(summary["disks"][0]["controller"], "lsi-logic")

    def test_nvme_controller_reads_unknown(self):
        # vcsim serves NVMe controllers as the base VirtualController.
        vm = _mock_vm(hw_devices=[
            _controller(vim.vm.device.VirtualController, 1000),
            _disk(2000, 1000),
            _nic(),
        ])
        summary = query.summarize_vm(vm)
        self.assertEqual(summary["boot_disk_controller"], "unknown")
        self.assertEqual(summary["disks"][0]["controller"], "unknown")

    def test_topology_and_reservations(self):
        cpu_alloc = SimpleNamespace(reservation=1000, expandableReservation=True)
        mem_alloc = SimpleNamespace(reservation=2048, expandableReservation=False)
        vm = _mock_vm(hw_devices=[_disk(2000, 1000), _nic()],
                      cpu_alloc=cpu_alloc, mem_alloc=mem_alloc)
        summary = query.summarize_vm(vm)
        self.assertEqual(summary["cpus"], 8)
        self.assertEqual(summary["cores_per_socket"], 2)
        self.assertEqual(summary["sockets"], 4)
        self.assertEqual(summary["cpu_reservation_mhz"], 1000)
        self.assertEqual(summary["memory_reservation_mb"], 2048)
        self.assertIs(summary["memory_reservation_expandable"], False)

    def test_reservations_none_when_unset(self):
        vm = _mock_vm(hw_devices=[_disk(2000, 1000), _nic()])
        summary = query.summarize_vm(vm)
        self.assertIsNone(summary["cpu_reservation_mhz"])
        self.assertIsNone(summary["memory_reservation_mb"])
        self.assertIsNone(summary["memory_reservation_expandable"])

    def test_initramfs_consolidation_and_nic_ip_mode(self):
        vm = _mock_vm(
            extra_config=[
                ("lab.initramfsVirtio", "TRUE"),
                ("lab.consolidationNeeded", "FALSE"),
                ("lab.nic0.ipMode", "static"),
            ],
            hw_devices=[_disk(2000, 1000), _nic()],
        )
        summary = query.summarize_vm(vm, runtime={"consolidation_needed": False})
        self.assertIs(summary["initramfs_virtio"], True)
        self.assertIs(summary["consolidation_needed"], False)
        self.assertIs(summary["consolidation_needed_live"], False)
        self.assertEqual(summary["nics"][0]["ip_mode"], "static")
        self.assertEqual(summary["nics"][0]["index"], 0)
        self.assertEqual(summary["nics"][0]["address_type"], "generated")

    def test_manual_mac_nic(self):
        vm = _mock_vm(hw_devices=[
            _disk(2000, 1000),
            _nic(mac="00:50:56:11:22:33", address_type="manual"),
        ])
        summary = query.summarize_vm(vm)
        self.assertEqual(summary["nics"][0]["mac"], "00:50:56:11:22:33")
        self.assertEqual(summary["nics"][0]["address_type"], "manual")

    def test_declared_controller_attached_when_lab_loaded(self):
        vm = _mock_vm(hw_devices=[
            _controller(vim.vm.device.VirtualController, 1000),
            _disk(2000, 1000),
            _nic(),
        ])
        summary = query.summarize_vm(
            vm, declared={"disk_controllers": ["nvme"]}
        )
        self.assertEqual(summary["disks"][0]["controller"], "unknown")
        self.assertEqual(summary["disks"][0]["controller_declared"], "nvme")


class TestVerifyMigration(unittest.TestCase):
    def test_cores_mismatch_is_a_failure(self):
        spec = _vm_spec(cores_per_socket=2)
        failures, _ = verify.verify_vm(spec, _live(cores_per_socket=4), _assigned())
        self.assertTrue(any("cores_per_socket" in f for f in failures))
        failures, _ = verify.verify_vm(spec, _live(), _assigned())
        self.assertEqual(failures, [])

    def test_controller_mismatch_is_a_failure(self):
        spec = _vm_spec()
        live = _live(disks=[
            {**_live()["disks"][0], "controller": "lsi-logic"},
        ])
        failures, _ = verify.verify_vm(spec, live, _assigned())
        self.assertTrue(any("controller" in f for f in failures))

    def test_nvme_unknown_warns_not_fails(self):
        spec = _vm_spec(disks=[
            config.DiskSpec(size_gb=100, controller="nvme", datastore="LocalDS_0"),
        ])
        live = _live(disks=[
            {**_live()["disks"][0], "controller": "unknown"},
        ])
        failures, warnings = verify.verify_vm(spec, live, _assigned())
        self.assertEqual(failures, [])
        self.assertTrue(any("NVMe" in w for w in warnings))

    def test_non_nvme_unknown_fails(self):
        spec = _vm_spec()  # pvscsi boot disk
        live = _live(disks=[
            {**_live()["disks"][0], "controller": "unknown"},
        ])
        failures, _ = verify.verify_vm(spec, live, _assigned())
        self.assertTrue(any("controller" in f for f in failures))

    def test_reservation_mismatch_is_a_failure(self):
        spec = _vm_spec(cpu_reservation_mhz=1000, memory_reservation_mb=2048)
        failures, _ = verify.verify_vm(
            spec,
            _live(cpu_reservation_mhz=500, memory_reservation_mb=2048),
            _assigned(),
        )
        self.assertTrue(any("cpu_reservation_mhz" in f for f in failures))
        failures, _ = verify.verify_vm(
            spec,
            _live(cpu_reservation_mhz=1000, memory_reservation_mb=2048),
            _assigned(),
        )
        self.assertEqual(failures, [])

    def test_gpu_vm_expects_full_memory_reservation(self):
        spec = _vm_spec(
            gpu=config.GpuSpec(mode="passthrough", vendor_id="0x10de", device_id="0x1eb8")
        )
        failures, _ = verify.verify_vm(
            spec, _live(memory_reservation_mb=0), _assigned()
        )
        self.assertTrue(any("memory_reservation_mb" in f for f in failures))
        failures, _ = verify.verify_vm(
            spec, _live(memory_reservation_mb=8192), _assigned()
        )
        self.assertEqual(failures, [])

    def test_initramfs_mismatch_fails_missing_warns(self):
        spec = _vm_spec(initramfs_virtio=True)
        failures, _ = verify.verify_vm(spec, _live(initramfs_virtio=False), _assigned())
        self.assertTrue(any("initramfs_virtio" in f for f in failures))
        failures, warnings = verify.verify_vm(
            spec, _live(initramfs_virtio=None), _assigned()
        )
        self.assertEqual(failures, [])
        self.assertTrue(any("initramfs_virtio" in w for w in warnings))

    def test_ip_mode_mismatch_fails_missing_warns(self):
        spec = _vm_spec(nics=[
            config.NicSpec(network="prod", type="vmxnet3", ip_mode="static"),
        ])
        live = _live(nics=[
            {**_live()["nics"][0], "ip_mode": "dhcp"},
        ])
        failures, _ = verify.verify_vm(spec, live, _assigned())
        self.assertTrue(any("ip_mode" in f for f in failures))
        failures, warnings = verify.verify_vm(spec, _live(), _assigned())
        self.assertEqual(failures, [])
        self.assertTrue(any("ip_mode" in w for w in warnings))

    def test_mac_mismatch_fails(self):
        spec = _vm_spec(nics=[
            config.NicSpec(network="prod", type="vmxnet3", mac="00:50:56:11:22:33"),
        ])
        live = _live(nics=[
            {
                **_live()["nics"][0], "mac": "00:50:56:11:22:44",
                "address_type": "manual",
            },
        ])
        failures, _ = verify.verify_vm(spec, live, _assigned())
        self.assertTrue(any("mac" in f for f in failures))
        live = _live(nics=[
            {
                **_live()["nics"][0], "mac": "00:50:56:11:22:33",
                "address_type": "manual",
            },
        ])
        failures, _ = verify.verify_vm(spec, live, _assigned())
        self.assertEqual(failures, [])

    def test_consolidation_mismatch_fails(self):
        spec = _vm_spec(consolidation_needed=True)
        failures, _ = verify.verify_vm(
            spec, _live(consolidation_needed=False), _assigned()
        )
        self.assertTrue(any("consolidation_needed" in f for f in failures))
        failures, _ = verify.verify_vm(
            spec, _live(consolidation_needed=True), _assigned()
        )
        self.assertEqual(failures, [])

    def test_missing_live_values_skip(self):
        # Older summaries predate the fields — no failure, no warning.
        spec = _vm_spec(
            cores_per_socket=2, initramfs_virtio=True,
            cpu_reservation_mhz=1000,
            nics=[config.NicSpec(network="prod", type="vmxnet3", ip_mode="static")],
        )
        live = _live()
        for key in (
            "cores_per_socket", "initramfs_virtio", "consolidation_needed",
            "cpu_reservation_mhz", "memory_reservation_mb",
        ):
            live.pop(key, None)
        live["disks"] = [{k: v for k, v in d.items() if k != "controller"}
                         for d in live["disks"]]
        live["nics"] = [{k: v for k, v in n.items() if k != "index"}
                        for n in live["nics"]]
        failures, warnings = verify.verify_vm(spec, live, _assigned())
        self.assertEqual(failures, [])
        self.assertEqual(warnings, [])


class TestLabMatrix(unittest.TestCase):
    def test_boot_controllers_cover_all_seven_kinds(self):
        lab = config.load_lab(LAB)
        kinds = {v.disks[0].controller for v in lab.vms}
        self.assertEqual(
            kinds, {"nvme", "pvscsi", "lsi-sas", "lsi-logic", "ahci", "ide", "buslogic"}
        )
        by_name = {v.name: v for v in lab.vms}
        self.assertEqual(by_name["rhel7-legacy"].disks[0].controller, "ide")
        self.assertEqual(by_name["winxp64-legacy"].disks[0].controller, "buslogic")
        self.assertEqual(by_name["win2022-dc"].disks[0].controller, "ahci")

    def test_cpu_topology_variety(self):
        lab = config.load_lab(LAB)
        eight = {(v.cpus // v.cores_per_socket, v.cores_per_socket)
                 for v in lab.vms if v.cpus == 8}
        # 8 vCPU as 1x8, 2x4, 4x2 and 8x1.
        self.assertEqual(eight, {(1, 8), (2, 4), (4, 2), (8, 1)})
        four = {(v.cpus // v.cores_per_socket, v.cores_per_socket)
                for v in lab.vms if v.cpus == 4}
        self.assertIn((1, 4), four)
        self.assertIn((2, 2), four)
        self.assertIn((4, 1), four)

    def test_initramfs_spread(self):
        lab = config.load_lab(LAB)
        false_vms = sorted(v.name for v in lab.vms if v.initramfs_virtio is False)
        self.assertEqual(
            false_vms, ["centos8-legacy", "rhel7-legacy", "ubuntu-2404-template"]
        )
        self.assertGreaterEqual(
            sum(1 for v in lab.vms if v.initramfs_virtio is True), 10
        )
        # Non-Linux VMs never declare it.
        for vm in lab.vms:
            if not config.is_linux_guest(vm.guest_id):
                self.assertIsNone(vm.initramfs_virtio, vm.name)

    def test_ip_mode_and_mac_spread(self):
        lab = config.load_lab(LAB)
        modes = [n.ip_mode for v in lab.vms for n in v.nics]
        self.assertGreaterEqual(modes.count("static"), 5)
        self.assertGreaterEqual(modes.count("dhcp"), 10)
        macs = [(v.name, n.mac) for v in lab.vms for n in v.nics if n.mac]
        self.assertEqual(len(macs), 5)
        self.assertEqual(len({m for _, m in macs}), 5)  # unique
        for _, mac in macs:
            config.validate_manual_mac(mac, "test")  # in range
        # Templates and data-plane VFs carry no IP mode.
        by_name = {v.name: v for v in lab.vms}
        for name in ("win2022-template", "ubuntu-2404-template", "rhel9-template"):
            self.assertIsNone(by_name[name].nics[0].ip_mode, name)
        self.assertTrue(all(n.ip_mode is None for n in by_name["ubuntu-sriov-dpdk"].nics))

    def test_consolidation_true_cases(self):
        lab = config.load_lab(LAB)
        true_vms = sorted(v.name for v in lab.vms if v.consolidation_needed)
        self.assertEqual(true_vms, ["ubuntu-k8s-node", "win11-secure"])
        # Both carry snapshots — the natural carrier.
        by_name = {v.name: v for v in lab.vms}
        for name in true_vms:
            self.assertGreaterEqual(len(by_name[name].snapshots), 1, name)

    def test_reservations_present(self):
        lab = config.load_lab(LAB)
        by_name = {v.name: v for v in lab.vms}
        self.assertEqual(by_name["win2022-sql"].cpu_reservation_mhz, 2000)
        self.assertEqual(by_name["rhel9-db"].cpu_reservation_mhz, 1000)
        self.assertEqual(by_name["sles15-sap"].memory_reservation_mb, 8192)
        self.assertEqual(by_name["win2019-fileserver"].memory_reservation_mb, 4096)
        # GPU passthrough/dynamic VMs expect a full memory reservation.
        for vm in lab.vms:
            if vm.gpu and vm.gpu.mode in ("passthrough", "dynamic"):
                self.assertEqual(
                    config.expected_memory_reservation_mb(vm), vm.memory_mb, vm.name
                )

    def test_new_vms(self):
        lab = config.load_lab(LAB)
        by_name = {v.name: v for v in lab.vms}
        dc = by_name["win2022-dc"]
        self.assertEqual(dc.guest_id, "windows2019srvNext_64Guest")
        self.assertEqual(dc.folder, "lab/Prod")
        self.assertEqual(dc.disks[0].controller, "ahci")
        self.assertEqual(dc.nics[0].ip_mode, "static")
        self.assertEqual(dc.nics[0].mac, "00:50:56:11:22:44")
        self.assertEqual(dc.nics[1].ip_mode, "dhcp")
        rhel7 = by_name["rhel7-legacy"]
        self.assertEqual(rhel7.guest_id, "rhel7_64Guest")
        self.assertEqual(rhel7.folder, "lab/Lab/Legacy")
        self.assertEqual(rhel7.disks[0].controller, "ide")
        self.assertIs(rhel7.initramfs_virtio, False)
        self.assertEqual(rhel7.nics[0].ip_mode, "static")
        self.assertEqual(rhel7.nics[0].mac, "00:50:56:11:22:33")

    def test_declared_assignments_carry_new_fields(self):
        declared = config.load_declared_assignments(LAB)
        entry = declared["win2022-sql"]
        self.assertEqual(entry["boot_disk_controller"], "pvscsi")
        self.assertEqual(entry["disk_controllers"], ["pvscsi", "pvscsi", "pvscsi"])
        self.assertEqual(entry["ip_modes"], ["static", "static"])
        self.assertEqual(entry["macs"], ["00:50:56:11:22:11", None])
        self.assertEqual(entry["cores_per_socket"], 2)
        self.assertEqual(entry["cpu_reservation_mhz"], 2000)
        self.assertIsNone(entry["initramfs_virtio"])  # Windows: unset
        self.assertIs(entry["consolidation_needed"], False)
        gpu = declared["ubuntu-gpu-llm"]
        self.assertEqual(gpu["memory_reservation_mb"], 32768)


if __name__ == "__main__":
    unittest.main()
