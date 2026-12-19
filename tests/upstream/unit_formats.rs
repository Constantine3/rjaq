//! CLI observations for jaq-fmts' private unit tests.
#[path = "common/bridge.rs"]
mod bridge;
#[path = "../src/read/logfmt_bytes.rs"]
mod logfmt_bytes;

use bridge::{report, run, values};
use serde_json::json;

// Keep each original assertion on the low-level pairs. The CLI exposes
// complete rows, after jaq has discarded valueless pairs and parsed numbers.
fn parse(input: &[u8]) -> impl Iterator<Item = logfmt_bytes::Pair> + '_ {
    let expected: Vec<_> = jaq_fmts::read::logfmt::parse_many(input).collect();
    let args = ["-c", "--from", "logfmt", "."];
    let read = run(&args, input);
    let passed = read.status.success() && values(&read.stdout).is_ok_and(|v| v == expected);
    report(
        passed,
        json!({"args":args, "input":String::from_utf8_lossy(input),
               "expected":expected.iter().map(ToString::to_string).collect::<Vec<_>>() }),
        &read,
    );
    logfmt_bytes::parse(input)
}

include!("read_logfmt.inc");

fn write(args: &[&str], input: &str, expected: &str) {
    let output = run(args, input.as_bytes());
    report(
        output.status.success() && output.stdout == expected.as_bytes(),
        json!({"args":args, "input":input, "expected":expected}),
        &output,
    );
}

mod write_logfmt {
    // Logfmt writes strings in the context of a key/value pair.
    fn check(input: &[u8], expected: &[u8]) {
        let row = super::json!({"v":std::str::from_utf8(input).unwrap()});
        let expected = format!("v={}\n", std::str::from_utf8(expected).unwrap());
        super::write(&["--to", "logfmt", "."], &row.to_string(), &expected);
    }

    macro_rules! assert_eq {
        (str_esc($s:expr), $expected:expr) => {
            check($s, $expected)
        };
    }

    include!("write_logfmt.inc");
}

mod write_yaml {
    fn check(input: &[u8], quote: bool) {
        let text = std::str::from_utf8(input).unwrap();
        let json = super::json!(text).to_string();
        let expected = format!("{}\n", if quote { &json } else { text });
        super::write(&["-j", "--to", "yaml", "."], &json, &expected);
    }

    macro_rules! assert {
        (must_quote($s:expr)) => {
            check($s, true)
        };
        (!must_quote($s:expr)) => {
            check($s, false)
        };
    }

    include!("write_yaml.inc");
}
