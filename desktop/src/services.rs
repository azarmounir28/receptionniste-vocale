//! Starts the Python server and n8n in the background, if they are not already running.
//! When the bubble is closed, Windows closes them too.
use std::{
    fs::File,
    net::{SocketAddr, TcpStream},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    time::Duration,
};

pub const SERVER_PORT: u16 = 8600;
const N8N_PORT: u16 = 5678;

pub fn answers(port: u16) -> bool {
    TcpStream::connect_timeout(&SocketAddr::from(([127, 0, 0, 1], port)), Duration::from_millis(300)).is_ok()
}

/// The folder that contains server.py, looked for around the program.
fn project() -> Option<PathBuf> {
    let program = std::env::current_exe().ok()?;
    program.ancestors().skip(1).take(6)
        .flat_map(|folder| [folder.to_path_buf(), folder.join("receptionniste-vocale")])
        .find(|folder| folder.join("server.py").exists())
}

fn python(project: &Path) -> PathBuf {
    [project.join("../.venv/Scripts/python.exe"), project.join(".venv/Scripts/python.exe")]
        .into_iter().find(|p| p.exists()).unwrap_or_else(|| "python".into())
}

/// Returns a message in French if the server could not be started.
pub fn start_all() -> Option<String> {
    let Some(project) = project() else {
        return Some("Je ne trouve pas server.py. Laissez ce programme dans le dossier du projet.".into());
    };
    let python = python(&project);
    let _ = std::fs::create_dir_all(project.join("runtime"));
    let mut trouble = None;
    if !answers(SERVER_PORT) {
        if let Err(error) = run(&python, &project, &["server.py", "--no-browser"], "server.log") {
            trouble = Some(format!("Le serveur ne démarre pas : {error}"));
        }
    }
    if !answers(N8N_PORT) && project.join("../n8n-app/installed.txt").exists() {
        let _ = run(&python, &project, &["n8n/launch.py"], "n8n.log");     // without n8n, the built-in agent answers
    }
    trouble
}

fn run(python: &Path, project: &Path, args: &[&str], log: &str) -> std::io::Result<()> {
    let output = File::create(project.join("runtime").join(log))?;
    let mut command = Command::new(python);
    command.args(args).current_dir(project).env("PYTHONUTF8", "1").env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::null()).stdout(output.try_clone()?).stderr(output);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    let child = command.spawn()?;
    close_with_us(&child);
    Ok(())
}

/// A Windows "job": the programs inside it stop when ours stops, even after a crash.
#[cfg(windows)]
fn close_with_us(child: &std::process::Child) {
    use std::{mem, os::windows::io::AsRawHandle, ptr, sync::OnceLock};
    use windows_sys::Win32::System::JobObjects::*;
    static JOB: OnceLock<usize> = OnceLock::new();
    let job = *JOB.get_or_init(|| unsafe {
        let job = CreateJobObjectW(ptr::null(), ptr::null());
        let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = mem::zeroed();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(job, JobObjectExtendedLimitInformation, (&raw const limits).cast(), mem::size_of_val(&limits) as u32);
        job as usize
    });
    unsafe { AssignProcessToJobObject(job as _, child.as_raw_handle() as _) };
}
#[cfg(not(windows))]
fn close_with_us(_: &std::process::Child) {}
