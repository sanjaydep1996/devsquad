# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Whether a test command's output says that not a single test passed or failed, in every language: there was none, or every one was skipped.

Test tools say so in a line of their own, some with exit code 0 and some with 1. The same lines also stand beside tests that did run: one
package of many has none, or some were skipped. So one sign of a test that passed or failed counts more than all of them. A tool that nobody
here knows says neither, and then its exit code counts, as always.
"""

import re

# Not "collected 0 items": pytest prints that before a collection error, which is a real red
# (the new test imports code that doesn't exist yet).
PYTHON = re.compile(r"NO TESTS RAN|no tests ran|^Ran 0 tests\b", re.MULTILINE)
NONE = re.compile(r"""^[^\S\n]* (?:
      (?:\#|ℹ)\ (?:tests\ 0\b | (?:skipped|todo)\ [1-9]) | Could\ not\ find\ '[^'\n]*'\s*$        # node
    | No\ tests?(?:\ files?)?\ found(?:,\ exiting\ with|$) | Tests:?\s.*\b[1-9]\d*\ (?:skipped|todo)\b   # jest, vitest, tap
    | \#\ \{\ total:.*\b(?:skip|todo):\ [1-9]                                                 # tap
    | Error:\ No\ test\ files\ found | 0\ passing\b                                            # mocha
    | [×✘✖]\ (?:No\ tests\ found\ in|Couldn.t\ find\ any\ files\ to\ test) | [1-9]\d*\ tests?\ (?:skipped|todo)\b   # ava, whose sign depends on the terminal
    | (?:Incomplete:\ )?No\ specs\ found | .*:\ Executed\ 0\ of\ \d+\b.*\ SUCCESS\b                # jasmine, karma
    | \?\s+\S+\s+\[no\ test\ files\] | ok\s+\S+\s.*\[no\ tests\ to\ run\] | ---\ SKIP:             # go, the last one only with -v
    | running\ 0\ tests\b | test\ result:\ ok\..*\b[1-9]\d*\ ignored\b                          # cargo
    | (?:=+\ )?(?:\d+\ [a-z]+,\ )*[1-9]\d*\ skipped\b.*\ in\ [\d.]+s\b                          # pytest
    | (?:npm\ (?:ERR!|error)|×)\ missing\ script:\ "?test\b | error\ Command\ "test"\ not\ found   # npm and pnpm, yarn
    | "?Error:\ no\ test\ specified                                                           # what npm writes into a new project
    | every\ test\ skipped                                                                    # see COUNTED
    )""", re.MULTILINE | re.VERBOSE | re.IGNORECASE)
# A test that fails as it was expected to is one that ran
SOME = re.compile(r"""^[^\S\n]* (?:
      (?:\#|ℹ)\ (?:pass|fail|cancelled)\s+[1-9] | \#\ \{\ total:.*\b(?:pass|fail):\ [1-9]         # node, tap
    | Tests:?\s.*\b[1-9]\d*\ (?:passed|failed)\b                                               # jest, vitest
    | [1-9]\d*\ (?:passing|failing)\b                                                         # mocha
    | [1-9]\d*\ (?:tests?\ (?:passed|failed)|known\ failures?|uncaught\ exceptions?|unhandled\ rejections?)\b   # ava
    | .*:\ Executed\ (?:[1-9]\d*\ of\ |0\ of\ \d+\b.*\ ERROR\b) | Suite\ error:                   # karma, jasmine
    | (?:=+\ )?(?:\d+\ [a-z]+,\ )*[1-9]\d*\ (?:(?:subtests\ )?(?:passed|failed)|xfailed|xpassed|errors?)\b      # pytest
    | ok\s+\S+\s+(?:[\d.]+s|\(cached\))(?!.*\[no\ tests\ to\ run\]) | (?:---\ )?FAIL\b(?!\ Required\ test\ coverage) | ---\ PASS:    # go, jest, vitest. Not pytest's coverage limit
    | test\ result:.*\b[1-9]\d*\ (?:passed|failed)\b | error:\ test\ failed\b                    # cargo, the last one also when a test took the program down
    | Ran\ [1-9]\d*\ tests?\b | one\ test\ ran                                                  # unittest, see COUNTED
    )""", re.MULTILINE | re.VERBOSE)
CODES = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

# Two tools count a skipped test as one that ran. unittest doesn't count the tests of a class that was skipped as a whole, though, so the numbers alone don't
# say whether one passed: the row of dots above them does, or the word ok
COUNTED = (re.compile(r"^Ran (?P<all>\d+) tests? in .*\n\s*^OK \(skipped=(?P<skipped>\d+)\)", re.MULTILINE),
           re.compile(r"^(?P<all>\d+) specs?, 0 failures(?:, (?P<skipped>\d+) pending specs?)?", re.MULTILINE))
DOTS = re.compile(r"^(?=[.s]*\.)[.s]+$|\.\.\. ok$", re.MULTILINE)
SPECS_FAILED = re.compile(r"^\d+ specs?, [1-9]\d* failures?", re.MULTILINE)
# npm prints a script's name, and in the next line its command. What isn't a test may talk about anything: a build, or a check of the types or the look of the code
SCRIPT = re.compile(r"^> (?:\S+@\S* )?([\w:.-]+)(?=\n> )", re.MULTILINE)
FOR_TESTS = re.compile(r"(?!pre|post)(?!.*(?:lint|format|fmt|type)).*test")
# cargo names each program of tests before it starts it. One without its own "running N tests" brings a harness of its own, as cucumber does.
# With -v the compiler is named like that too, in backticks
PROGRAM = re.compile(r"^ +(?=(?:Running (?!`)|Doc-tests ))", re.MULTILINE)


def _some(out: str) -> bool:
    if re.search(r"^=== RUN ", out, re.MULTILINE):      # go says "ok" also when every test was skipped, but with -v it names each one
        out = re.sub(r"^ok\s.*", "", out, flags=re.MULTILINE)
    return SOME.search(out) is not None or any(p.startswith("Running ") and not re.search(r"^running \d+ tests?\b", p, re.MULTILINE) for p in PROGRAM.split(out)[1:])


def _says_nothing(out: str) -> bool:
    return PYTHON.search(out) is not None or (NONE.search(out) is not None and not _some(out))


def nothing(output: str) -> bool:
    """True when the output says that no test passed or failed."""
    out = CODES.sub("", output)
    unittest, jasmine = COUNTED
    if not DOTS.search(out):
        out = unittest.sub(lambda m: "every test skipped" if int(m["skipped"]) >= int(m["all"]) else m[0], out)
    out = SPECS_FAILED.sub("one test ran", jasmine.sub(lambda m: "one test ran" if int(m["all"]) > int(m["skipped"] or 0) else "every test skipped", out))
    before, *found = SCRIPT.split(out)
    # A script that only calls others says nothing itself. After one that isn't for tests, the tests of the script that called it may follow
    scripts = [text for name, text in zip(found[::2], found[1::2]) if _says_nothing(text) or _some(text)
               or (FOR_TESTS.match(name) and any(line.strip() and not line.startswith("> ") for line in text.splitlines()))]
    if len(scripts) < 2:
        return _says_nothing(out)
    return not _some(before) and all(_says_nothing(text) for text in scripts)      # each of them has to say so
