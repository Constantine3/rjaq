// CLI versions of the read/write calls from jaq-fmts/tests/formats.rs.
#[path = "common/bridge.rs"]
mod bridge;
use bridge::{report, run, values};
use serde_json::json;

fn jc(json: &str, cbor_hex: &str) {
    let input = decode_hex(cbor_hex).unwrap();
    let expected = values(json.as_bytes()).unwrap();
    let read = run(&["--from", "cbor", "-c", "."], &input);
    let write = run(&["--from", "cbor", "--to", "cbor", "."], &input);
    let back = run(&["--from", "cbor", "-c", "."], &write.stdout);
    let parsed = read.status.success() && values(&read.stdout).is_ok_and(|v| v == expected);
    let encoded = write.status.success()
        && jaq_fmts::read::cbor::parse_many(&write.stdout)
            .collect::<Result<Vec<_>, _>>()
            .is_ok_and(|v| v == expected);
    let decoded = back.status.success() && values(&back.stdout).is_ok_and(|v| v == expected);
    report(
        parsed && encoded && decoded,
        json!({"hex":cbor_hex, "expected":json, "read":parsed, "write":encoded, "reread":decoded}),
        if !parsed {
            &read
        } else if !encoded {
            &write
        } else {
            &back
        },
    );
}

fn cbor_fail(cbor_hex: &str) {
    let input = decode_hex(cbor_hex).unwrap();
    let read = run(&["--from", "cbor", "-c", "."], &input);
    report(
        read.status.code() == Some(5) && !read.stderr.is_empty(),
        json!({"hex":cbor_hex, "expected":"parse error"}),
        &read,
    );
}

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
fn xml() {
    let xml = include_bytes!("xml/test.xhtml");
    let json = include_bytes!("xml/test.json");
    from(&["--from", "xml", "-c", "."], xml, json);
    let args = ["--to", "xml", "."];
    let write = run(&args, json);
    report(
        write.status.success() && write.stdout == xml,
        json!({"args":args}),
        &write,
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
