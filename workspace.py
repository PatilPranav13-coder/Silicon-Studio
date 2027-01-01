"""Private project directories and a recoverable, single-process job queue."""

from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
import re
import shutil
from threading import RLock
import time
import uuid

from fastapi import HTTPException

from accounts import Accounts, setting
import isolated

ID = re.compile("[0-9a-f]{32}")
PENDING = {"Running", "Queued"}
# Hold enough disk for a terminal record even if the user fills the account.
RESERVE = 16384
WORKERS = 2
CAPACITY = 4
logger = logging.getLogger(__name__)


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def atomic(path, data):
    tmp = path.with_name("." + path.name + ".tmp")
    with tmp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)


def save(path, data):
    atomic(path, encode(data))


def load(path):
    return json.loads(path.read_bytes())


def folder(parent, key):
    if (
        not ID.fullmatch(key)
        or (parent / key).is_symlink()
        or not (parent / key).is_dir()
    ):
        raise HTTPException(404, "Project or run not found")
    return parent / key


def directories(parent, marker):
    if parent.is_dir():
        for path in parent.iterdir():
            if (
                ID.fullmatch(path.name)
                and not path.is_symlink()
                and (path / marker).is_file()
                and not (path / marker).is_symlink()
            ):
                yield path


def files_size(folder):
    return sum(
        p.stat().st_size for p in folder.iterdir() if p.is_file() and not p.is_symlink()
    )


def history(job):
    item = load(job / "run.json")
    if item["action"] == "Physical" and "pdk" not in item:
        item["pdk"] = load(job / "source.json")["physical"]["pdk"]
    return item


class Workspace:
    def __init__(self, root, execute):
        self.accounts = Accounts(root)
        self.users = root / "users"
        self.users.mkdir(mode=0o700, exist_ok=True)
        self.limits = dict(
            projects=setting("MAX_PROJECTS", 25),
            bytes=setting("MAX_STORAGE_MB", 1024) * 1024**2,
            active=min(CAPACITY, setting("MAX_JOBS", 2)),
            hourly=setting("JOBS_PER_HOUR", 60),
        )
        self.lock = RLock()
        self.execute = execute
        self.waiting = []
        self.running = {}
        self.closing = False
        self.pool = ThreadPoolExecutor(WORKERS, thread_name_prefix="studio")
        self.recover()

    def close(self):
        # Don't turn unstarted jobs into running ones during graceful shutdown.
        with self.lock:
            self.closing = True
        self.pool.shutdown(wait=True)

    def home(self, uid):
        path = self.users / uid
        if not ID.fullmatch(uid) or path.is_symlink():
            raise HTTPException(404)
        path.mkdir(mode=0o700, exist_ok=True)
        return path

    def project(self, uid, key):
        return folder(self.home(uid), key)

    def projects(self, uid):
        return directories(self.home(uid), "project.json")

    def usage(self, uid):
        with self.lock:
            count = used = active = 0
            for project in self.projects(uid):
                count += 1
                used += files_size(project)
                for job in directories(project, "run.json"):
                    if load(job / "run.json")["status"] in PENDING:
                        used += (job / "source.json").stat().st_size + RESERVE
                        active += 1
                    else:
                        used += files_size(job)
            return dict(
                projects=count,
                bytes=used,
                active=active,
                hourly=self.accounts.submissions(uid),
            )

    def quota(self, uid):
        return dict(usage=self.usage(uid), limits=self.limits)

    def check_bytes(self, amount):
        if amount > self.limits["bytes"]:
            raise HTTPException(
                413,
                "Storage quota exceeded. Delete old projects or runs to free space.",
            )

    def put(self, uid, key, project):
        with self.lock:
            usage = self.usage(uid)
            data = encode(project.model_dump())
            new = key == "new"
            if new:
                if usage["projects"] >= self.limits["projects"]:
                    raise HTTPException(
                        409,
                        "Project quota reached. Delete a project to create another.",
                    )
                directory = self.home(uid) / uuid.uuid4().hex
                previous = 0
            else:
                directory = self.project(uid, key)
                previous = (directory / "project.json").stat().st_size
            if len(data) > previous:
                self.check_bytes(usage["bytes"] + len(data) - previous)
            if new:
                directory.mkdir(mode=0o700)
            atomic(directory / "project.json", data)
            return directory.name

    def remove(self, uid, key, job_id=None):
        with self.lock:
            project = self.project(uid, key)
            target = folder(project, job_id) if job_id else project
            for path in directories(project, "run.json"):
                run = load(path / "run.json")
                if run["status"] in PENDING and (
                    not job_id or path == target or run.get("layout") == job_id
                ):
                    raise HTTPException(409, "Wait for the dependent jobs to finish")
            shutil.rmtree(target)

    def submit(self, uid, key, project, metadata, update=True):
        with self.lock:
            directory = self.project(uid, key)
            if layout := metadata.get("layout"):
                source = history(folder(directory, layout))
                if (
                    metadata["action"] != "Sandbox"
                    or source["action"] != "Physical"
                    or source["status"] != "Passed"
                ):
                    raise HTTPException(409, "Select a finished physical run")
            usage = self.usage(uid)
            if usage["active"] >= self.limits["active"]:
                raise HTTPException(429, "Your active job quota is full")
            if self.closing or len(self.running) + len(self.waiting) >= CAPACITY:
                raise HTTPException(429, "Shared job queue full. Try again later.")
            data = encode(project.model_dump())
            delta = (
                len(data) - (directory / "project.json").stat().st_size if update else 0
            )
            self.check_bytes(usage["bytes"] + max(delta, 0) + len(data) + RESERVE)
            self.accounts.submissions(uid, charge=True, limit=self.limits["hourly"])
            job = directory / uuid.uuid4().hex
            meta = dict(
                metadata,
                id=job.name,
                status="Queued",
                stage="Queued",
                submitted=time.time(),
            )
            # The directory rename commits the complete snapshot to the durable queue.
            staging = directory / (".pending-" + job.name)
            staging.mkdir(mode=0o700)
            try:
                atomic(staging / "source.json", data)
                save(staging / "run.json", meta)
                if update:
                    atomic(directory / "project.json", data)
                staging.rename(job)
            finally:
                if staging.exists():
                    shutil.rmtree(staging)
            self.waiting.append((uid, job))
            self.dispatch()
            return load(job / "run.json")

    def recover(self):
        with self.lock:
            for home in self.users.iterdir():
                if (
                    not ID.fullmatch(home.name)
                    or home.is_symlink()
                    or not home.is_dir()
                ):
                    continue
                for project in self.projects(home.name):
                    for temp in project.glob(".pending-*"):
                        if (
                            ID.fullmatch(temp.name[9:])
                            and not temp.is_symlink()
                            and temp.is_dir()
                        ):
                            shutil.rmtree(temp)
                    for job in directories(project, "run.json"):
                        try:
                            record = load(job / "run.json")
                            if (
                                not isinstance(record, dict)
                                or not {"status", "action"} <= record.keys()
                            ):
                                raise ValueError("Missing run metadata")
                        except (ValueError, UnicodeError):
                            # A damaged record must not prevent unrelated accounts from opening.
                            logger.warning("Skipping damaged job %s", job.name)
                            isolated.stop_orphan(job.name)
                            (job / "run.json").replace(job / "run.invalid")
                            record = dict(
                                id=job.name,
                                action="Unknown",
                                status="Failed",
                                stage="Damaged metadata",
                            )
                            save(job / "run.json", record)
                            continue
                        if record["status"] == "Running":
                            isolated.stop_orphan(job.name)
                            self.interrupt(job, record)
                        elif record["status"] == "Queued":
                            if (job / "source.json").is_file() and not (
                                job / "source.json"
                            ).is_symlink():
                                self.waiting.append((home.name, job))
                            else:
                                record.update(
                                    status="Failed", stage="Missing input snapshot"
                                )
                                save(job / "run.json", record)
            self.waiting.sort(
                key=lambda entry: load(entry[1] / "run.json").get("submitted", 0)
            )
            self.dispatch()

    @staticmethod
    def interrupt(job, record):
        record.pop("stats", None)
        record.pop("review", None)
        record.update(status="Interrupted", stage="Interrupted", ended=time.time())
        staging = job / ".work"
        if staging.is_dir() and not staging.is_symlink():
            shutil.rmtree(staging)
        atomic(
            job / "log",
            b"Execution was interrupted. Retry to run the saved inputs again.\n",
        )
        save(job / "run.json", record)

    def dispatch(self):
        # One executing job per user. Skip over a user's queued jobs while busy.
        while not self.closing and len(self.running) < WORKERS:
            index = next(
                (
                    i
                    for i, (uid, _) in enumerate(self.waiting)
                    if uid not in self.running
                ),
                None,
            )
            if index is None:
                break
            uid, job = self.waiting.pop(index)
            self.running[uid] = job
            self.pool.submit(self.process, uid, job)

    def process(self, uid, job):
        record = None
        try:
            record = load(job / "run.json")
            record.update(status="Running", stage="Starting", started=time.time())
            save(job / "run.json", record)
            staging = job / ".work"
            staging.mkdir(mode=0o700)
            with isolated.job_scope(job.name):
                self.execute(staging, load(job / "source.json"), record)
            with self.lock:
                record["ended"] = time.time()
                record.pop("stage", None)
                # Workers cannot consume the bytes reserved for other live jobs.
                cost = files_size(staging) + len(encode(record))
                if self.usage(uid)["bytes"] - RESERVE + cost > self.limits["bytes"]:
                    record.pop("stats", None)
                    record.pop("review", None)
                    record.update(status="Failed", stage="Storage quota exceeded")
                    atomic(
                        job / "log",
                        b"Storage quota exceeded. Outputs discarded. Free space and retry.\n",
                    )
                    shutil.rmtree(staging)
                else:
                    for file in staging.iterdir():
                        if (
                            file.is_symlink()
                            or not file.is_file()
                            or file.name in ("source.json", "run.json")
                        ):
                            raise ValueError("Invalid output")
                        file.replace(job / file.name)
                    staging.rmdir()
                save(job / "run.json", record)
        except Exception:
            logger.exception("Job %s interrupted", job.name)
            if record:
                with self.lock:
                    self.interrupt(job, record)
        finally:
            with self.lock:
                self.running.pop(uid, None)
                self.dispatch()
