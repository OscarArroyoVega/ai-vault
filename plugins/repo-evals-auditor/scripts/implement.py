#!/usr/bin/env python3
"""Claude's side of the implementation: from the audit to tracing, datasets and evals, with the person deciding.

    implement.py open <repo> [--no-browser]       start the site and print its address; without an audit, the person
                                                  can ask for one there
    implement.py questions <repo>                 show .repo-audit/implement/questions.json
    implement.py next <repo> [--wait 540]         wait for the next job and print it as JSON; the work of a step
                                                  comes in a few words, for a helper that reads it whole with:
    implement.py job <repo>                       print the present job with all that a clean context needs
    implement.py plan <repo>                      show .repo-audit/implement/plan.json for approval, with its
                                                  diagrams from diagram.json beside it
    implement.py diagram <repo>                   show new diagrams for a plan that is shown already
    implement.py show <repo>                      print the index of the plan, with the state of each check

During an approved step:
    implement.py say <repo> "<text>"              show what is being worked on now
    implement.py run <repo> --check STEP/SUBSTEP/CHECK [--should-fail] -- <command>
                                                  run a check and record its real result
    implement.py built <repo> --substep STEP/SUBSTEP --summary "<text>" (--commit SHA | --no-change)
             [--later "<text>"]                   a substep is finished; --later is what other substeps must know
                                                  and cannot see in the code, such as a port or a command that works
    implement.py listed <repo> --substep STEP/SUBSTEP
                                                  rows that an LLM wrote in this substep, for people to check after the
                                                  first run: takes .repo-audit/implement/list.json
    implement.py prepared <repo> --substep STEP/SUBSTEP [--commit SHA]
                                                  a part of the person is ready for them: takes .repo-audit/implement/prepared.json
                                                  with the guide, and the list to check; the commit is for a corrected list
    implement.py stuck <repo> "<question>" (--substep STEP/SUBSTEP | --step STEP)
                                                  ask the person something before going on
    implement.py undone <repo> --step STEP        a step was undone as asked
    implement.py found <repo> [--substep STEP/SUBSTEP]
                                                  add the findings in .repo-audit/implement/found.json to the
                                                  improvement report: bugs, fixes and other things seen on the way
    implement.py done <repo> "<text>"             close with a summary, after the last step

    implement.py answer <repo> '<json>'           record what the person said in the chat
    implement.py close <repo>                     stop the page

`next` exits with 3 if nothing came within --wait seconds; run it again to keep waiting.
The page is the one of guide.py: it listens on 127.0.0.1 only and never runs a command itself.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from cases import Bad
from guide import HERE, NO_ANSWER, Guide, next_job, open_site, run_command
from store import read, utf8


def begin(guide: Guide, browser: bool) -> int:
    """Open the site: on an audit that is finished and whose evidence holds, or ready for the whole run, which begins with one."""
    if (guide.audit / "ACTIVE").is_file():
        raise Bad("the read-only audit is still running here. Finish it first, or run audit_session.py finish if it was interrupted")
    if not open_site(guide, browser):
        with guide.locked():
            guide.update(full=True)
        print("There is no audit here yet. The first run begins with one: do it now, as the skill says. Its usual scope is then chosen for the plan.")
        return 0
    if (data := guide.plan.data)["plan"] and data["phase"] in ("approve", "work") and not data.get("diagram"):
        print("This plan has no diagrams yet. The person can ask for them on the page.")
    return 0


def take_found(guide: Guide, path: str) -> None:
    """Add what Claude saw on the way to the improvement report, once its evidence holds. It needs no plan."""
    if not guide.file("problems").is_file():
        raise Bad("the audit did not show its findings yet; put it in findings.json instead")
    source = guide.audit / "implement/found.json"
    if not source.is_file():
        raise Bad(".repo-audit/implement/found.json is missing")
    check = subprocess.run([sys.executable, HERE / "check_findings.py", source, "--repo", guide.repo], capture_output=True, text=True, encoding="utf-8")
    if check.returncode:
        raise Bad(f"what was found does not pass the evidence check yet:\n{check.stdout}{check.stderr}")
    data = read(source)
    step, part = guide.plan.find(guide.plan.need(), path) if path else (None, None)
    guide.add_found(data if isinstance(data, list) else data["findings"], f"while working on \"{part['title']}\"" if part else "while preparing the plan" if guide.plan.data else "while working on the evals")
    source.unlink()


def main() -> int:
    utf8()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["open", "questions", "next", "job", "plan", "diagram", "show", "say", "run", "built", "listed", "prepared", "stuck", "undone", "found", "done", "answer", "close"])
    parser.add_argument("repo", type=Path)
    parser.add_argument("text", nargs="?", default="")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--check", default="")
    parser.add_argument("--substep", default="")
    parser.add_argument("--step", default="")
    parser.add_argument("--summary", default="")
    parser.add_argument("--later", default="")
    parser.add_argument("--commit")
    parser.add_argument("--no-change", action="store_true")
    parser.add_argument("--should-fail", action="store_true")
    parser.add_argument("--wait", type=float, default=540)
    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else len(argv)
    args, command = parser.parse_args(argv[:cut]), argv[cut + 1:]
    guide = Guide(args.repo)
    plan = guide.plan
    try:
        if not guide.repo.is_dir():
            raise Bad(f"{guide.repo} is not a folder")
        if args.action == "open":
            return begin(guide, not args.no_browser)
        if args.action == "next":
            plan.need()
            return next_job(guide, args.wait, ahead=True)
        if args.action == "job":
            plan.need()
            if not (job := guide.job()):
                print("There is no work now: it is the person's turn.")
                return NO_ANSWER
            print(json.dumps(plan.take(job), indent=1, ensure_ascii=False))
            return 0
        if args.action == "show":
            data = plan.need()
            print(plan.index(data) if data["plan"] else f"No plan yet. The person is at: {data['phase']}.")
            return 0
        if args.action == "run":
            if not command or not args.check:
                raise Bad("run needs --check STEP/SUBSTEP/CHECK and a command after --")
            path, _, _ = args.check.rpartition("/")
            plan.building(path)  # before the command runs: is this step approved and under way?
            run = run_command(guide.repo, command, "", args.should_fail, args.wait)
            with guide.locked():
                colour = plan.ran(args.check, run)
            print(f"\nThe command gave {run['code']}. The check is now: {colour}.")
            return 0 if colour == "ok" or args.should_fail and run["code"] else 1
        if args.action == "answer":
            guide.record(json.loads(args.text), "chat")
            print("Recorded.")
            return 0
        if args.action == "close":
            guide.file("server").unlink(missing_ok=True)
            print("The site is closed. The plan and its answers are kept.")
            return 0
        if args.action in ("say", "stuck", "done") and not args.text:
            raise Bad(f"{args.action} needs a text")
        if args.action == "built" and bool(args.commit) == args.no_change:
            raise Bad("built needs either --commit or --no-change")
        change = guide.change(args.commit, args.summary, 40_000) if args.commit else None
        with guide.locked():
            if args.action == "questions":
                plan.show_questions()
            elif args.action == "plan":
                plan.show()
            elif args.action == "diagram":
                plan.show_diagram()
            elif args.action == "built":
                plan.built(args.substep, args.summary, change, args.later)
            elif args.action == "listed":
                plan.listed(args.substep, read(guide.audit / "implement/list.json") or {})
                (guide.audit / "implement/list.json").unlink(missing_ok=True)
            elif args.action == "prepared":
                plan.prepared(args.substep, read(guide.audit / "implement/prepared.json") or {}, change)
                (guide.audit / "implement/prepared.json").unlink(missing_ok=True)
            elif args.action == "stuck":
                plan.stuck(args.substep or args.step, args.text)
            elif args.action == "found":
                take_found(guide, args.substep)
            elif args.action == "undone":
                plan.undone(args.step)
            elif args.action == "done":
                plan.close(args.text)
            if args.action != "found":
                guide.update(message=args.text if args.action == "say" else "")
            if args.action != "say":
                guide.report()
                plan.refresh()
        if args.action in ("built", "prepared"):
            left = subprocess.run(["git", "-C", guide.repo, "status", "--porcelain"], capture_output=True, text=True).stdout
            print("Recorded." + (f" These files are changed but not committed:\n{left}" if left.strip() else ""))
            print(f"Go on with {after}, which is small too: run 'job' again." if args.action == "built" and (after := plan.goes_on(args.substep)) else
                  "A helper stops here and reports. The next work gets a new helper with a clean context.")
        elif args.action != "say":
            print("Shown to the person.")
        return 0
    except (Bad, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
