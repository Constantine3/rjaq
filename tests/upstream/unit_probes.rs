//! Public observations corresponding to Rust-private implementation tests.
//! --cargo-tests separately runs those private APIs on a clean upstream tree.
#[path = "common/bridge.rs"]
mod bridge;

use bridge::{report, run, values, yields};
use jaq_json::Val;
use serde_json::json;

fn check(input: &str, code: &str, expected: &str) {
    let x = jaq_json::read::parse_single(input.as_bytes()).unwrap();
    let ys = values(expected.as_bytes()).unwrap();
    yields(x, code, ys.into_iter().map(Ok));
}

#[test]
fn doctest_jaq_core_lib() {
    check(r#"["Hello", "world"]"#, ".[]", r#""Hello" "world""#);
}

#[test]
fn doctest_jaq_core_load_parse() {
    check("null", "[] | .[]", "");
}

#[test]
fn precedence_climbing() {
    check("null", "1 + 2 * 3 - 6 / 2", "4");
}

#[test]
fn lazy_is_lazy() {
    check("null", "first(0, error)", "0");
}

#[test]
fn rc_list() {
    let input = "[0,1,2]";
    check(input, ".", input);
    for (i, (tail, element)) in [
        ("[0,1,2]", "0"),
        ("[1,2]", "1"),
        ("[2]", "2"),
        ("[]", "null"),
    ]
    .into_iter()
    .enumerate()
    {
        check(input, &format!(".[{i}:]"), tail);
        check(input, &format!(".[{i}]"), element);
    }
}

#[test]
fn rc_lazy_list_drop() {
    check("null", "[range(100000)] | add", "4999950000");
}

#[test]
fn wrap_test() {
    for (i, expected) in [(0, "0"), (8, "null"), (-1, "3"), (-4, "0"), (-8, "null")] {
        check("[0,1,2,3]", &format!(".[{i}]"), expected);
    }
}

#[test]
fn hash_nums() {
    // Equality and distinctness after deduplication are visible at the CLI.
    for (pair, size) in [
        ("[4096,4096.0]", "1"),
        ("[0.0,0]", "1"),
        ("[3.0,3]", "1"),
        ("[0.2,0.4]", "2"),
        ("[3.141592653589793,3]", "2"),
        ("[0.2,1]", "2"),
        ("[1,2]", "2"),
    ] {
        check(pair, "unique | length", size);
    }
}

mod compiler {
    use super::*;

    // Upstream inspects internal CallType tags. The CLI can compile each
    // filter on an empty stream, including the intentionally divergent ones.
    macro_rules! assert_eq {
        (*calls_in($code:expr), [$($kind:ident),*]) => {{
            let output = run(&["-c", "--", $code], b"");
            report(output.status.success() && output.stdout.is_empty(),
                   json!({"filter":$code, "input":"", "expected":[]}), &output);
        }};
    }

    include!("tco.inc");
}

#[test]
fn deep_tail_calls() {
    for code in [
        "def f: if . > 0 then . - 1 | f else . end; f",
        "def f: if . > 0 then . - 1 | (def g: f; g) else . end; f",
    ] {
        check("100000", code, "0");
    }
}

mod floats {
    use super::*;

    // At the CLI floor, round and ceil map finite results to integers,
    // whereas trunc retains a floating point result, including -0.0.
    fn check_float(op: &str, x: f64, expected: f64) {
        let input = Val::from(x).to_string();
        let output = run(&["-c", "--", op], input.as_bytes());
        let passed = output.status.success()
            && values(&output.stdout).is_ok_and(|vals| match vals.as_slice() {
                [Val::Num(jaq_json::Num::Float(n))] if expected.is_nan() => n.is_nan(),
                [n] if op == "trunc" && expected == 0.0 => {
                    n.to_string() == Val::from(expected).to_string()
                }
                [n] => *n == Val::from(expected),
                _ => false,
            });
        report(
            passed,
            json!({"filter":op, "input":input, "expected":[Val::from(expected).to_string()]}),
            &output,
        );
    }

    macro_rules! assert_same {
        (super::$op:ident($x:expr), $expected:expr) => {
            check_float(stringify!($op), $x, $expected)
        };
    }

    include!("float.inc");
}
