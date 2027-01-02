"""Job and step evidence for the protected rjaq checks workflow."""

CHECKOUT = "Run actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
STABLE = "Compare the verified CLI with jq and jaq releases"
STEPS = {
    "checks": (
        "Check Rattle dialect, translations, roadmap and charts",
        "Check failure propagation and differential diagnostics",
        "Check release metadata, reports and assets",
    ),
    "core": (
        "Install the trace tool and pinned upstream test tools",
        "Build with Rattle proofs and run the core and pinned upstream suites",
        "Check offline execution and file replacement in the verified CLI",
        STABLE,
    ),
}
# Some reviewed member runs predate the pinned controls. Only the integration
# run tests their combined result on current main, with every current step.
EARLIER = "Build with Rattle proofs and run native, CLI and differential tests"


def step_names(commands):
    return ("Set up job", CHECKOUT, *commands, "Post " + CHECKOUT, "Complete job")


def verify_jobs(jobs, head, run_id, attempt, *, behind=False):
    if type(attempt) is not int or attempt < 1:
        raise ValueError("invalid workflow attempt")
    rows = jobs["jobs"]
    if jobs["total_count"] != len(rows) or len(rows) != len(STEPS) or {j["name"] for j in rows} != STEPS.keys():
        raise ValueError("incomplete or ambiguous job list")
    ids = {}
    for job in rows:
        name = job["name"]
        if not (job["head_sha"] == head and job["status"] == "completed" and job["conclusion"] == "success"
                and job["run_id"] == run_id and job["run_attempt"] == attempt
                and type(job["id"]) is int and job["id"] > 0 and job["id"] not in ids.values()):
            raise ValueError(f"invalid {name} job, rerun the complete workflow")
        approved = [step_names(STEPS[name])]
        if behind and name == "core":
            approved.extend([step_names((EARLIER,)), step_names((EARLIER, STABLE))])
        steps = job["steps"]
        if (not steps or any(s["status"] != "completed" or s["conclusion"] != "success" for s in steps)
                or tuple(s["name"] for s in steps) not in approved):
            raise ValueError(f"missing, skipped or unexpected step in {name}")
        ids[name] = job["id"]
    return ids
