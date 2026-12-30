"""Local address choices for the phone receiver. No network probes or DNS."""
from __future__ import annotations

import ctypes as ct
import socket
import sys
from ipaddress import IPv4Address, IPv4Network


_PRIVATE = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))


def is_lan_ip(value: str) -> bool:
    if not isinstance(value, str):
        return False
    try:
        ip = IPv4Address(value)
    except ValueError:
        return False
    return any(ip in block for block in _PRIVATE)


def _rank(kind, label, gateway, metric):
    # IF_TYPE_ETHERNET_CSMACD and IF_TYPE_IEEE80211 include some software NICs.
    virtual = kind not in (6, 71) or any(s in label.casefold() for s in (
        'virtual', 'vmware', 'hyper-v', 'vethernet', 'vpn', 'wireguard',
        'wintun', 'tailscale', 'zerotier', 'tap-windows', 'loopback',
        'wsl', 'docker', 'wi-fi direct', '虚拟', '隧道', '回环'))
    return virtual, not gateway, kind != 71, metric


# Only the prefixes of Win32 records through the last field in use are needed.
_U32, _Ptr = ct.c_uint32, ct.c_void_p


class _SockAddrIn(ct.Structure):
    _fields_ = [('family', ct.c_uint16), ('port', ct.c_uint16),
                ('ip', ct.c_ubyte * 4), ('padding', ct.c_ubyte * 8)]


class _SocketAddress(ct.Structure):
    _fields_ = [('addr', ct.POINTER(_SockAddrIn)), ('length', ct.c_int)]


class _IP(ct.Structure):
    pass


# IP_ADAPTER_UNICAST_ADDRESS_LH and IP_ADAPTER_GATEWAY_ADDRESS_LH share this prefix.
_IP._fields_ = [('length', _U32), ('flags', _U32),
                ('next', ct.POINTER(_IP)), ('address', _SocketAddress)]


class _Unicast(_IP):
    _fields_ = [('prefix_origin', _U32), ('suffix_origin', _U32), ('dad_state', _U32)]


class _Adapter(ct.Structure):
    pass


_Adapter._fields_ = [
    ('length', _U32), ('index', _U32), ('next', ct.POINTER(_Adapter)),
    ('name', _Ptr), ('unicast', ct.POINTER(_IP)), ('anycast', _Ptr),
    ('multicast', _Ptr), ('dns_server', _Ptr), ('dns_suffix', _Ptr),
    ('description', ct.c_wchar_p), ('friendly', ct.c_wchar_p),
    ('mac', ct.c_ubyte * 8), ('mac_length', _U32), ('flags', _U32),
    ('mtu', _U32), ('kind', _U32), ('status', _U32), ('v6_index', _U32),
    ('zones', _U32 * 16), ('prefix', _Ptr), ('tx', ct.c_uint64),
    ('rx', ct.c_uint64), ('wins', _Ptr), ('gateway', ct.POINTER(_IP)), ('metric', _U32)
]


def _walk(ptr):
    while ptr:
        yield ptr.contents
        ptr = ptr.contents.next


def _ips(head, unicast=False):
    for node in _walk(head):
        address = node.address
        if not address.addr or address.length < ct.sizeof(_SockAddrIn):
            continue
        entry = address.addr.contents
        if entry.family != socket.AF_INET:
            continue
        if unicast and node.length >= ct.sizeof(_Unicast):
            # Reject invalid, tentative, or duplicate addresses.
            if _Unicast.from_address(ct.addressof(node)).dad_state not in (3, 4):
                continue
        yield socket.inet_ntoa(bytes(entry.ip))


def _adapters(api):
    get = api.GetAdaptersAddresses
    get.argtypes = [_U32, _U32, _Ptr, _Ptr, ct.POINTER(_U32)]
    get.restype = _U32
    size = _U32(15 * 1024)
    for _ in range(3):
        buf = ct.create_string_buffer(size.value)
        # Include gateways, skip anycast/multicast/DNS server lists.
        result = get(socket.AF_INET, 0x80 | 0x02 | 0x04 | 0x08, None, buf, ct.byref(size))
        if result != 111:  # ERROR_BUFFER_OVERFLOW, retry if adapters changed
            break
    if result == 232:  # ERROR_NO_DATA
        return []
    if result:
        raise OSError(result, 'GetAdaptersAddresses')
    rows = []
    for nic in _walk(ct.cast(buf, ct.POINTER(_Adapter))):
        if nic.length < _Adapter.metric.offset + 4 or nic.status != 1:  # IfOperStatusUp
            continue
        label = (nic.description or '') + ' ' + (nic.friendly or '')
        gateway = any(ip != '0.0.0.0' for ip in _ips(nic.gateway))
        rank = _rank(nic.kind, label, gateway, nic.metric)
        rows.extend((rank, ip) for ip in _ips(nic.unicast, True))
    return rows


def _fallback(api):
    # The older IP Helper table still works without permission to read adapter details.
    get = api.GetIpAddrTable
    get.argtypes = [_Ptr, ct.POINTER(_U32), ct.c_int]
    get.restype = _U32
    size = _U32()
    if get(None, ct.byref(size), 0) != 122:  # ERROR_INSUFFICIENT_BUFFER
        return []
    buf = ct.create_string_buffer(size.value)
    if get(buf, ct.byref(size), 0):
        return []
    # MIB_IPADDRTABLE contains a DWORD count and 24-byte MIB_IPADDRROW records.
    count = _U32.from_buffer(buf).value
    return [((), socket.inet_ntoa(buf[i:i+4])) for i in range(4, 4+count*24, 24)]


def addresses() -> list[str]:
    if sys.platform != 'win32':
        return []
    try:
        api = ct.WinDLL('iphlpapi')
        try:
            rows = _adapters(api)
        except (OSError, AttributeError):
            rows = _fallback(api)
    except (OSError, AttributeError):
        return []
    return list(dict.fromkeys(ip for _, ip in sorted(rows) if is_lan_ip(ip)))
