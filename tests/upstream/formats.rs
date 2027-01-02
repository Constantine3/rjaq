// CLI versions of the read/write calls from jaq-fmts/tests/formats.rs.
#[path = "common/bridge.rs"]
mod bridge;
use bridge::{report, run, values};
use serde_json::json;

fn from(args: &[&str], input: &[u8], json: &[u8]) {
    let expected = values(json).unwrap();
    let read = run(args, input);
    let passed = read.status.success() && values(&read.stdout).is_ok_and(|v| v == expected);
    report(passed, json!({"args":args}), &read);
}

#[test]
fn toml() {
    from(
        &["--from", "toml", "-c", "."],
        include_bytes!("toml/test.toml"),
        include_bytes!("toml/test.json"),
    );
}

#[test]
fn logfmt() {
    from(
        &["-Rc", "fromlogfmt"],
        include_bytes!("logfmt/test.log"),
        include_bytes!("logfmt/test.json"),
    );
}
