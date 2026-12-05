"""Keep recoverable campaign state and private run records outside the project."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def private_path(path: Path) -> Path:
    path = path.expanduser().resolve()
    if path.is_relative_to(PROJECT_ROOT):
        raise ValueError("Keep ROMs, saves, captures, and keys outside the project.")
    return path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def atomic_file(path: Path):
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as file:
        temporary = Path(file.name)
        try:
            yield file
            file.flush()
            os.fsync(file.fileno())
            file.close()
            temporary.replace(path)
            if os.name != "nt":
                directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            file.close()
            temporary.unlink(missing_ok=True)


def write_json(path: Path, value: dict) -> None:
    with atomic_file(path) as file:
        file.write(json.dumps(value, ensure_ascii=False).encode("utf-8"))


@contextmanager
def campaign_lock(directory: Path):
    with (directory / "campaign.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise RuntimeError("This campaign is already running.") from error
        else:
            import fcntl

            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError("This campaign is already running.") from error
        yield


class Storage:
    def __init__(self, directory: Path, *, create: bool = True):
        self.directory = private_path(directory)
        if create:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.directory.exists() and os.name != "nt" and self.directory.stat().st_mode & 0o077:
            raise PermissionError("Use a private campaign directory with mode 0700.")

    def load(self) -> tuple[bytes, dict] | None:
        checkpoint = self.directory / "checkpoint.zip"
        if not checkpoint.exists():
            return None
        with ZipFile(checkpoint) as archive:
            return archive.read("emulator.state"), json.loads(archive.read("policy.json"))

    def save(self, emulator: bytes, policy: dict) -> None:
        with atomic_file(self.directory / "checkpoint.zip") as file:
            with ZipFile(file, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("emulator.state", emulator)
                archive.writestr("policy.json", json.dumps(policy, ensure_ascii=False))

    def record(self, event: str, **fields) -> None:
        payload = {"at": utc_now(), "event": event, **fields}
        with (self.directory / "events.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def status(self) -> dict:
        path = self.directory / "status.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def set_status(self, **fields) -> None:
        write_json(self.directory / "status.json", {"updated_at": utc_now(), **fields})

    def request_start(self) -> bool:
        status = self.status()
        if status.get("phase") != "running" or status.get("waiting_for_start") is not True:
            return False
        write_json(self.directory / "start-request", {"run_id": status["run_id"]})
        return True

    def should_start(self, run_id: str) -> bool:
        path = self.directory / "start-request"
        return path.exists() and json.loads(path.read_text(encoding="utf-8"))["run_id"] == run_id

    def start_gate_released(self) -> bool:
        return (self.directory / "start-accepted").is_file()

    def release_start_gate(self, run_id: str) -> None:
        write_json(self.directory / "start-accepted", {"run_id": run_id})

    def request_stop(self) -> bool:
        status = self.status()
        if status.get("phase") != "running":
            return False
        write_json(self.directory / "stop-request", {"run_id": status["run_id"]})
        return True

    def should_stop(self, run_id: str) -> bool:
        path = self.directory / "stop-request"
        return path.exists() and json.loads(path.read_text(encoding="utf-8"))["run_id"] == run_id
