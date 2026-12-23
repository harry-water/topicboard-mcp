"""Windows-only filesystem primitives for a private, single-user local board.

Directories get an explicit protected ACL at creation. Accept only full-access
entries for the token user and SYSTEM, including inheritable grants on folders.
Fail closed for redirected paths, foreign ACLs, or filesystem errors.
"""
from __future__ import annotations

import ctypes as ct
import os
import re
import stat
from ctypes import wintypes as wt
from functools import lru_cache
from pathlib import Path

from .policy import check

_kernel = ct.WinDLL("kernel32", use_last_error=True)
_adv = ct.WinDLL("advapi32", use_last_error=True)
P = ct.c_void_p
PP = ct.POINTER(P)


class _Attributes(ct.Structure):
    _fields_ = [("length", wt.DWORD), ("descriptor", P), ("inherit", wt.BOOL)]


def _bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


_parse = _bind(_adv, "ConvertStringSecurityDescriptorToSecurityDescriptorW",
               wt.BOOL, wt.LPCWSTR, wt.DWORD, PP, P)
_describe = _bind(_adv, "ConvertSecurityDescriptorToStringSecurityDescriptorW",
                  wt.BOOL, P, wt.DWORD, wt.DWORD, PP, P)
_read = _bind(_adv, "GetNamedSecurityInfoW", wt.DWORD, wt.LPCWSTR, wt.DWORD, wt.DWORD,
              P, P, P, P, PP)
_mkdir = _bind(_kernel, "CreateDirectoryW", wt.BOOL, wt.LPCWSTR, ct.POINTER(_Attributes))
_free = _bind(_kernel, "LocalFree", P, P)
_open = _bind(_adv, "OpenProcessToken", wt.BOOL, wt.HANDLE, wt.DWORD, PP)
_info = _bind(_adv, "GetTokenInformation", wt.BOOL, wt.HANDLE, ct.c_int, P, wt.DWORD,
              ct.POINTER(wt.DWORD))
_sid_text = _bind(_adv, "ConvertSidToStringSidW", wt.BOOL, P, PP)
_current = _bind(_kernel, "GetCurrentProcess", wt.HANDLE)
_close = _bind(_kernel, "CloseHandle", wt.BOOL, wt.HANDLE)
_drive = _bind(_kernel, "GetDriveTypeW", wt.UINT, wt.LPCWSTR)


def _ok(success):
    if not success:
        raise ct.WinError(ct.get_last_error())


def _descriptor(sddl: str):
    sd = P()
    _ok(_parse(sddl, 1, ct.byref(sd), None))
    return sd


def _sddl(sd, fields: int) -> str:
    text = P()
    _ok(_describe(sd, 1, fields, ct.byref(text), None))
    try:
        return ct.wstring_at(text)
    finally:
        _free(text)


@lru_cache(maxsize=1)
def _user():
    token, string, size = P(), P(), wt.DWORD()
    _ok(_open(_current(), 8, ct.byref(token)))  # TOKEN_QUERY
    try:
        _info(token, 1, None, 0, ct.byref(size))  # TokenUser
        if not size.value:
            raise ct.WinError(ct.get_last_error())
        buf = ct.create_string_buffer(size.value)
        _ok(_info(token, 1, buf, size, ct.byref(size)))
        _ok(_sid_text(P.from_buffer(buf), ct.byref(string)))
        sid = ct.wstring_at(string)
    finally:
        _free(string)
        _close(token)
    # SDDL shortens e.g. the built-in local administrator to "LA".
    sd = _descriptor("O:" + sid)
    try:
        label = _sddl(sd, 1)
        check(label.startswith("O:") and len(label) > 2, "UNSAFE_DIRECTORY")
        return sid, label[2:]
    finally:
        _free(sd)


def _local_ntfs(anchor: str) -> bool:
    if _drive(anchor) not in (2, 3):  # local removable or fixed
        return False
    volume = _bind(_kernel, "GetVolumeInformationW", wt.BOOL, wt.LPCWSTR, P,
                   wt.DWORD, P, P, P, wt.LPWSTR, wt.DWORD)
    fs = ct.create_unicode_buffer(32)
    _ok(volume(anchor, None, 0, None, None, None, fs, len(fs)))
    return fs.value.upper() == "NTFS"


def local_path(path: Path) -> Path:
    path = path.expanduser().absolute()
    check(re.fullmatch(r"[A-Za-z]:", path.drive) and _local_ntfs(path.anchor),
          "UNSAFE_DIRECTORY", hint="Choose a local NTFS drive.")
    for item in [path, *path.parents]:
        name = item.name
        check(not name.endswith((" ", ".")) and ":" not in name,
              "UNSAFE_DIRECTORY", path=str(item))
        try:
            attrs = item.lstat().st_file_attributes
        except FileNotFoundError:
            continue
        check(not (attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT),
              "UNSAFE_DIRECTORY", path=str(item),
              hint="Use a local directory without junctions or other redirections.")
    return path


def _matches(acl: str, user: str, directory: bool) -> bool:
    owner, sep, dacl = acl.partition("D:")
    # Elevated processes can create files owned by the Administrators group.
    # This is not a grant to that group. Check each allow entry separately.
    if not sep or owner not in ("O:" + user, "O:BA"):
        return False
    entries = re.findall(r"\(([^()]*)\)", dacl)
    if len(entries) != 2:
        return False
    allowed = set()
    for entry in entries:
        fields = entry.split(";")
        if len(fields) != 6 or fields[0] != "A" or fields[2:5] != ["FA", "", ""]:
            return False
        flags = fields[1].replace("ID", "")
        if flags != ("OICI" if directory else ""):
            return False
        allowed.add(fields[5])
    return allowed == {user, "SY"}


def verify(path: Path, *, directory: bool = False) -> None:
    path = local_path(path)
    sd = P()
    result = _read(str(path), 1, 5, None, None, None, None, ct.byref(sd))  # owner + DACL
    if result:
        raise ct.WinError(result)
    try:
        acl = _sddl(sd, 5)
    finally:
        _free(sd)
    check(_matches(acl, _user()[1], directory) and
          (path.is_dir() if directory else path.is_file() and path.stat().st_nlink == 1),
          "UNSAFE_DIRECTORY" if directory else "UNSAFE_FILE", path=str(path),
          hint="Use a fresh local path. TopicBoard never repairs an existing ACL.")


def private_dir(path: Path, create: bool) -> Path:
    path = local_path(path)
    if create and not path.exists():
        if not path.parent.exists():
            private_dir(path.parent, True)
        sid, _ = _user()
        sd = _descriptor(f"O:{sid}D:P(A;OICI;FA;;;{sid})(A;OICI;FA;;;SY)")
        try:
            attributes = _Attributes(ct.sizeof(_Attributes), sd, False)
            if not _mkdir(str(path), ct.byref(attributes)) and ct.get_last_error() != 183:
                raise ct.WinError(ct.get_last_error())
        finally:
            _free(sd)
    check(path.is_dir(), "UNSAFE_DIRECTORY", path=str(path))
    verify(path, directory=True)
    return path


def secure_export(path: Path) -> None:
    """Restrict the still-empty temporary file, including on shared destinations."""
    sid, _ = _user()
    sd = _descriptor(f"D:P(A;;FA;;;{sid})(A;;FA;;;SY)")
    setter = _bind(_adv, "SetFileSecurityW", wt.BOOL, wt.LPCWSTR, wt.DWORD, P)
    try:
        _ok(setter(str(path), 0x80000004, sd))  # protected DACL
    finally:
        _free(sd)
    verify(path)


def publish_view(src: Path, dest: Path) -> None:
    verify(src)
    existing = dest.exists()
    if existing:
        verify(dest)
    # os.replace cannot overwrite a Windows read-only file. Restore its
    # attribute if the editor still has the destination locked.
    os.chmod(src, stat.S_IREAD)
    try:
        if existing:
            os.chmod(dest, stat.S_IWRITE)
        try:
            os.replace(src, dest)
        except OSError:
            if existing and dest.exists():
                os.chmod(dest, stat.S_IREAD)
            raise
    finally:
        if src.exists():
            os.chmod(src, stat.S_IWRITE)
