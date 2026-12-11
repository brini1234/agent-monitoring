#!/usr/bin/env python3
"""Agent de code avec definition d'objectifs et suivi (Goal setting and monitoring).

Boucle : Define -> Plan -> Act -> Monitor -> Adapt, jusqu'a ce que les objectifs
soient atteints ou que la limite d'iterations soit atteinte.

Differences avec l'exemple de base du cours :
  * le relecteur (reviewer) et le juge sont separes de l'auteur du code ;
  * de vrais tests sont executes (sous-processus, avec timeout) : c'est le signal objectif ;
  * chaque iteration est journalisee dans kpi_runs.json, puis dashboard.html est genere.

Utilisation :
    python goal_agent.py --simulate            # hors ligne, sans cle API
    python goal_agent.py --runs 5              # vrais appels (OPENAI_API_KEY requise)
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent

# --------------------------------------------------------------------------- #
# 1. DEFINE : cas d'usage, objectifs et criteres de succes
# --------------------------------------------------------------------------- #
USE_CASE = "Find the BinaryGap of a given positive integer."
GOALS = [
    "Simple to understand",
    "Functionally correct",
    "Handles comprehensive edge cases",
    "Positive integer input only",
    "Prints results with a few examples",
]
MAX_ITERATIONS = 5  # limite (time-bound du SMART)

TEST_CASES = {
    "basic": [(9, 2), (529, 4), (20, 1), (15, 0), (1041, 5)],
    "edge": [(1, 0), (2, 0), (32, 0), (2**31 - 1, 0), (66561, 9), (2**20 + 1, 19), (328, 2)],
}
INVALID_INPUTS = [0, -5, 3.5, "9", None, True]  # doivent lever ValueError ou TypeError

HARNESS = '''
import json, sys, importlib.util
CASES = __CASES__
BAD = [0, -5, 3.5, "9", None, True]
res = {"basic": [0, 0], "edge": [0, 0], "invalid": [0, 0], "error": None}
try:
    spec = importlib.util.spec_from_file_location("candidate", sys.argv[1])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    f = mod.binary_gap
except BaseException as e:
    res["error"] = repr(e)
    print(json.dumps(res)); sys.exit(0)
for group in ("basic", "edge"):
    for n, expected in CASES[group]:
        res[group][1] += 1
        try:
            if f(n) == expected:
                res[group][0] += 1
        except BaseException:
            pass
for bad in BAD:
    res["invalid"][1] += 1
    try:
        f(bad)
    except (ValueError, TypeError):
        res["invalid"][0] += 1
    except BaseException:
        pass
print(json.dumps(res))
'''


# --------------------------------------------------------------------------- #
# 4. MONITOR : evaluation objective du code (tests executables)
# --------------------------------------------------------------------------- #
def evaluate(code: str) -> dict:
    """Execute le code candidat et retourne un rapport objectif."""
    with tempfile.TemporaryDirectory() as tmp:
        cand = Path(tmp) / "candidate.py"
        harness = Path(tmp) / "harness.py"
        cand.write_text(code, encoding="utf-8")
        harness.write_text(HARNESS.replace("__CASES__", repr(TEST_CASES)), encoding="utf-8")
        res = {"basic": [0, len(TEST_CASES["basic"])], "edge": [0, len(TEST_CASES["edge"])],
               "invalid": [0, len(INVALID_INPUTS)], "error": None}
        try:
            out = subprocess.run([sys.executable, str(harness), str(cand)],
                                 capture_output=True, text=True, timeout=10)
            res = json.loads(out.stdout.strip().splitlines()[-1])
        except subprocess.TimeoutExpired:
            res["error"] = "timeout (boucle infinie ?)"
        except Exception as e:  # sortie illisible, etc.
            res["error"] = f"harness: {e!r}"
        printed = 0
        try:
            run = subprocess.run([sys.executable, str(cand)], capture_output=True, text=True, timeout=10)
            if run.returncode == 0:
                printed = len([l for l in run.stdout.splitlines() if l.strip()])
        except subprocess.TimeoutExpired:
            pass

    non_empty = [l for l in code.splitlines() if l.strip()]
    goals = {
        GOALS[0]: len(non_empty) <= 40 and ('"""' in code or "#" in code),
        GOALS[1]: res["basic"][0] == res["basic"][1] and res["error"] is None,
        GOALS[2]: res["edge"][0] == res["edge"][1] and res["error"] is None,
        GOALS[3]: res["invalid"][0] == res["invalid"][1] and res["error"] is None,
        GOALS[4]: printed >= 3,
    }
    passed = res["basic"][0] + res["edge"][0] + res["invalid"][0]
    total = res["basic"][1] + res["edge"][1] + res["invalid"][1]
    return {"tests": res, "printed_lines": printed, "goals": goals,
            "tests_passed": passed, "tests_total": total, "all_met": all(goals.values())}


def report_text(r: dict) -> str:
    t = r["tests"]
    lines = [f"Tests basiques : {t['basic'][0]}/{t['basic'][1]}",
             f"Tests cas limites : {t['edge'][0]}/{t['edge'][1]}",
             f"Entrees invalides rejetees : {t['invalid'][0]}/{t['invalid'][1]}",
             f"Lignes affichees a l'execution : {r['printed_lines']}"]
    if t["error"]:
        lines.append(f"Erreur : {t['error']}")
    lines += [f"- {g} : {'OK' if ok else 'NON ATTEINT'}" for g, ok in r["goals"].items()]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 2/3. PLAN + ACT : backends (simule ou LLM reel)
# --------------------------------------------------------------------------- #
DRAFTS = [
    # Brouillon 1 : algorithme faux (compte tous les zeros), pas de validation, pas d'exemples
    'def binary_gap(n):\n    return bin(n)[2:].count("0")\n',
    # Brouillon 2 : algorithme correct, mais sans validation ni exemples
    'def binary_gap(n):\n    """Longest run of zeros between two ones in the binary form of n."""\n'
    '    parts = bin(n)[2:].strip("0").split("1")\n    return max(len(p) for p in parts)\n',
    # Brouillon 3 : correct, valide l'entree, affiche des exemples
    'def binary_gap(n):\n    """Return the longest run of zeros enclosed by ones in the binary form of n."""\n'
    '    if isinstance(n, bool) or not isinstance(n, int) or n <= 0:\n'
    '        raise ValueError("n must be a positive integer")\n'
    '    parts = bin(n)[2:].strip("0").split("1")\n    return max(len(p) for p in parts)\n\n\n'
    'if __name__ == "__main__":\n    for value in (9, 529, 20, 15, 1041):\n'
    '        print(f"binary_gap({value}) = {binary_gap(value)}")\n',
]


class SimBackend:
    """Backend hors ligne : brouillons predefinis, tests reellement executes."""
    simulated = True

    def __init__(self, rng: random.Random):
        self.rng, self.level = rng, 0

    def propose(self, code, feedback):
        if code:  # apres un retour, le niveau progresse avec une probabilite < 1
            if self.rng.random() < 0.6:
                self.level = min(self.level + 1, len(DRAFTS) - 1)
        return DRAFTS[self.level], self.rng.randint(300, 700)

    def review(self, code, report):
        return report_text(report), self.rng.randint(200, 500)

    def judge(self, report, feedback):
        # Un juge LLM est parfois trop optimiste : on le simule pour mesurer l'accord juge/tests.
        p_true = 0.9 if report["all_met"] else 0.3
        return self.rng.random() < p_true, self.rng.randint(60, 150)

    def latency(self):
        return round(self.rng.uniform(1.5, 4.5), 2)


class LlmBackend:
    """Backend reel (OpenAI via le SDK officiel). Trois roles distincts."""
    simulated = False

    def __init__(self, model: str):
        from openai import OpenAI  # import tardif : inutile en mode --simulate
        self.client, self.model = OpenAI(), model

    def _call(self, system, prompt):
        r = self.client.chat.completions.create(
            model=self.model, temperature=0.2,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}])
        return r.choices[0].message.content or "", (r.usage.total_tokens if r.usage else 0)

    def propose(self, code, feedback):
        prompt = (f"Use case: {USE_CASE}\nGoals:\n- " + "\n- ".join(GOALS) + "\n\n"
                  "Write Python code. Define a function named binary_gap(n). Put the example "
                  "prints under `if __name__ == \"__main__\":`. Reply with ONE ```python block only.\n")
        if code:
            prompt += f"\nPrevious code:\n```python\n{code}\n```\nFeedback to address:\n{feedback}\n"
        text, tok = self._call("You are a Peer Programmer who writes clean, simple Python.", prompt)
        m = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
        return (m.group(1) if m else text).strip() + "\n", tok

    def review(self, code, report):
        prompt = (f"Goals:\n- " + "\n- ".join(GOALS) + f"\n\nCode:\n```python\n{code}\n```\n\n"
                  f"Objective test report:\n{report_text(report)}\n\n"
                  "Give short, concrete feedback: for each goal, say if it is met and how to fix it.")
        return self._call("You are an independent Code Reviewer. Be strict and specific.", prompt)

    def judge(self, report, feedback):
        prompt = (f"You are an AI reviewer.\nHere are the goals: {GOALS}\nHere is the feedback: {feedback}\n"
                  "Have the goals been met?\nRespond with only one word: True or False.")
        text, tok = self._call("You are a judge. Answer with one word.", prompt)
        return text.strip().lower().startswith("true"), tok

    def latency(self):
        return 0.0


# --------------------------------------------------------------------------- #
# La boucle : Act -> Monitor -> Adapt
# --------------------------------------------------------------------------- #
def run_agent(run_id, backend, max_iters, gen_dir=None):
    records, code, feedback = [], "", ""
    for it in range(1, max_iters + 1):
        t0 = time.time()
        code, t1 = backend.propose(code, feedback)           # Act
        report = evaluate(code)                              # Monitor (signal objectif)
        feedback, t2 = backend.review(code, report)          # Monitor (relecteur)
        verdict, t3 = backend.judge(report, feedback)        # Monitor (juge True/False)
        records.append({
            "run_id": run_id, "iteration": it,
            "goals": report["goals"], "goals_met_count": sum(report["goals"].values()),
            "all_goals_met": report["all_met"],
            "tests_passed": report["tests_passed"], "tests_total": report["tests_total"],
            "judge_verdict": verdict, "judge_agrees": verdict == report["all_met"],
            "tokens": t1 + t2 + t3,
            "seconds": round(time.time() - t0 + backend.latency(), 2),
            "simulated": backend.simulated,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })
        if report["all_met"]:                                # les tests font foi, pas le juge
            break
        # Adapt : le feedback est reinjecte a l'iteration suivante
    if gen_dir:
        gen_dir.mkdir(exist_ok=True)
        (gen_dir / f"run_{run_id:02d}.py").write_text(code, encoding="utf-8")
    return records


def summarize(records):
    runs = {}
    for r in records:
        runs.setdefault(r["run_id"], []).append(r)
    finals = [v[-1] for v in runs.values()]
    ok = [f for f in finals if f["all_goals_met"]]
    return {
        "runs": len(runs),
        "goal_attainment": len(ok) / len(runs) if runs else 0,
        "iterations_to_success": sum(f["iteration"] for f in ok) / len(ok) if ok else None,
        "test_pass_rate": sum(r["tests_passed"] for r in records) / max(1, sum(r["tests_total"] for r in records)),
        "judge_test_agreement": sum(r["judge_agrees"] for r in records) / max(1, len(records)),
    }


def build_dashboard(records, out_path):
    template = (HERE / "dashboard_template.html").read_text(encoding="utf-8")
    payload = json.dumps({"goals": GOALS, "max_iterations": MAX_ITERATIONS, "records": records})
    out_path.write_text(template.replace("/*__DATA__*/null", payload.replace("</", "<\\/")), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--simulate", action="store_true", help="mode hors ligne, sans cle API")
    ap.add_argument("--runs", type=int, default=10, help="nombre d'executions de l'agent")
    ap.add_argument("--max-iterations", type=int, default=MAX_ITERATIONS)
    ap.add_argument("--model", default="gpt-4o-mini")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out-dir", default=str(HERE))
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not args.simulate and not os.environ.get("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY est absente. Definissez-la ou utilisez --simulate.")

    rng = random.Random(args.seed)
    records = []
    for run_id in range(1, args.runs + 1):
        backend = SimBackend(rng) if args.simulate else LlmBackend(args.model)
        recs = run_agent(run_id, backend, args.max_iterations,
                         None if args.simulate else out_dir / "generated")
        records += recs
        last = recs[-1]
        print(f"run {run_id:02d} : {'OK ' if last['all_goals_met'] else 'ECHEC'} "
              f"en {last['iteration']} iteration(s), tests {last['tests_passed']}/{last['tests_total']}")

    (out_dir / "kpi_runs.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    build_dashboard(records, out_dir / "dashboard.html")

    s = summarize(records)
    print("\n=== KPI ===")
    print(f"Goal attainment       : {s['goal_attainment']:.0%}")
    its = s["iterations_to_success"]
    print(f"Iterations to success : {its:.2f}" if its is not None else "Iterations to success : n/a")
    print(f"Test pass rate        : {s['test_pass_rate']:.0%}")
    print(f"Judge-test agreement  : {s['judge_test_agreement']:.0%}")
    print(f"\nFichiers ecrits dans {out_dir} : kpi_runs.json, dashboard.html")


if __name__ == "__main__":
    main()
