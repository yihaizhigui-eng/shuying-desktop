# -*- coding: utf-8 -*-
"""One-shot, auditable accelerator selection for local media tasks."""

from __future__ import annotations

import ctypes
import os
import re
import uuid


PYNVVIDEO_MINIMUM_WINDOWS_DRIVER = (531, 61)
NVIDIA_VENDOR_ID = 0x10DE
AMD_VENDOR_IDS = {0x1002, 0x1022}
DXGI_ADAPTER_FLAG_SOFTWARE = 2


class _Guid(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_uint32),
        ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16),
        ("data4", ctypes.c_ubyte * 8),
    ]


class _Luid(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_int32)]


class _DxgiAdapterDesc1(ctypes.Structure):
    _fields_ = [
        ("description", ctypes.c_wchar * 128),
        ("vendor_id", ctypes.c_uint32),
        ("device_id", ctypes.c_uint32),
        ("subsystem_id", ctypes.c_uint32),
        ("revision", ctypes.c_uint32),
        ("dedicated_video_memory", ctypes.c_size_t),
        ("dedicated_system_memory", ctypes.c_size_t),
        ("shared_system_memory", ctypes.c_size_t),
        ("adapter_luid", _Luid),
        ("flags", ctypes.c_uint32),
    ]


def _guid(value):
    raw = uuid.UUID(value).bytes_le
    return _Guid.from_buffer_copy(raw)


def probe_dxgi_adapters():
    """Return the real IDXGIFactory1::EnumAdapters1 order used by DirectML."""
    if os.name != "nt" or not hasattr(ctypes, "WinDLL"):
        return []
    factory = ctypes.c_void_p()
    try:
        dxgi = ctypes.WinDLL("dxgi")
        create_factory = dxgi.CreateDXGIFactory1
        create_factory.argtypes = (ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p))
        create_factory.restype = ctypes.c_long
        iid_factory1 = _guid("770aae78-f26f-4dba-a829-253c83d1b387")
        if create_factory(ctypes.byref(iid_factory1), ctypes.byref(factory)) < 0 or not factory.value:
            return []
        factory_vtable = ctypes.cast(factory, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        enum_adapters1 = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_void_p),
        )(factory_vtable[12])
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(factory_vtable[2])
        adapters = []
        index = 0
        while True:
            adapter = ctypes.c_void_p()
            if enum_adapters1(factory, index, ctypes.byref(adapter)) < 0 or not adapter.value:
                break
            try:
                adapter_vtable = ctypes.cast(adapter, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                get_desc1 = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.POINTER(_DxgiAdapterDesc1),
                )(adapter_vtable[10])
                desc = _DxgiAdapterDesc1()
                if get_desc1(adapter, ctypes.byref(desc)) >= 0 and not (desc.flags & DXGI_ADAPTER_FLAG_SOFTWARE):
                    high = ctypes.c_uint32(desc.adapter_luid.high).value
                    adapters.append(
                        {
                            "device_id": index,
                            "name": str(desc.description).strip(),
                            "vendor_id": int(desc.vendor_id),
                            "hardware_device_id": int(desc.device_id),
                            "luid": f"{high:08x}:{int(desc.adapter_luid.low):08x}",
                            "dedicated_video_memory": int(desc.dedicated_video_memory),
                        }
                    )
            finally:
                adapter_release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
                    ctypes.cast(adapter, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents[2]
                )
                adapter_release(adapter)
            index += 1
        release(factory)
        factory = ctypes.c_void_p()
        return adapters
    except (AttributeError, OSError, TypeError, ValueError):
        return []
    finally:
        if factory.value:
            try:
                factory_vtable = ctypes.cast(factory, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(factory_vtable[2])(factory)
            except (AttributeError, OSError, TypeError, ValueError):
                pass


def probe_cuda_devices():
    """Map CUDA UUIDs to Windows adapter LUIDs through the NVIDIA driver API."""
    if os.name != "nt" or not hasattr(ctypes, "WinDLL"):
        return []
    try:
        cuda = ctypes.WinDLL("nvcuda")
        cuda.cuInit.argtypes = (ctypes.c_uint32,)
        cuda.cuInit.restype = ctypes.c_int
        cuda.cuDeviceGetCount.argtypes = (ctypes.POINTER(ctypes.c_int),)
        cuda.cuDeviceGetCount.restype = ctypes.c_int
        cuda.cuDeviceGet.argtypes = (ctypes.POINTER(ctypes.c_int), ctypes.c_int)
        cuda.cuDeviceGet.restype = ctypes.c_int
        cuda.cuDeviceGetName.argtypes = (ctypes.c_char_p, ctypes.c_int, ctypes.c_int)
        cuda.cuDeviceGetName.restype = ctypes.c_int
        cuda.cuDeviceGetLuid.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_int)
        cuda.cuDeviceGetLuid.restype = ctypes.c_int
        get_uuid = getattr(cuda, "cuDeviceGetUuid_v2", None) or cuda.cuDeviceGetUuid
        get_uuid.argtypes = (ctypes.c_void_p, ctypes.c_int)
        get_uuid.restype = ctypes.c_int
        if cuda.cuInit(0) != 0:
            return []
        count = ctypes.c_int()
        if cuda.cuDeviceGetCount(ctypes.byref(count)) != 0:
            return []
        devices = []
        for ordinal in range(max(count.value, 0)):
            device = ctypes.c_int()
            if cuda.cuDeviceGet(ctypes.byref(device), ordinal) != 0:
                continue
            uuid_bytes = (ctypes.c_ubyte * 16)()
            luid_bytes = (ctypes.c_ubyte * 8)()
            node_mask = ctypes.c_uint32()
            name = ctypes.create_string_buffer(128)
            if get_uuid(uuid_bytes, device.value) != 0:
                continue
            if cuda.cuDeviceGetLuid(luid_bytes, ctypes.byref(node_mask), device.value) != 0:
                continue
            cuda.cuDeviceGetName(name, len(name), device.value)
            raw_uuid = bytes(uuid_bytes).hex()
            devices.append(
                {
                    "ordinal": ordinal,
                    "uuid": "GPU-" + "-".join(
                        (raw_uuid[:8], raw_uuid[8:12], raw_uuid[12:16], raw_uuid[16:20], raw_uuid[20:])
                    ),
                    "name": name.value.decode("utf-8", errors="replace").strip(),
                    "luid": (
                        f"{int.from_bytes(bytes(luid_bytes)[4:], 'little'):08x}:"
                        f"{int.from_bytes(bytes(luid_bytes)[:4], 'little'):08x}"
                    ),
                    "node_mask": int(node_mask.value),
                }
            )
        return devices
    except (AttributeError, OSError, TypeError, ValueError):
        return []


def _version_tuple(value):
    numbers = [int(item) for item in re.findall(r"\d+", str(value or ""))[:2]]
    return tuple((numbers + [0, 0])[:2])


def _select_directml_adapter(adapters, vendor_id, luid=""):
    matches = [item for item in adapters if int(item.get("vendor_id") or 0) == int(vendor_id)]
    luid = str(luid or "").strip().casefold()
    exact = [item for item in matches if str(item.get("luid") or "").strip().casefold() == luid]
    return dict(exact[0]) if len(exact) == 1 else {}


def select_task_accelerator(
    gpu_profile=None,
    cuda_device_count=None,
    dxgi_adapters=None,
    cuda_devices=None,
):
    profile = dict(gpu_profile or {})
    devices = list(profile.get("nvidia_devices") or [])
    adapters = list(dxgi_adapters if dxgi_adapters is not None else probe_dxgi_adapters())
    cuda_mappings = list(cuda_devices if cuda_devices is not None else probe_cuda_devices())
    cuda_available = cuda_device_count is not None and int(cuda_device_count) > 0
    if profile.get("nvidia") and cuda_available:
        device = dict(devices[0] if devices else {})
        cuda_index = device.get("index")
        cuda_uuid = str(device.get("uuid") or "").strip()
        if cuda_uuid:
            cuda_mapping = next(
                (
                    dict(item)
                    for item in cuda_mappings
                    if str(item.get("uuid") or "").strip().casefold() == cuda_uuid.casefold()
                ),
                {},
            )
        else:
            cuda_mapping = next(
                (
                    dict(item)
                    for item in cuda_mappings
                    if int(item.get("ordinal", -1)) == 0
                ),
                {},
            )
            cuda_index = cuda_mapping.get("ordinal")
            cuda_uuid = str(cuda_mapping.get("uuid") or "").strip()
        directml = _select_directml_adapter(adapters, NVIDIA_VENDOR_ID, cuda_mapping.get("luid"))
        cuda_visible_device = cuda_uuid or (str(int(cuda_index)) if cuda_index is not None else "")
        return {
            "route": "nvidia_cuda",
            "asr_device": "cuda",
            "device_index": int(cuda_index) if cuda_index is not None else None,
            "device_name": str(device.get("name") or cuda_mapping.get("name") or profile.get("name") or "NVIDIA GPU"),
            "device_uuid": cuda_uuid,
            "cuda_visible_device": cuda_visible_device,
            "directml_device_id": directml.get("device_id"),
            "directml_device_name": str(directml.get("name") or ""),
            "directml_device_luid": str(directml.get("luid") or ""),
            "identity_ready": bool(cuda_visible_device and directml),
            "selection_source": (
                "ctranslate2_cuda_device_count+nvidia_smi_uuid+cuda_driver_luid+dxgi_enum_adapters1"
                if device
                else "ctranslate2_cuda_device_count+cuda_driver_uuid_luid+dxgi_enum_adapters1"
            ),
        }
    if profile.get("amd") and not profile.get("nvidia"):
        amd_adapters = [item for item in adapters if int(item.get("vendor_id") or 0) in AMD_VENDOR_IDS]
        directml = dict(amd_adapters[0]) if len(amd_adapters) == 1 else {}
        return {
            "route": "amd_directml",
            "asr_device": "vulkan",
            "device_index": None,
            "device_name": str(directml.get("name") or profile.get("name") or "AMD GPU"),
            "device_uuid": "",
            "cuda_visible_device": "",
            "directml_device_id": directml.get("device_id"),
            "directml_device_name": str(directml.get("name") or ""),
            "directml_device_luid": str(directml.get("luid") or ""),
            "identity_ready": bool(directml),
            "selection_source": "dxgi_enum_adapters1",
        }
    return {
        "route": "intel_compatibility" if profile.get("intel") and not profile.get("nvidia") else "cpu_compatibility",
        "asr_device": "cpu",
        "device_index": None,
        "device_name": str(profile.get("name") or "CPU"),
        "device_uuid": "",
        "cuda_visible_device": "",
        "directml_device_id": None,
        "directml_device_name": "",
        "directml_device_luid": "",
        "identity_ready": True,
        "selection_source": "declared_compatibility_route",
    }


def pynvvideocodec_diagnostic(driver_version, package_available):
    driver = _version_tuple(driver_version)
    compatible = bool(package_available and driver >= PYNVVIDEO_MINIMUM_WINDOWS_DRIVER)
    return {
        "package_available": bool(package_available),
        "driver_version": str(driver_version or ""),
        "minimum_windows_driver": ".".join(str(item) for item in PYNVVIDEO_MINIMUM_WINDOWS_DRIVER),
        "compatible": compatible,
        "scope": "scene_decode_diagnostic_only",
    }
