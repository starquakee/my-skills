#!/usr/bin/env python3
"""Stateless dual-role orchestrator for Ralph (Python 3.8+ stdlib only).

The orchestration state machine lives in code, not in an LLM context:
  select story -> record BASE_SHA -> coder turn -> deterministic validation
  -> independent reviewer turn -> bounded fixer rounds (R1..Rn)
  -> squash to one clean commit + flip prd.json + append progress.txt
  -> quarantine blocked stories without polluting the integration branch
  -> final-validation.sh aggregate gate (with bounded repair turns)

Harness-agnostic: all LLM calls go through one executable contract:
  scripts/ralph/llm.sh <role> <prompt-file>
"""

import argparse
import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

STATE_FILES = {"prd.json", "progress.txt"}
PROTECTED_GATES = [
    "scripts/ralph/validate.sh",
    "scripts/ralph/final-validation.sh",
    "prd.json",
]

def log(msg=""):
    print(msg, flush=True)


def now_str():
    return datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")


def tail(text, lines=80):
    rows = (text or "").splitlines()
    return "\n".join(rows[-lines:])


class TurnError(Exception):
    pass


class Orchestrator:
    def __init__(self, args):
        self.script_dir = Path(__file__).resolve().parent
        self.repo = Path(args.repo_root).resolve() if args.repo_root else self.script_dir.parent.parent
        self.prd_path = self.repo / "prd.json"
        self.progress_path = self.repo / "progress.txt"
        self.validate_sh = self.repo / "scripts/ralph/validate.sh"
        self.final_validation_sh = self.repo / "scripts/ralph/final-validation.sh"
        self.prompts_dir = self.repo / "scripts/ralph/prompts"
        self.lock_path = self.repo / "scripts/ralph/.runner.lock"
        self.llm_command = (
            Path(args.llm_command).resolve()
            if args.llm_command
            else self.repo / "scripts/ralph/llm.sh"
        )
        self.max_stories = args.stories
        self.max_review_rounds = args.max_review_rounds
        self.max_consecutive_blocks = args.max_consecutive_blocks
        self.turn_timeout = args.turn_timeout
        self.validation_timeout = args.validation_timeout
        self.allow_dirty = args.allow_dirty
        self.on_block = args.on_block
        self.prd = None

    # ---------- process & git helpers ----------

    def run(self, cmd, timeout=None):
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(self.repo),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout,
            )
            return proc.returncode, proc.stdout or ""
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout or ""
            if isinstance(out, bytes):
                out = out.decode("utf-8", errors="replace")
            return 124, "Command timed out after {}s: {}\n{}".format(timeout, cmd, tail(out, 40))

    def git(self, *args, check=True):
        code, out = self.run(["git", *args])
        if check and code != 0:
            raise RuntimeError("git {} failed ({}):\n{}".format(" ".join(args), code, tail(out, 30)))
        return out.strip()

    def git_commit(self, message):
        name = self.git("config", "user.name", check=False) or "ralph"
        email = self.git("config", "user.email", check=False) or "ralph@localhost"
        self.git("-c", "user.name=" + name, "-c", "user.email=" + email, "commit", "-m", message)

    def ensure_exclude(self, entry):
        common_dir = Path(self.git("rev-parse", "--git-common-dir"))
        if not common_dir.is_absolute():
            common_dir = (self.repo / common_dir).resolve()
        exclude = common_dir / "info/exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        if entry not in existing.splitlines():
            with exclude.open("a", encoding="utf-8") as fh:
                if existing and not existing.endswith("\n"):
                    fh.write("\n")
                fh.write(entry + "\n")

    def acquire_lock(self):
        self.ensure_exclude("scripts/ralph/.runner.lock")
        self.ensure_exclude("scripts/ralph/.last-*-prompt.md")
        self.ensure_exclude("scripts/ralph/.last-branch")
        self.ensure_exclude(".ralph-worktrees/")
        if self.lock_path.exists():
            try:
                info = json.loads(self.lock_path.read_text(encoding="utf-8"))
                pid = int(info.get("pid", 0))
                if pid > 0:
                    os.kill(pid, 0)
                    raise SystemExit(
                        "Error: another Ralph orchestrator is already running (pid {}). "
                        "Lock: {}".format(pid, self.lock_path)
                    )
            except ProcessLookupError:
                log("Removing stale lock from dead process.")
                self.lock_path.unlink(missing_ok=True)
            except PermissionError:
                raise SystemExit("Error: lock held by a process owned by another user: {}".format(self.lock_path))
            except (ValueError, json.JSONDecodeError):
                pass
        try:
            fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            raise SystemExit("Error: lock file appeared concurrently: {}".format(self.lock_path))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"pid": os.getpid(), "started": now_str()}, fh)

    def release_lock(self):
        try:
            if self.lock_path.exists():
                info = json.loads(self.lock_path.read_text(encoding="utf-8"))
                if int(info.get("pid", 0)) == os.getpid():
                    self.lock_path.unlink()
        except Exception:
            pass

    def call_llm(self, role, prompt_text, story_id, round_no, base_sha):
        self.prompts_dir.mkdir(parents=True, exist_ok=True)
        prompt_file = self.script_dir / ".last-{}-prompt.md".format(role)
        prompt_file.write_text(prompt_text, encoding="utf-8")

        env = os.environ.copy()
        env.update(
            {
                "RALPH_ROLE": role,
                "RALPH_STORY_ID": story_id,
                "RALPH_ROUND": str(round_no),
                "RALPH_WORKDIR": str(self.repo),
                "RALPH_BASE_SHA": base_sha,
                "RALPH_REPO_ROOT": str(self.repo),
            }
        )
        log("\n--- LLM turn: role={} story={} round={} ---".format(role, story_id, round_no))
        proc = subprocess.Popen(
            [str(self.llm_command), role, str(prompt_file)],
            cwd=str(self.repo),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        lines = []

        def reader():
            for line in proc.stdout:
                lines.append(line)
                sys.stdout.write(line)
                sys.stdout.flush()

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        try:
            code = proc.wait(timeout=self.turn_timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            t.join(timeout=5)
            raise TurnError("{} turn timed out after {}s".format(role, self.turn_timeout))
        t.join(timeout=10)
        if code != 0:
            raise TurnError("{} adapter exited with status {}".format(role, code))
        return "".join(lines)

    # ---------- state & validation ----------

    def load_prd(self):
        self.prd = json.loads(self.prd_path.read_text(encoding="utf-8"))
        stories = self.prd.get("userStories")
        if not isinstance(stories, list) or not stories:
            raise SystemExit("Error: prd.json has no userStories.")
        ids = [s.get("id") for s in stories]
        if len(set(ids)) != len(ids):
            raise SystemExit("Error: duplicate story IDs in prd.json.")
        return self.prd

    def save_prd(self):
        tmp = self.prd_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.prd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(str(tmp), str(self.prd_path))

    def append_progress(self, entry):
        with self.progress_path.open("a", encoding="utf-8") as fh:
            fh.write("\n" + entry.rstrip() + "\n---\n")

    def is_tracked(self, rel_path):
        code, _ = self.run(["git", "ls-files", "--error-unmatch", rel_path])
        return code == 0

    def worktree_dirty(self):
        _, out = self.run(["git", "status", "--porcelain", "-uall"])
        for line in out.splitlines():
            rel = line[3:]
            if " -> " in rel:
                rel = rel.split(" -> ", 1)[1]
            rel = rel.strip('"')
            if rel in STATE_FILES:
                continue
            if rel.startswith(("archive/", ".ralph-worktrees/", "scripts/ralph/.runner.lock")):
                continue
            if rel.startswith("scripts/ralph/.last-"):
                continue
            return True
        return False

    def commit_state_files(self, message):
        tracked = [p for p in STATE_FILES if self.is_tracked(p)]
        if not tracked:
            return None
        self.git("add", "--", *tracked)
        code, _ = self.run(["git", "diff", "--cached", "--quiet"])
        if code == 0:
            return None
        self.git_commit(message)
        return self.git("rev-parse", "--short", "HEAD")

    def ready_story(self, exclude_ids=None):
        exclude_ids = exclude_ids or set()
        stories = self.prd["userStories"]
        passing_ids = {s["id"] for s in stories if s.get("passes") is True}
        candidates = []
        for idx, s in enumerate(stories):
            if s.get("passes") is True or s.get("id") in exclude_ids:
                continue
            prio = s.get("priority", idx + 1)
            if "dependsOn" in s and s["dependsOn"] is not None:
                deps_ok = all(d in passing_ids for d in s["dependsOn"])
            else:
                deps_ok = all(
                    other.get("passes") is True
                    for other in stories
                    if other.get("priority", 0) < prio
                )
            if deps_ok:
                candidates.append((prio, idx, s))
        candidates.sort(key=lambda x: (x[0], x[1]))
        return candidates[0][2] if candidates else None

    def find_prd_markdown(self):
        if self.progress_path.exists():
            for line in self.progress_path.read_text(encoding="utf-8", errors="replace").splitlines()[:20]:
                if line.startswith("Source PRD:"):
                    rel = line.split(":", 1)[1].strip().strip("`")
                    if rel and (self.repo / rel).exists():
                        return rel
        tasks = sorted((self.repo / "tasks").glob("prd-*.md")) if (self.repo / "tasks").is_dir() else []
        return str(tasks[-1].relative_to(self.repo)) if tasks else "tasks/prd-feature.md"

    def render_prompt(self, name, mapping):
        path = self.prompts_dir / (name + ".md")
        if not path.exists():
            raise SystemExit("Error: missing prompt template {}".format(path))
        text = path.read_text(encoding="utf-8")
        for key, value in mapping.items():
            text = text.replace("{{" + key + "}}", str(value))
        text = re.sub(r"\{\{[A-Z_]+\}\}", "(not specified)", text)
        return text

    def restore_protected_gates(self, base_sha):
        tampered = []
        for rel in PROTECTED_GATES:
            code, _ = self.run(["git", "diff", "--quiet", base_sha, "--", rel])
            wt_code, _ = self.run(["git", "diff", "--quiet", "--", rel])
            if code != 0 or wt_code != 0:
                tampered.append(rel)
                self.git("checkout", base_sha, "--", rel)
        if tampered:
            log("WARNING: worker modified protected gate files {}; restored from baseline.".format(tampered))
        return tampered

    def run_validation(self, story):
        cmds = story.get("validationCommands") or []
        outputs = []
        if self.validate_sh.exists() and os.access(str(self.validate_sh), os.X_OK):
            cmd_label = "scripts/ralph/validate.sh " + story.get("id", "")
            code, out = self.run([str(self.validate_sh), story.get("id", "story")], timeout=self.validation_timeout)
            outputs.append((cmd_label.strip(), code, out))
            if code != 0:
                return False, outputs
        for cmd in cmds:
            code, out = self.run(["bash", "-c", cmd], timeout=self.validation_timeout)
            outputs.append((cmd, code, out))
            if code != 0:
                return False, outputs
        ok = bool(outputs) and all(c == 0 for _, c, _ in outputs)
        return ok, outputs

    # ---------- reviewer read-only snapshot ----------

    def _untracked_files(self):
        _, out = self.run(["git", "ls-files", "--others", "--exclude-standard", "-z"])
        return [p for p in out.split("\0") if p]

    def _fingerprint(self, base_sha):
        _, patch = self.run(["git", "diff", "--binary", base_sha])
        untracked = []
        for rel in sorted(self._untracked_files()):
            p = self.repo / rel
            if p.is_symlink():
                untracked.append((rel, "symlink", os.readlink(str(p))))
            elif p.is_file():
                untracked.append((rel, "file", p.read_bytes()))
        return patch, untracked

    def enforce_reviewer_readonly(self, base_sha, before):
        after = self._fingerprint(base_sha)
        if after == before:
            return False
        log("WARNING: reviewer mutated the working tree despite read-only contract; restoring pre-review snapshot.")
        _, before_untracked = before
        _, after_untracked = after
        before_names = {rel for rel, _, _ in before_untracked}
        for rel, _, _ in after_untracked:
            if rel not in before_names:
                target = self.repo / rel
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(str(target))
                else:
                    target.unlink(missing_ok=True)
        self.git("reset", "--hard", base_sha)
        for rel, kind, payload in before_untracked:
            target = self.repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if kind == "symlink":
                if target.exists() or target.is_symlink():
                    target.unlink()
                os.symlink(payload, str(target))
            else:
                target.write_bytes(payload)
        if before[0]:
            with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False, encoding="utf-8") as fh:
                fh.write(before[0])
                patch_path = fh.name
            try:
                self.git("apply", "--whitespace=nowarn", patch_path)
            finally:
                os.unlink(patch_path)
        return True

    @staticmethod
    def format_validation(outputs):
        if not outputs:
            return "No validation commands executed."
        blocks = []
        for cmd, code, out in outputs:
            status = "PASS" if code == 0 else "FAIL (exit {})".format(code)
            blocks.append("`{}` -> {}\n{}".format(cmd, status, tail(out, 60) if code != 0 else ""))
        return "\n\n".join(blocks).strip()

    @staticmethod
    def parse_verdict(output):
        last = None
        for m in re.finditer(
            r"^\s*(?:[-*]\s*)?(?:\*\*)?Verdict(?:\s*\*\*)?\s*:\s*(.*?)\s*$",
            output or "",
            flags=re.IGNORECASE | re.MULTILINE,
        ):
            token = re.sub(r"^[\s*`]+|[\s*`]+$", "", m.group(1))
            verdict = token.upper() if token.upper() in ("APPROVED", "CHANGES_REQUESTED") else None
            last = (verdict, m.end(), token)
        if last is None or last[0] is None:
            return None, "Reviewer did not emit an unambiguous `Verdict: APPROVED` or `Verdict: CHANGES_REQUESTED` line (failing closed)."
        verdict, end_pos, _ = last
        if verdict == "APPROVED":
            return "APPROVED", ""
        findings = (output[end_pos:].strip() or "Reviewer requested changes without details; inspect the diff against acceptance criteria.")
        return "CHANGES_REQUESTED", tail(findings, 80)

    @staticmethod
    def extract_learnings(output):
        m = re.search(
            r"Learnings for future iterations:\s*\n((?:\s*[-*].*\n?)+)",
            output or "",
            flags=re.IGNORECASE,
        )
        if not m:
            return []
        items = []
        for line in m.group(1).splitlines():
            val = line.lstrip("-* ").strip()
            if val and val.lower() not in {"none", "n/a", "(none)"}:
                items.append(val)
        return items[:5]

    # ---------- story lifecycle ----------

    def ensure_branch(self):
        branch = self.prd.get("branchName") or "ralph/autonomous"
        last_branch_file = self.script_dir / ".last-branch"
        if last_branch_file.exists():
            last = last_branch_file.read_text(encoding="utf-8").strip()
            if last and last != branch:
                log(
                    "WARNING: prd.json branchName ({}) differs from the last run ({}). "
                    "Archive prd.json and progress.txt BEFORE replacing them with a new run.".format(branch, last)
                )
        last_branch_file.write_text(branch + "\n", encoding="utf-8")

        current = self.git("rev-parse", "--abbrev-ref", "HEAD")
        if current == branch:
            return branch
        code, _ = self.run(["git", "show-ref", "--verify", "--quiet", "refs/heads/" + branch])
        if code == 0:
            self.git("checkout", branch)
        else:
            self.git("checkout", "-b", branch)
        return branch

    def story_mapping(self, story, base_sha, round_no=1, findings="", val_text=""):
        criteria = "\n".join("- " + str(c) for c in story.get("acceptanceCriteria", []))
        owned = story.get("ownedPaths") or []
        cmds = story.get("validationCommands") or []
        val_cmds = ["scripts/ralph/validate.sh " + story["id"]] if self.validate_sh.exists() else []
        val_cmds.extend(cmds)
        return {
            "STORY_ID": story["id"],
            "STORY_TITLE": story.get("title", ""),
            "WORKDIR": str(self.repo),
            "BASE_SHA": base_sha,
            "PRD_PATH": self.find_prd_markdown(),
            "DESCRIPTION": story.get("description", ""),
            "ACCEPTANCE_CRITERIA": criteria or "- (see PRD)",
            "OWNED_PATHS": ", ".join("`" + p + "`" for p in owned) if owned else "(not restricted; stay within story scope)",
            "VALIDATION_COMMANDS": "\n".join("- `" + c + "`" for c in val_cmds) if val_cmds else "- (see AGENTS.md)",
            "ROUND": str(round_no),
            "BLOCKING_FINDINGS": findings or "(none yet)",
            "VALIDATION_RESULT": val_text or "(not run yet)",
        }

    def squash_and_land(self, story, base_sha, review_round, outputs, coder_output):
        self.git("reset", "--soft", base_sha)
        self.git("reset")
        self.git("add", "-A")
        code, _ = self.run(["git", "diff", "--cached", "--quiet"])
        if code == 0:
            return None

        story["passes"] = True
        self.save_prd()
        if self.is_tracked("prd.json"):
            self.git("add", "--", "prd.json")

        learnings = self.extract_learnings(coder_output)
        commit_msg = self.commit_message(story)
        entry = [
            "## {} - {}".format(now_str(), story["id"]),
            "- Implemented: {}".format(story.get("title", "")),
            "- Review: APPROVED at review round {} (max {} fix rounds)".format(review_round, self.max_review_rounds),
            "- Files changed:",
        ]
        changed = self.git("diff", "--cached", "--name-only").splitlines()
        entry.extend("  - `{}`".format(p) for p in changed if p not in STATE_FILES)
        entry.append("- Validation:")
        for cmd, code, _ in outputs:
            entry.append("  - `{}` -> {}".format(cmd, "PASS" if code == 0 else "FAIL"))
        entry.append("- **Learnings for future iterations:**")
        entry.extend("  - " + x for x in (learnings or ["none recorded"]))
        self.append_progress("\n".join(entry))
        if self.is_tracked("progress.txt"):
            self.git("add", "--", "progress.txt")

        self.git_commit(commit_msg)
        sha = self.git("rev-parse", "--short", "HEAD")
        log("\nLanded {} as commit {}: {}".format(story["id"], sha, commit_msg))
        return sha

    def commit_message(self, story):
        title = story.get("title", story["id"]).strip()
        kind = story.get("commitType")
        if not kind:
            kind = "fix" if re.match(r"^(fix|修复|hotfix)\b", title, re.IGNORECASE) else "feat"
        fmt = story.get("commitFormat") or self.prd.get("commitFormat") or "{type}: {title} ({id})"
        scope = story.get("scope", "")
        msg = fmt.format(type=kind, title=title, id=story["id"], scope=scope)
        msg = re.sub(r"Co-authored-by:.*", "", msg, flags=re.IGNORECASE)
        return msg.strip()

    def quarantine_story(self, branch, story, base_sha, reason):
        import uuid
        slug = re.sub(r"[^a-z0-9._-]+", "-", str(story["id"]).lower()).strip("-.") or "story"
        ts = datetime.datetime.now().strftime("%H%M%S") + "-" + uuid.uuid4().hex[:6]
        wip = "ralph-wip/{}-{}".format(slug, ts)
        log("\nQuarantining blocked story {} to branch {}".format(story["id"], wip))
        self.git("checkout", "-b", wip)
        self.git("add", "-A")
        code, _ = self.run(["git", "diff", "--cached", "--quiet"])
        saved = code != 0
        if saved:
            self.git_commit("wip({}): blocked after review (see progress.txt)".format(story["id"]))
        self.git("checkout", branch)
        self.git("reset", "--hard", base_sha)
        if not saved:
            self.git("branch", "-D", wip)
            wip_ref = "none (no code changes to preserve)"
        else:
            wip_ref = wip
        if self.worktree_dirty():
            raise RuntimeError("working tree still dirty after quarantine reset")

        story["passes"] = False
        story["notes"] = "Blocked; WIP: {}".format(wip_ref)
        self.save_prd()
        entry = [
            "## {} - {} BLOCKED".format(now_str(), story["id"]),
            "- WIP branch: `{}`".format(wip_ref),
            "- Integration branch reset to `{}` (clean).".format(base_sha[:8]),
            "- Unresolved findings:",
            "```text",
            tail(reason, 50),
            "```",
        ]
        self.append_progress("\n".join(entry))
        self.commit_state_files("chore(ralph): record {} blocker".format(story["id"]))

    def run_story(self, branch, story):
        base_sha = self.git("rev-parse", "HEAD")
        sid = story["id"]
        log("\n===============================================================")
        log("  Story {}: {} (base {})".format(sid, story.get("title", ""), base_sha[:8]))
        log("===============================================================")

        try:
            coder_out = self.call_llm(
                "coder", self.render_prompt("coder", self.story_mapping(story, base_sha)), sid, 0, base_sha
            )
        except TurnError as exc:
            self.quarantine_story(branch, story, base_sha, "Coder infrastructure failure: " + str(exc))
            raise SystemExit("Error: {}. Aborting run (check CLI auth/quota).".format(exc))

        tampered = self.restore_protected_gates(base_sha)
        last_findings = ""
        if tampered:
            last_findings = "Protected gate files were modified and restored: {}. Do NOT touch them.".format(", ".join(tampered))

        fix_rounds = 0
        review_round = 1
        while True:
            if not self.worktree_dirty() and self.git("rev-parse", "HEAD") == base_sha and not tampered:
                last_findings = "Coder produced no file changes."
                break

            val_ok, outputs = self.run_validation(story)
            val_text = self.format_validation(outputs)
            review_prompt = self.render_prompt(
                "reviewer", self.story_mapping(story, base_sha, review_round, last_findings, val_text)
            )
            snapshot = self._fingerprint(base_sha)
            try:
                review_out = self.call_llm("reviewer", review_prompt, sid, review_round, base_sha)
            except TurnError as exc:
                self.enforce_reviewer_readonly(base_sha, snapshot)
                last_findings = "Reviewer infrastructure failure: " + str(exc)
                self.quarantine_story(branch, story, base_sha, last_findings)
                raise SystemExit("Error: {}. Aborting run.".format(exc))

            reviewer_mutated = self.enforce_reviewer_readonly(base_sha, snapshot)
            verdict, findings = self.parse_verdict(review_out)
            tampered = self.restore_protected_gates(base_sha)
            if reviewer_mutated:
                verdict = "CHANGES_REQUESTED"
                findings = (findings + "\n" if findings else "") + (
                    "Reviewer modified files despite the read-only contract; orchestrator restored the pre-review snapshot. "
                    "Review without editing files."
                )
            if tampered:
                verdict = "CHANGES_REQUESTED"
                findings = (findings + "\n" if findings else "") + "Protected gate files modified again: {}".format(tampered)

            if val_ok and verdict == "APPROVED":
                sha = self.squash_and_land(story, base_sha, review_round, outputs, coder_out)
                if sha is not None:
                    return True
                last_findings = "Reviewer approved, but there was no code diff to land."
                break

            if not val_ok:
                findings = "Deterministic validation FAILED (even if reviewer approved, red checks block landing):\n{}\n\n{}".format(
                    val_text, findings
                )
            last_findings = findings

            if fix_rounds >= self.max_review_rounds:
                log("Story {} hit the fix-round cap ({}).".format(sid, self.max_review_rounds))
                break

            fix_rounds += 1
            review_round += 1
            fixer_prompt = self.render_prompt(
                "fixer", self.story_mapping(story, base_sha, fix_rounds, last_findings, val_text)
            )
            try:
                self.call_llm("fixer", fixer_prompt, sid, fix_rounds, base_sha)
            except TurnError as exc:
                last_findings += "\nFixer infrastructure failure: " + str(exc)
                self.quarantine_story(branch, story, base_sha, last_findings)
                raise SystemExit("Error: {}. Aborting run.".format(exc))
            tampered = self.restore_protected_gates(base_sha)

        self.quarantine_story(branch, story, base_sha, last_findings)
        return False

    def run_final_validation(self):
        for attempt in range(self.max_review_rounds + 1):
            log("\nRunning final aggregate validation: scripts/ralph/final-validation.sh")
            code, out = self.run([str(self.final_validation_sh)], timeout=self.validation_timeout)
            if code == 0:
                self.append_progress("## {} - Final validation passed\n- `scripts/ralph/final-validation.sh` exited 0.".format(now_str()))
                self.commit_state_files("chore(ralph): final validation passed")
                log("\nRalph completed all tasks and final aggregate validation passed!")
                return True
            if attempt >= self.max_review_rounds:
                break
            base_sha = self.git("rev-parse", "HEAD")
            pseudo = {
                "id": "FINAL-VALIDATION",
                "title": "Repair aggregate final validation failure",
                "description": "All stories pass individually, but scripts/ralph/final-validation.sh fails on the integrated branch.",
                "acceptanceCriteria": ["scripts/ralph/final-validation.sh exits 0", "Do not weaken tests or gates"],
                "validationCommands": ["scripts/ralph/final-validation.sh"],
            }
            findings = "Final aggregate validation failed (exit {}):\n```text\n{}\n```".format(code, tail(out, 80))
            self.append_progress("## {} - Final validation failed\n- {}".format(now_str(), findings))
            self.commit_state_files("chore(ralph): record final validation failure")
            base_sha = self.git("rev-parse", "HEAD")
            prompt = self.render_prompt(
                "fixer", self.story_mapping(pseudo, base_sha, attempt + 1, findings, tail(out, 60))
            )
            try:
                self.call_llm("fixer", prompt, "FINAL-VALIDATION", attempt + 1, base_sha)
            except TurnError as exc:
                raise SystemExit("Error during final-validation repair: {}".format(exc))
            self.restore_protected_gates(base_sha)
            code, out = self.run([str(self.final_validation_sh)], timeout=self.validation_timeout)
            if code == 0:
                self.git("add", "-A")
                dirty, _ = self.run(["git", "diff", "--cached", "--quiet"])
                if dirty != 0:
                    self.git_commit("fix: repair aggregate final validation")
                self.append_progress("## {} - Final validation passed after repair R{}\n- Commit: {}".format(now_str(), attempt + 1, self.git("rev-parse", "--short", "HEAD")))
                self.commit_state_files("chore(ralph): final validation passed")
                log("\nRalph completed all tasks after final-validation repair!")
                return True
            self.quarantine_story(
                self.prd.get("branchName") or self.git("rev-parse", "--abbrev-ref", "HEAD"),
                {"id": "FINAL-R{}".format(attempt + 1), "passes": True},
                base_sha,
                "Final-validation repair attempt failed (exit {}):\n{}".format(code, tail(out, 60)),
            )
            base_sha = self.git("rev-parse", "HEAD")
        self.append_progress("## {} - Final validation still failing\n- Exhausted repair rounds; see output above.".format(now_str()))
        self.commit_state_files("chore(ralph): final validation unresolved")
        log("Error: final aggregate validation did not pass.", file=sys.stderr)
        return False

    # ---------- entrypoint ----------

    def preflight(self):
        if not self.llm_command.exists() or not os.access(str(self.llm_command), os.X_OK):
            raise SystemExit("Error: LLM adapter missing or not executable: {}".format(self.llm_command))
        for name in ("coder", "reviewer", "fixer"):
            if not (self.prompts_dir / (name + ".md")).exists():
                raise SystemExit("Error: missing scripts/ralph/prompts/{}.md".format(name))
        if not self.final_validation_sh.exists() or not os.access(str(self.final_validation_sh), os.X_OK):
            raise SystemExit("Error: scripts/ralph/final-validation.sh missing or not executable.")
        if "final validation has not been configured" in self.final_validation_sh.read_text(encoding="utf-8"):
            raise SystemExit("Error: scripts/ralph/final-validation.sh still has the unconfigured placeholder.")
        if self.validate_sh.exists() and "per-story validation has not been configured" in self.validate_sh.read_text(encoding="utf-8"):
            raise SystemExit("Error: scripts/ralph/validate.sh still has the unconfigured placeholder.")
        if not self.validate_sh.exists():
            stories = self.prd["userStories"]
            missing = [s.get("id") for s in stories if not s.get("validationCommands")]
            if missing:
                raise SystemExit(
                    "Error: scripts/ralph/validate.sh is absent, and these stories lack validationCommands: {}. "
                    "Every story needs validationCommands when validate.sh is not used.".format(", ".join(map(str, missing)))
                )
        if not self.allow_dirty and self.worktree_dirty():
            raise SystemExit("Error: working tree is dirty. Commit/stash changes or pass --allow-dirty explicitly.")

    def execute(self):
        self.load_prd()
        self.acquire_lock()
        try:
            self.preflight()
            branch = self.ensure_branch()
            landed = 0
            consecutive_blocks = 0
            attempted_ids = set()

            while self.max_stories == 0 or landed < self.max_stories:
                story = self.ready_story(exclude_ids=attempted_ids)
                if story is None:
                    break
                attempted_ids.add(story["id"])
                ok = self.run_story(branch, story)
                if ok:
                    landed += 1
                    consecutive_blocks = 0
                else:
                    consecutive_blocks += 1
                    if self.on_block == "stop":
                        log("Stopping on blocked story (--on-block stop).")
                        return 1
                    if consecutive_blocks >= self.max_consecutive_blocks:
                        log("Stopping after {} consecutive blocked stories (systemic issue suspected).".format(consecutive_blocks))
                        return 1
                    if self.ready_story(exclude_ids=attempted_ids) is None:
                        blocked_deps = [
                            s["id"] for s in self.prd["userStories"]
                            if s.get("passes") is not True and s["id"] not in attempted_ids
                        ]
                        if blocked_deps:
                            log(
                                "Remaining stories {} depend on a quarantined story under the default priority rule; stopping. "
                                "Declare explicit `dependsOn` on independent stories to let them continue past a quarantine.".format(blocked_deps)
                            )
                        break

            remaining = [s for s in self.prd["userStories"] if s.get("passes") is not True]
            if not remaining:
                return 0 if self.run_final_validation() else 1

            log("\nBatch finished: landed {} stor{}; {} remaining.".format(landed, "y" if landed == 1 else "ies", len(remaining)))
            return 0 if landed > 0 else 1
        finally:
            self.release_lock()


def parse_args(argv):
    p = argparse.ArgumentParser(description="Stateless dual-role Ralph orchestrator")
    p.add_argument("--repo-root", default=None)
    p.add_argument("--llm-command", default=None, help="Executable <role> <prompt-file> adapter (default: scripts/ralph/llm.sh)")
    p.add_argument("--stories", type=int, default=10, help="Max stories to land in this run (0 = unlimited)")
    p.add_argument("--max-review-rounds", type=int, default=3, help="Max fixer rounds per story after initial review")
    p.add_argument("--max-consecutive-blocks", type=int, default=2, help="Stop after N consecutive quarantined stories")
    p.add_argument("--turn-timeout", type=int, default=1800, help="Per-LLM-turn timeout in seconds")
    p.add_argument("--validation-timeout", type=int, default=600, help="Per-validation-command timeout in seconds")
    p.add_argument("--allow-dirty", action="store_true", help="Allow starting with a dirty worktree (risky)")
    p.add_argument("--on-block", choices=["quarantine", "stop"], default="quarantine")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    orch = Orchestrator(args)
    return orch.execute()


if __name__ == "__main__":
    sys.exit(main())
