"""Encrypted standalone-MongoDB recovery rehearsal. Synthetic databases ONLY.

No production opt-out exists. A dedicated loopback standalone is mandatory for
fsyncLock consistency; never freeze a shared server. Authenticate the entire
AES-256-GCM envelope BEFORE mongorestore can write anything. Plaintext and tool
configuration files are private temporary files, removed on every exit path.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import tempfile
import time
from contextlib import contextmanager
import fcntl
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.exceptions import InvalidTag
from pymongo import MongoClient

MAGIC = b"LODR1\x00"
PREFIXES = ("linearopt_authz_test_", "linearopt_task005_")
CHUNK = 1024 * 1024


class RecoveryError(RuntimeError):
    pass


def _database(uri, name):
    try:
        parsed = urlsplit(uri)
        if parsed.scheme != "mongodb" or parsed.hostname not in ("127.0.0.1", "localhost") or parsed.port not in (27018, 27019, 27028):
            raise ValueError()
        if not name.startswith(PREFIXES) or not name.isascii() or len(name)>63 or not name.replace("_", "").isalnum() or parsed.path not in ("", "/", "/" + name):
            raise ValueError()
    except ValueError:
        raise RecoveryError("synthetic_loopback_database_required") from None
    client = MongoClient(uri, directConnection=True, serverSelectionTimeoutMS=3000, socketTimeoutMS=10000)
    hello = client.admin.command("hello")
    if hello.get("setName") or hello.get("msg") == "isdbgrid":
        client.close()
        raise RecoveryError("rehearsal_requires_standalone_mongodb")
    return client


def _key(path):
    path = Path(path)
    if path.is_symlink():
        raise RecoveryError("private_key_file_required")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        mode = os.fstat(stream.fileno())
        if mode.st_uid != os.getuid() or mode.st_mode & 0o077 or not stat.S_ISREG(mode.st_mode):
            raise RecoveryError("private_key_file_required")
        key = stream.read(33)
    if len(key) != 32:
        raise RecoveryError("aes256_key_required")
    return key


def create_key(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(os.urandom(32)); stream.flush(); os.fsync(stream.fileno())


def _tool(tool, uri, arguments, directory, stdout=None):
    binary = shutil.which(tool)
    if not binary:
        raise RecoveryError("mongodb_database_tools_missing")
    config = Path(directory) / "tools-config.json"
    fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump({"uri": uri}, stream)
    result = subprocess.run([binary, "--config", str(config), *arguments], stdin=subprocess.DEVNULL,
                            stdout=stdout or subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    if result.returncode:
        raise RecoveryError("mongodb_tool_failed")


def _counts(db):
    return {name: db[name].count_documents({}) for name in sorted(db.list_collection_names()) if not name.startswith("system.") and name != "_linearopt_recovery"}


@contextmanager
def _exclusive(uri):
    directory=Path(tempfile.gettempdir())/("linearopt-dr-locks-"+str(os.getuid()))
    directory.mkdir(mode=0o700,exist_ok=True)
    st=directory.lstat()
    if directory.is_symlink() or st.st_uid!=os.getuid() or st.st_mode & 0o077:
        raise RecoveryError("private_lock_directory_required")
    parsed=urlsplit(uri)
    name=hashlib.sha256(str((parsed.hostname,parsed.port)).encode()).hexdigest()
    fd=os.open(directory/name,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RecoveryError("another_backup_is_active") from None
        yield
    finally:os.close(fd)


def _unlock(client):
    for _ in range(3):
        try:
            client.admin.command({"fsyncUnlock":1})
            return
        except Exception:
            try:
                if not client.admin.command("currentOp").get("fsyncLock"):
                    return
            except Exception:pass
    raise RecoveryError("backup_unlock_requires_operator_recovery")


def _backup(uri, database, output, key_file):
    started = time.monotonic()
    client = _database(uri, database)
    output = Path(output)
    locked = False
    try:
        # fsyncLock is server-wide, so a shared server is categorically refused.
        names = set(client.list_database_names()) - {"admin", "local", "config"}
        if names != {database}:
            raise RecoveryError("dedicated_synthetic_server_required")
        key = _key(key_file)
        with tempfile.TemporaryDirectory(prefix="linearopt-dr-") as temporary:
            raw = Path(temporary) / "snapshot.archive"
            if client.admin.command("currentOp").get("fsyncLock"):
                raise RecoveryError("interrupted_backup_lock_requires_operator_recovery")
            locked = True  # an unknown ACK may still have acquired the server lock
            try:
                client.admin.command({"fsync": 1, "lock": True})
                counts = _counts(client[database])
                version = client.admin.command("buildInfo")["version"]
                fd = os.open(raw, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    _tool("mongodump", uri, ["--db", database, "--excludeCollection", "_linearopt_recovery", "--archive"], temporary, stream)
                    stream.flush(); os.fsync(stream.fileno())
            finally:
                try:
                    _unlock(client)
                    locked = False
                except Exception:
                    # Outer finally makes another bounded unlock attempt. Never
                    # announce a successful backup with an uncertain lock state.
                    raise RecoveryError("backup_unlock_requires_operator_recovery") from None
            digest = hashlib.sha256()
            with raw.open("rb") as stream:
                while chunk := stream.read(CHUNK): digest.update(chunk)
            manifest = json.dumps({"format": "linearopt-dr/1", "source": database, "mongo_version": version,
                "archive_sha256": digest.hexdigest(), "collections": counts,
                "schema": {"worker": 2, "projects": 1, "request_identity": 3}, "excluded_collections": ["_linearopt_recovery"],
                "consistency": "dedicated-standalone-fsyncLock"}, sort_keys=True).encode()
            nonce = os.urandom(12)
            header = MAGIC + nonce
            encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
            encryptor.authenticate_additional_data(header)
            fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                with os.fdopen(fd, "wb") as encrypted, raw.open("rb") as source:
                    encrypted.write(header)
                    encrypted.write(encryptor.update(struct.pack(">I", len(manifest)) + manifest))
                    while chunk := source.read(CHUNK): encrypted.write(encryptor.update(chunk))
                    encrypted.write(encryptor.finalize()); encrypted.write(encryptor.tag)
                    encrypted.flush(); os.fsync(encrypted.fileno())
            except BaseException:
                output.unlink(missing_ok=True)
                raise
        return {"status": "encrypted", "collections": len(counts), "documents": sum(counts.values()),
                "bytes": output.stat().st_size, "duration_s": round(time.monotonic()-started, 4),
                "consistency": "dedicated-standalone-fsyncLock", "algorithm": "AES-256-GCM"}
    finally:
        try:
            if locked:
                _unlock(client)
        finally:
            client.close()


def backup(uri,database,output,key_file):
    with _exclusive(uri):
        return _backup(uri,database,output,key_file)


def restore(uri, target, encrypted_file, key_file):
    started = time.monotonic()
    client = _database(uri, target)
    try:
        if client[target].list_collection_names():
            raise RecoveryError("fresh_restore_database_required")
        key = _key(key_file)
        with tempfile.TemporaryDirectory(prefix="linearopt-dr-restore-") as temporary:
            plain = Path(temporary) / "authenticated.plain"
            archive = Path(temporary) / "snapshot.archive"
            fd = os.open(plain, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with open(encrypted_file, "rb") as source, os.fdopen(fd, "wb") as out:
                header = source.read(len(MAGIC)+12)
                if not header.startswith(MAGIC) or len(header) != len(MAGIC)+12:
                    raise RecoveryError("invalid_backup_envelope")
                length = os.fstat(source.fileno()).st_size
                if length < len(header)+16:
                    raise RecoveryError("invalid_backup_envelope")
                source.seek(-16, os.SEEK_END); tag = source.read(16); source.seek(len(header))
                decoder = Cipher(algorithms.AES(key), modes.GCM(header[len(MAGIC):], tag)).decryptor()
                decoder.authenticate_additional_data(header)
                remaining = length-len(header)-16
                while remaining:
                    chunk = source.read(min(CHUNK,remaining))
                    if not chunk: raise RecoveryError("truncated_backup")
                    remaining -= len(chunk);out.write(decoder.update(chunk))
                try:out.write(decoder.finalize())
                except InvalidTag:raise RecoveryError("backup_authentication_failed") from None
            # No database writes are possible until successful authentication.
            fd = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with plain.open("rb") as source, os.fdopen(fd,"wb") as out:
                size_bytes=source.read(4)
                if len(size_bytes)!=4:raise RecoveryError("invalid_manifest")
                manifest_size=struct.unpack(">I",size_bytes)[0]
                if manifest_size>1024*1024:raise RecoveryError("invalid_manifest")
                manifest=json.loads(source.read(manifest_size))
                if manifest.get("format")!="linearopt-dr/1" or not manifest.get("source", "").startswith(PREFIXES):
                    raise RecoveryError("unsupported_backup_schema")
                if manifest.get("schema")!={"worker":2,"projects":1,"request_identity":3} or manifest.get("excluded_collections")!=["_linearopt_recovery"]:
                    raise RecoveryError("unsupported_backup_schema")
                digest=hashlib.sha256()
                while chunk:=source.read(CHUNK):digest.update(chunk);out.write(chunk)
                if digest.hexdigest()!=manifest["archive_sha256"]:raise RecoveryError("archive_integrity_failed")
            from uuid import uuid4
            client[target]["_linearopt_recovery"].insert_one({"_id":"restore","protocol":1,"state":"in_progress",
                "generation":str(uuid4()),"snapshot":manifest["archive_sha256"]})
            _tool("mongorestore",uri,["--archive="+str(archive),"--nsFrom="+manifest['source']+".*","--nsTo="+target+".*",
                "--nsExclude="+manifest['source']+"._linearopt_recovery","--stopOnError"],temporary)
            counts=_counts(client[target])
            if counts != manifest["collections"]:raise RecoveryError("restore_count_mismatch")
            client[target]["_linearopt_recovery"].update_one({"_id":"restore"},{"$set":{"state":"restored"}})
        return {"status":"restored","collections":len(counts),"documents":sum(counts.values()),
                "duration_s":round(time.monotonic()-started,4),"authenticated_before_writes":True}
    finally:client.close()
