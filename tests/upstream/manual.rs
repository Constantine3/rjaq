// run.py prepends the pinned Tests iterator from jaq/src/tests.rs.
#[path = "common/bridge.rs"]
mod bridge;

#[test]
fn examples() {
    for example in Tests::new(include_str!("manual.tests").lines()) {
        let input = jaq_json::read::parse_single(example.input.as_bytes()).unwrap();
        let expected = bridge::values(example.output.join("\n").as_bytes()).unwrap();
        bridge::yields(input, example.filter, expected.into_iter().map(Ok));
    }
}
