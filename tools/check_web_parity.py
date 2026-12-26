"""Compare the browser engine with Python over seeded and boundary scenarios."""
import json
from dataclasses import asdict, replace
from pathlib import Path
import random
import subprocess
import sys
import shutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from renewmargin.model import Scenario, attempts, plan, simulate  # noqa: E402
from renewmargin.portfolio import assess  # noqa: E402


def main():
    if not shutil.which("node"):
        raise SystemExit("Node.js is required for the browser parity check")
    rng = random.Random(20261226)
    cases = [Scenario(64, 60, 5, 24, 0, 48), Scenario(64, "two_thirds", 5, 24, 0, 48),
             Scenario(64, 64, 0, 24, 0, 0), Scenario(64, 60, 0, 24, 48, 48),
             Scenario(64, 60, 0, 24, 49, 48), Scenario(1, "two_thirds", 0, 1, 0, 0)]
    for _ in range(500):
        cases.append(Scenario(rng.randint(1, 398), rng.choice([rng.randint(0, 398), "two_thirds"]),
                              rng.randint(0, 30), rng.randint(1, 168), rng.randint(0, 168),
                              rng.randint(0, 720)))
    program = """
const fs=require('node:fs'),e=require('./docs/assets/engine.js');
const cases=JSON.parse(fs.readFileSync(0,'utf-8'));
const items=cases.map(s=>({result:e.calculate(s),alt:e.calculate(s,{first_attempt:'two_thirds'}),plan:e.plan(s),attempts:e.attempts(s),stress:e.calculate(s,{failures:100})}));
const services=cases.slice(0,8).map((scenario,i)=>({name:'Service '+i,scenario}));
const portfolio=e.portfolio({services},8).map(({index,...row})=>row);
process.stdout.write(JSON.stringify({items,portfolio}));
"""
    completed = subprocess.run(["node", "-e", program], cwd=ROOT,
                               input=json.dumps([asdict(s) for s in cases]), capture_output=True, text=True, check=True)
    actual = json.loads(completed.stdout)
    expected = [{"result": asdict(simulate(s)), "alt": asdict(simulate(replace(s, first_attempt="two_thirds"))),
                 "plan": asdict(plan(s)), "attempts": [asdict(x) for x in attempts(s)],
                 "stress": asdict(simulate(replace(s, failures=100)))} for s in cases]
    assert actual["items"] == expected, "Browser/Python single scenario mismatch"
    expected_portfolio = assess([(f"Service {i}", s) for i, s in enumerate(cases[:8])], 8)["services"]
    assert actual["portfolio"] == expected_portfolio, "Browser/Python portfolio mismatch"
    print(f"OK: {len(cases)} scenarios + portfolio parity")


if __name__ == "__main__":
    main()
