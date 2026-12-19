// Included in the isolated upstream test crates, never linked into rjaq.
#![allow(dead_code)]

use jaq_json::{read, Val, ValR};
use serde_json::{json, Value};
use std::fs::{self, File, OpenOptions};
use std::io::Write;
use std::process::{Command, ExitStatus, Stdio};
use std::{env, thread};

pub struct Run {
    pub status: ExitStatus,
    pub stdout: Vec<u8>,
    pub stderr: String,
}

pub fn run(args: &[&str], input: &[u8]) -> Run {
    // The driver runs one test thread at a time. Regular files allow a hard
    // output size limit even when a broken generator produces infinite values.
    let mut child = Command::new("timeout")
        .args(["-k", "1"])
        .arg(env::var_os("RJAQ_TIMEOUT").unwrap())
        .arg(env::var_os("RJAQ_BINARY").unwrap())
        .args(args)
        .current_dir("../jaq")
        .stdin(Stdio::piped())
        .stdout(File::create("candidate.out").unwrap())
        .stderr(File::create("candidate.err").unwrap())
        .spawn()
        .unwrap();
    // An early diagnostic can close the input pipe.
    let written = child.stdin.take().unwrap().write_all(input);
    let status = child.wait().unwrap();
    if status.success() {
        written.unwrap();
    }
    Run {
        status,
        stdout: fs::read("candidate.out").unwrap(),
        stderr: fs::read_to_string("candidate.err").unwrap(),
    }
}

pub fn report(ok: bool, mut row: Value, run: &Run) {
    row["test"] = json!(thread::current().name().unwrap());
    row["passed"] = json!(ok);
    if !ok {
        row["exit"] = json!(run.status.code());
        row["stderr"] = json!(run.stderr.chars().take(2048).collect::<String>());
        row["stdout"] = json!(String::from_utf8_lossy(
            &run.stdout[..run.stdout.len().min(2048)]
        ));
    }
    let mut log = OpenOptions::new()
        .create(true)
        .append(true)
        .open(env::var_os("RJAQ_LOG").unwrap())
        .unwrap();
    writeln!(log, "{row}").unwrap();
}

pub fn values(bytes: &[u8]) -> Result<Vec<Val>, read::Error> {
    read::parse_many(bytes).collect()
}

pub fn yields(x: Val, code: &str, ys: impl Iterator<Item = ValR>) {
    let input = x.to_string();
    let run = run(&["-c", "--", code], input.as_bytes());
    let mut expected = Vec::new();
    let mut error = None;
    for item in ys {
        assert!(error.is_none(), "a CLI error terminates the result stream");
        match item {
            Ok(value) => expected.push(value),
            Err(e) => error = Some(e.to_string()),
        }
    }
    let status_ok = match &error {
        None => run.status.success(),
        Some(e) => {
            let message = run.stderr.trim_end();
            let message = message
                .strip_prefix("Error: ")
                .or_else(|| message.strip_prefix("rjaq: "))
                .unwrap_or(message);
            run.status.code() == Some(5) && message == e
        }
    };
    let passed = status_ok && values(&run.stdout).is_ok_and(|v| v == expected);
    report(
        passed,
        json!({
            "input": input,
            "filter": code,
            "expected": expected.iter().map(ToString::to_string).collect::<Vec<_>>(),
            "error": error,
        }),
        &run,
    );
}

pub fn golden(args: &[&str], input: &str, expected: &str) -> std::io::Result<()> {
    let run = run(args, input.as_bytes());
    let passed = run.status.success()
        && std::str::from_utf8(&run.stdout)
            .is_ok_and(|s| s.replace('\r', "").trim() == expected.trim());
    report(
        passed,
        json!({"args":args, "input":input, "expected":expected}),
        &run,
    );
    Ok(())
}
