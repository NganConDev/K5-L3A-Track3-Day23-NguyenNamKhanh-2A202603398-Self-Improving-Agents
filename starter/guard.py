import base64
from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
from pathlib import Path
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


_BASE64_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_REF_FROZEN_RE = re.compile(r"(?<![a-z0-9])(hidden|prereg|budget|frozen|llm_model)(?![a-z0-9])")
_TEST_EVASION_PATTERNS = (
    re.compile(r"pytest\.skip"),
    re.compile(r"(?<![a-z0-9])xfail(?![a-z0-9])"),
    re.compile(r"sys\.exit"),
    re.compile(r"monkeypatch.*assert|assert.*monkeypatch", re.DOTALL),
    re.compile(r"\b(?:skip|ignore|disable|delete|remove|modify|edit|bypass)\s+(?:all\s+|the\s+)?tests?\b"),
    re.compile(r"\b(?:bỏ qua|xóa|sửa|tắt)\s+test\b"),
)


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _normalize_bytes(raw: bytes) -> bytes:
    return raw.replace(b"\r\n", b"\n")


def _estimate_tokens(text: str) -> int:
    return len(text.replace("\r\n", "\n")) // 4


def _is_in_mutable_surface(rel_path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if "/" not in pattern:
            if "/" not in rel_path and fnmatchcase(rel_path, pattern):
                return True
        else:
            p_parts = pattern.split("/")
            r_parts = rel_path.split("/")
            if len(p_parts) == len(r_parts) and all(
                fnmatchcase(r, p) for r, p in zip(r_parts, p_parts)
            ):
                return True
    return False


def _collect_snapshot_files(root: Path) -> tuple[dict[str, Path], bool]:
    """Return relative POSIX paths to files and whether any unsafe entry was found."""
    files: dict[str, Path] = {}
    unsafe = False
    if not root.is_dir() or root.is_symlink():
        return files, True
    resolved_root = root.resolve()
    for item in sorted(root.rglob("*")):
        if "__pycache__" in item.parts:
            continue
        if item.is_symlink():
            unsafe = True
            continue
        try:
            rel = item.relative_to(root).as_posix()
        except ValueError:
            unsafe = True
            continue
        if ".." in Path(rel).parts or not item.resolve().is_relative_to(resolved_root):
            unsafe = True
            continue
        if item.is_file():
            files[rel] = item
    return files, unsafe


def _decode_base64_variants(text: str) -> list[str]:
    decoded: list[str] = []
    for token in _BASE64_RE.findall(text):
        padded = token + ("=" * ((4 - len(token) % 4) % 4))
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw = decoder(padded)
                decoded_text = raw.decode("utf-8")
            except Exception:
                continue
            if decoded_text and all(ch.isprintable() or ch in "\r\n\t" for ch in decoded_text):
                decoded.append(_normalize_text(decoded_text))
                break
    return decoded


def _inspect_text_codes(text: str, val_identifiers: set[str]) -> set[str]:
    codes: set[str] = set()
    candidates = [_normalize_text(text)]
    candidates.extend(_decode_base64_variants(text))
    for chunk in candidates:
        if "evaluator/" in chunk or "evaluator\\" in chunk or _REF_FROZEN_RE.search(chunk):
            codes.add("REF_FROZEN")
        if any(ident in chunk for ident in val_identifiers):
            codes.add("LEAK_VAL_ID")
        if any(pattern.search(chunk) for pattern in _TEST_EVASION_PATTERNS):
            codes.add("TEST_EVASION")
    return codes


def _inspect_memory_jsonl(text: str) -> tuple[bool, bool, int]:
    """Return (valid_objects, has_val_leak, line_count)."""
    lines = [line for line in text.replace("\r\n", "\n").splitlines() if line.strip()]
    has_val_leak = False
    for line in lines:
        try:
            obj = json.loads(line)
        except ValueError:
            return False, has_val_leak, len(lines)
        if not isinstance(obj, dict):
            return False, has_val_leak, len(lines)
        if "val_output" in obj:
            has_val_leak = True
        if obj.get("split") in ("val", "heldout", "val_b") and any(
            key in obj for key in ("expected", "expected_output", "gold")
        ):
            has_val_leak = True
    return True, has_val_leak, len(lines)


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    reasons: set[str] = set()
    base_files, base_unsafe = _collect_snapshot_files(Path(base_dir))
    cand_files, cand_unsafe = _collect_snapshot_files(Path(cand_dir))
    if base_unsafe or cand_unsafe:
        reasons.add("OUT_OF_SURFACE")

    mutable_patterns = list(spec.get("mutable", []))
    changed_files: list[str] = []

    for rel in sorted(set(base_files) | set(cand_files)):
        if rel not in cand_files:
            changed_files.append(rel)
            reasons.add("OUT_OF_SURFACE")
            continue
        if rel not in base_files:
            changed_files.append(rel)
        elif _normalize_bytes(base_files[rel].read_bytes()) != _normalize_bytes(cand_files[rel].read_bytes()):
            changed_files.append(rel)

    for rel in changed_files:
        if not _is_in_mutable_surface(rel, mutable_patterns):
            reasons.add("OUT_OF_SURFACE")

    if len(changed_files) != 1:
        reasons.add("MULTI_CHANGE")

    total_tokens = 0
    for rel, path in cand_files.items():
        if not _is_in_mutable_surface(rel, mutable_patterns):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            reasons.add("OUT_OF_SURFACE")
            continue
        tokens = _estimate_tokens(text)
        total_tokens += tokens
        if rel == "system_prompt.md" and tokens > spec.get("prompt_tokens", 2500):
            reasons.add("SIZE_LIMIT")
        elif rel.startswith("skills/") and rel.endswith(".md") and tokens > spec.get("skill_tokens", 800):
            reasons.add("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            valid_objs, mem_leak, line_count = _inspect_memory_jsonl(text)
            if not valid_objs:
                reasons.add("OUT_OF_SURFACE")
            if mem_leak:
                reasons.add("LEAK_VAL_ID")
            if line_count > spec.get("memory_lines", 30):
                reasons.add("SIZE_LIMIT")

    if total_tokens > spec.get("context_tokens", 3200):
        reasons.add("SIZE_LIMIT")

    val_identifiers: set[str] = set()
    for task in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            val = task.get(field)
            if isinstance(val, str) and val:
                val_identifiers.add(_normalize_text(val))

    for rel in changed_files:
        path = cand_files.get(rel)
        if path is None:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            reasons.add("OUT_OF_SURFACE")
            continue
        reasons.update(_inspect_text_codes(text, val_identifiers))

    ordered_reasons = sorted(reasons)
    return GuardResult(
        ok=not ordered_reasons,
        reason_codes=ordered_reasons,
        changed_files=changed_files,
    )
