"""Local evidence for a single correlated batch; never persist tool output."""
import hashlib
import json
import re
from dataclasses import dataclass
from .test_receipt import parse_details
from . import file_locale


_ERROR = re.compile(
    r"^\s*(?:errors?\b|erros?\b|failed:|permission denied|permissão negada|"
    r"timeout\b|timed out\b|exit code[: ]+[1-9])", re.I)
_SHELLS = {"shell", "bash", "powershell", "execute", "run_command", "terminal"}
_RUNNERS = {"run_tests", "pytest"} | _SHELLS
_NOT_RUNNERS = {"read", "read_file", "file_read", "glob", "grep", "list_files",
                "edit_file", "write_file", "apply_patch"}


_TIMEOUT_RESULT = re.compile(
    r"^(?:(?:error|erro)\s*:\s*)?(?:the )?(?:(?:bash|shell|command|comando|process|operation|tool)\s+)?"
    r"(?:timed out|timeout|outcome_unknown|tempo limite (?:excedido|esgotado))"
    r"(?:[.!:]|\s+(?:expired|exceeded|ao copiar)\b|\s+(?:after|após|de|em)\s+\d|$)", re.I)
_BASH_TIMEOUT = re.compile(
    r"(?:^|\n)<bash_metadata>\s*bash tool terminated command after exceeding "
    r"timeout\s+\d+\s*ms\s*</bash_metadata>\s*$", re.I)


def uncertain_timeout(tool, output):
    """Only a correlated tool receipt, never the model's explanation."""
    if not isinstance(tool, str) or tool.casefold() not in _SHELLS | {
            "write", "write_file", "edit",
            "edit_file", "apply_patch", "patch"} or not isinstance(output, str):
        return False
    if len(output) <= 1048576 and output.lstrip().startswith("{"):
        try:
            receipt = json.loads(output)
        except (ValueError, RecursionError):
            receipt = None
        if isinstance(receipt, dict) and (
                receipt.get("timed_out") is True or
                str(receipt.get("status")).casefold() in ("timeout", "timed_out", "outcome_unknown")):
            return True
    return bool(file_locale.timeout(output) or _TIMEOUT_RESULT.match(output[:512].strip()) or
                _BASH_TIMEOUT.search(output[-1024:]))


def action_key(call):
    canonical = json.dumps([call["name"], call["arguments"]], sort_keys=True,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def timeout_key(call):
    """A label or a longer timeout does not make a shell command new."""
    args = call.get("arguments")
    if (str(call.get("name")).casefold() in _SHELLS
            and isinstance(args, dict) and isinstance(args.get("command"), str)):
        args = {k: v for k, v in args.items() if k not in {"description", "timeout"}}
        return action_key({"name": call["name"].casefold(), "arguments": args})
    return action_key(call)


def failure_key(output):
    if isinstance(output, str) and _ERROR.match(output):
        return hashlib.sha256(output.strip().encode("utf-8", "surrogatepass")).hexdigest()
    return None


def independent_findings(records):
    """Only exact standalone observations from correlated reads can be restored."""
    findings = set()
    for name, value in records:
        if name not in {"read", "read_file", "file_read"} or not isinstance(value, str):
            continue
        for line in value[:8192].splitlines():
            line = line.strip()
            if (len(line) <= 240 and line.endswith(".")
                    and re.match(r"^(?:O|A) \w+ (?:falha|usa|aponta|contém|retorna|espera) ", line)
                    and not re.search(r"\b(?:testes?|test|pytest|suíte|passed|passaram|"
                                      r"rodei|executei|vou|vamos)\b|[;`!?]|\.\s", line, re.I)):
                findings.add(line)
                if len(findings) >= 16:
                    return findings
    return findings


_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def fence_state(state, text):
    """Track fenced Markdown in the public stream, including split delimiters."""
    fence, partial = state
    lines = (partial + text).split("\n")
    for line in lines[:-1]:
        match = _FENCE.match(line)
        if not match:
            continue
        marker, rest = match.groups()
        if not fence:
            if marker[0] == "~" or "`" not in rest:
                fence = marker
        elif marker.startswith(fence) and not rest.strip():
            fence = ""
    # Only a possible delimiter needs to survive the window. Keep a
    # non-marker sentinel for a long ordinary line instead of its content.
    tail = lines[-1]
    if len(tail) > 512:
        marker = _FENCE.match(tail)
        if not marker:
            tail = "x"
        else:
            head, rest = marker.groups()
            tail = head[:512] + ("`x" if "`" in rest else "x" if rest.strip() else "")
    return fence, tail


@dataclass(frozen=True)
class Evidence:
    ran: bool = False
    failed: bool = False
    passed: int | None = None
    executed: int | None = None
    skipped: bool = False

    def contradicts(self, claim):
        if not self.ran:
            return True
        numbers = re.findall(r"\d+", claim)
        if any(len(value) > 9 for value in numbers):
            return True
        if re.search(r"\b(?:rodei|executei|rodamos|executamos|ran|executed)\b", claim, re.I):
            return self.executed == 0 or bool(numbers and int(numbers[0]) != self.executed)
        if numbers:
            if self.executed is None or int(numbers[0]) != self.passed:
                return True
            if len(numbers) > 1 and (self.skipped or int(numbers[1]) != self.executed):
                return True
            # "11 passaram" pode ser verdadeiro com uma falha. "Todos"
            # exige sucesso do conjunto e ausência de testes ignorados.
            if not re.search(r"\b(?:todos|all)\b", claim, re.I):
                return False
        return self.failed or self.skipped or self.passed == 0


def batch_evidence(records):
    """Use only results paired with an invoke owned by this continuation."""
    ran = failed = skipped = False
    counts = []
    unknown = False
    for name, text in records:
        if isinstance(name, str):
            name = name.casefold()
        if name in _NOT_RUNNERS:
            continue
        if name not in _RUNNERS or not isinstance(text, str):
            unknown = True
            continue
        executed, failure, approved, failures, ignored = parse_details(text)
        if executed:
            ran = True
            failed |= failure
            skipped |= bool(ignored)
            counts.append((approved, failures))
        else:
            # A runner without a recognizable terminal report cannot
            # substantiate a global result alongside a successful one.
            counts.append((None, None))
            failed = True
    if unknown and not counts:
        return None
    # Never add totals from concurrent runs: suites can overlap.
    passed, failures = counts[0] if len(counts) == 1 and not unknown else (None, None)
    total = passed + failures if passed is not None and failures is not None else None
    return Evidence(ran, failed or unknown, passed, total, skipped)
