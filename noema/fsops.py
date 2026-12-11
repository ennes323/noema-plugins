"""Filesystem boundary for durable instruction operations and injected IO tests."""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
import uuid


def lstat(path):
    return os.lstat(path)


def listdir(path):
    return os.listdir(path)


def open_fd(path, flags, mode=0o600):
    return os.open(path, flags | os.O_NOFOLLOW, mode)


def close(fd):
    os.close(fd)


def read(fd, count):
    return os.read(fd, count)


def write(fd, data):
    return os.write(fd, data)


def fsync(fd):
    os.fsync(fd)


def fchmod(fd, mode):
    os.fchmod(fd, mode)


def replace(source, destination):
    os.replace(source, destination)


def unlink(path):
    os.unlink(path)


def mkdir(path, mode):
    os.mkdir(path, mode)


def rmdir(path):
    os.rmdir(path)


def flock(fd, operation):
    fcntl.flock(fd, operation)


def umask():
    value = os.umask(0)
    os.umask(value)
    return value


def read_bytes(path):
    fd = open_fd(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file: %s" % path)
        chunks = []
        while True:
            chunk = read(fd, 65536)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
    finally:
        close(fd)


def sync_dir(path):
    fd = open_fd(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fsync(fd)
    finally:
        close(fd)


def make_dir(path, mode):
    mkdir(path, mode)
    # Explicit modes are independent of a restrictive process umask.
    fd = open_fd(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fchmod(fd, mode)
        fsync(fd)
    finally:
        close(fd)
    sync_dir(Path(path).parent)


def atomic_write(path, data, mode):
    path = Path(path)
    temporary = path.parent / (".noema-%s.tmp" % uuid.uuid4().hex)
    fd = open_fd(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        fchmod(fd, mode)
        view = memoryview(data)
        while view:
            count = write(fd, view)
            if count <= 0:
                raise OSError("short write")
            view = view[count:]
        # Writing may clear set-id bits. Preserve the complete recorded mode.
        fchmod(fd, mode)
        fsync(fd)
        close(fd)
        fd = None
        replace(temporary, path)
        sync_dir(path.parent)
    finally:
        if fd is not None:
            close(fd)
        try:
            unlink(temporary)
        except FileNotFoundError:
            pass


def delete(path):
    unlink(path)
    sync_dir(Path(path).parent)


@contextmanager
def lock(path):
    try:
        fd = open_fd(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
    except FileExistsError:
        fd = open_fd(path, os.O_RDWR)
        created = False
    try:
        flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fsync(fd)
        sync_dir(Path(path).parent)
        yield created
    except OSError as exc:
        exc.lock_created = created
        raise
    finally:
        close(fd)
