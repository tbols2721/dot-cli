use crate::protocol::{self, FILE_LIMIT, Result};
use rustix::{
    fd::{AsRawFd, OwnedFd},
    fs::{self, AtFlags, FileType, FlockOperation, Mode, OFlags, Stat},
    io::Errno,
    process::{getuid, umask},
};
use serde_json::Value;
use std::{
    fs::File,
    io::{Read, Write},
    thread,
    time::{Duration, Instant},
};

const ACCESS: &str = "Local inbox error; check path, ownership and envelope integrity.";
fn mode(s: &Stat) -> u32 {
    s.st_mode & 0o7777
}
fn private(s: &Stat) -> bool {
    FileType::from_raw_mode(s.st_mode) == FileType::RegularFile
        && s.st_uid == getuid().as_raw()
        && mode(s) == 0o600
        && s.st_nlink == 1
}
fn trusted(s: &Stat) -> bool {
    let uid = getuid().as_raw();
    FileType::from_raw_mode(s.st_mode) == FileType::Directory
        && (s.st_uid == 0 || s.st_uid == uid)
        && (mode(s) & 0o022 == 0 || (s.st_uid == 0 && mode(s) & 0o1000 != 0))
}
fn same(a: &Stat, b: &Stat) -> bool {
    a.st_dev == b.st_dev
        && a.st_ino == b.st_ino
        && a.st_mode == b.st_mode
        && a.st_uid == b.st_uid
        && a.st_nlink == b.st_nlink
        && a.st_size == b.st_size
        && a.st_mtime == b.st_mtime
        && a.st_mtime_nsec == b.st_mtime_nsec
        && a.st_ctime == b.st_ctime
        && a.st_ctime_nsec == b.st_ctime_nsec
}
fn no_git(fd: &OwnedFd) -> Result<()> {
    match fs::statat(fd, ".git", AtFlags::SYMLINK_NOFOLLOW) {
        Err(Errno::NOENT) => Ok(()),
        Ok(_) => Err("Inbox must be outside Git checkouts."),
        Err(_) => Err(ACCESS),
    }
}
pub struct Inbox {
    fd: OwnedFd,
}
impl Inbox {
    pub fn open(path: &str, create: bool) -> Result<Self> {
        let parts = path
            .strip_prefix('/')
            .ok_or("Inbox must be an explicit absolute non-root directory.")?;
        if parts.is_empty() || parts.split('/').any(|p| matches!(p, "" | "." | "..")) {
            return Err("Inbox path must not contain empty, dot or parent components.");
        }
        umask(Mode::from_raw_mode(0o077));
        let flags = OFlags::RDONLY | OFlags::DIRECTORY | OFlags::NOFOLLOW | OFlags::CLOEXEC;
        let mut fd = fs::open("/", flags, Mode::empty()).map_err(|_| ACCESS)?;
        let items: Vec<_> = parts.split('/').collect();
        for (i, part) in items.iter().enumerate() {
            if !trusted(&fs::fstat(&fd).map_err(|_| ACCESS)?) {
                return Err("Inbox ancestors must be trusted directories.");
            }
            no_git(&fd)?;
            if create && i + 1 == items.len() {
                match fs::mkdirat(&fd, *part, Mode::from_raw_mode(0o700)) {
                    Ok(()) => fs::fsync(&fd).map_err(|_| ACCESS)?,
                    Err(Errno::EXIST) => {}
                    Err(_) => return Err(ACCESS),
                }
            }
            fd = fs::openat(&fd, *part, flags, Mode::empty()).map_err(|_| ACCESS)?;
        }
        let info = fs::fstat(&fd).map_err(|_| ACCESS)?;
        if info.st_uid != getuid().as_raw() || mode(&info) != 0o700 {
            return Err("Inbox must be owned by this user with mode 0700.");
        }
        no_git(&fd)?;
        let deadline = Instant::now() + Duration::from_secs(2);
        loop {
            match fs::flock(&fd, FlockOperation::NonBlockingLockExclusive) {
                Ok(()) => break,
                Err(Errno::AGAIN) => {
                    if Instant::now() >= deadline {
                        return Err("Inbox busy. Retry explicitly.");
                    }
                    thread::sleep(Duration::from_millis(25));
                }
                Err(_) => return Err(ACCESS),
            }
        }
        Ok(Self { fd })
    }

    fn name(rid: &str, kind: &str) -> Result<String> {
        protocol::check_id(rid)?;
        if !matches!(
            kind,
            "draft"
                | "denied"
                | "request"
                | "reply"
                | "mail-draft"
                | "mail-denied"
                | "mail-prepared"
                | "mail-reply"
                | "mail-sent-binding"
        ) {
            return Err("Unsupported kind.");
        }
        Ok(format!("{rid}.{kind}.json"))
    }

    pub fn read(&self, rid: &str, kind: &str, optional: bool) -> Result<Option<Value>> {
        let name = Self::name(rid, kind)?;
        let path_fd = match fs::openat(
            &self.fd,
            name.as_str(),
            OFlags::PATH | OFlags::NOFOLLOW | OFlags::CLOEXEC,
            Mode::empty(),
        ) {
            Ok(fd) => fd,
            Err(Errno::NOENT) if optional => return Ok(None),
            Err(Errno::NOENT) => return Err("Expected local envelope is missing."),
            Err(_) => return Err(ACCESS),
        };
        let before = fs::fstat(&path_fd).map_err(|_| ACCESS)?;
        if !private(&before) || before.st_size <= 0 || before.st_size as u64 > FILE_LIMIT as u64 {
            return Err("Unsafe or oversized local envelope.");
        }
        // O_PATH inspected first; opening a FIFO, device or symlink as a
        // data file is never attempted. Linux procfs refers to held FD.
        let fd = fs::open(
            format!("/proc/self/fd/{}", path_fd.as_raw_fd()),
            OFlags::RDONLY | OFlags::NONBLOCK | OFlags::CLOEXEC,
            Mode::empty(),
        )
        .map_err(|_| ACCESS)?;
        if !same(&before, &fs::fstat(&fd).map_err(|_| ACCESS)?) {
            return Err("Local envelope changed during read.");
        }
        let mut f = File::from(fd);
        let mut data = Vec::with_capacity(before.st_size as usize);
        (&mut f)
            .take((FILE_LIMIT + 1) as u64)
            .read_to_end(&mut data)
            .map_err(|_| ACCESS)?;
        let after = fs::fstat(&f).map_err(|_| ACCESS)?;
        let current =
            fs::statat(&self.fd, name.as_str(), AtFlags::SYMLINK_NOFOLLOW).map_err(|_| ACCESS)?;
        if !same(&before, &after)
            || !same(&after, &current)
            || data.len() != before.st_size as usize
            || data.len() > FILE_LIMIT
        {
            return Err("Local envelope changed during read.");
        }
        Ok(Some(protocol::parse(&data)?))
    }

    pub fn publish(&self, rid: &str, kind: &str, value: &Value) -> Result<()> {
        let target = Self::name(rid, kind)?;
        let temp = format!(".pending-{}", protocol::random_hex()?);
        let data = protocol::canonical(value);
        if data.len() > FILE_LIMIT {
            return Err("Local envelope exceeds storage bound.");
        }
        let fd = fs::openat(
            &self.fd,
            temp.as_str(),
            OFlags::WRONLY | OFlags::CREATE | OFlags::EXCL | OFlags::NOFOLLOW | OFlags::CLOEXEC,
            Mode::from_raw_mode(0o600),
        )
        .map_err(|_| ACCESS)?;
        let outcome = (|| {
            let mut f = File::from(fd);
            f.write_all(data.as_bytes()).map_err(|_| ACCESS)?;
            f.sync_all().map_err(|_| ACCESS)?;
            drop(f);
            fs::linkat(
                &self.fd,
                temp.as_str(),
                &self.fd,
                target.as_str(),
                AtFlags::empty(),
            )
            .map_err(|_| ACCESS)?;
            fs::fsync(&self.fd).map_err(|_| ACCESS)
        })();
        // Cleanup is limited to the random file created above, never target.
        let cleanup = fs::unlinkat(&self.fd, temp.as_str(), AtFlags::empty()).map_err(|_| ACCESS);
        let sync = fs::fsync(&self.fd).map_err(|_| ACCESS);
        outcome.and(cleanup).and(sync)
    }
}
