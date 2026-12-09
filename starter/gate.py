import math

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def _validate_branch(rows: list[dict], expected_ids: set[str], version: str, config_hash: str, lock: dict) -> dict[str, dict]:
    if not isinstance(rows, list):
        raise EvidenceError("Trace nhánh phải là danh sách")
    by_id: dict[str, dict] = {}
    tasks = lock["tasks"]
    for row in rows:
        if not isinstance(row, dict):
            raise EvidenceError("Dòng trace phải là object")
        try:
            TraceRow.from_dict(row)
        except (ValueError, TypeError, KeyError) as exc:
            raise EvidenceError(f"Dòng trace không hợp lệ: {exc}") from exc
        tid = row["task_id"]
        if tid in by_id:
            raise EvidenceError(f"Trùng task_id: {tid}")
        if tid not in tasks:
            raise EvidenceError(f"task_id ngoài khóa: {tid}")
        if row["split"] != "val":
            raise EvidenceError(f"Sai split {row['split']!r} ở {tid}")
        if row["version"] != version:
            raise EvidenceError(f"Sai version {row['version']!r} ở {tid}, cần {version!r}")
        if row["config_hash"] != config_hash:
            raise EvidenceError(f"Sai config_hash ở {tid}")
        meta = tasks[tid]
        if row["task_hash"] != meta["sha256"] or row["family"] != meta["family"] or row["protected"] != meta["protected"]:
            raise EvidenceError(f"Metadata tác vụ không khớp khóa ở {tid}")
        if row["evaluator_hash"] != lock["evaluator_hash"] or row["budget_hash"] != lock["budget_hash"]:
            raise EvidenceError(f"Hash evaluator hoặc budget không khớp khóa ở {tid}")
        if "lock_hash" in lock and row["lock_hash"] != lock["lock_hash"]:
            raise EvidenceError(f"lock_hash không khớp ở {tid}")
        call_ids = row["usage"]["call_ids"]
        if not isinstance(call_ids, list) or not (1 <= len(call_ids) <= 3) or len(set(call_ids)) != len(call_ids):
            raise EvidenceError(f"usage.call_ids không hợp lệ ở {tid}")
        by_id[tid] = row

    if set(by_id) != expected_ids:
        raise EvidenceError("Thiếu hoặc thừa task_id so với khóa")
    return by_id


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    expected_ids = set(lock["tasks"])
    base_by_id = _validate_branch(base, expected_ids, "v0", lock["base_hash"], lock)
    cand_by_id = _validate_branch(cand, expected_ids, "v1", lock["cand_hash"], lock)

    if not expected_ids:
        raise EvidenceError("Danh sách tác vụ khóa rỗng")

    first = next(iter(base_by_id.values()))
    run_sig = (first["mode"], first["model"], first["seed"], first["run_id"])
    for row in (*base_by_id.values(), *cand_by_id.values()):
        if (row["mode"], row["model"], row["seed"], row["run_id"]) != run_sig:
            raise EvidenceError("Hai nhánh không cùng mode, model, seed hoặc run_id")

    for idx, tid in enumerate(sorted(expected_ids)):
        exp_base = 2 * idx if idx % 2 == 0 else 2 * idx + 1
        exp_cand = 2 * idx + 1 if idx % 2 == 0 else 2 * idx
        if base_by_id[tid]["pair_order"] != exp_base or cand_by_id[tid]["pair_order"] != exp_cand:
            raise EvidenceError(f"Sai pair_order ở {tid}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_by_id = {row["task_id"]: row for row in base}
    cand_by_id = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []

    for tid in sorted(base_by_id):
        b_row = base_by_id[tid]
        c_row = cand_by_id[tid]
        b_pass = bool(b_row["passed"])
        c_pass = bool(c_row["passed"])
        is_prot = tid in protected
        if b_pass and c_pass:
            n11 += 1
        elif not b_pass and c_pass:
            b += 1
            flips.append({"task_id": tid, "family": b_row["family"], "direction": "b", "protected": is_prot})
        elif b_pass and not c_pass:
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({"task_id": tid, "family": b_row["family"], "direction": "c", "protected": is_prot})
        else:
            n00 += 1

    return {"n11": n11, "b": b, "c": c, "n00": n00, "c_protected": c_protected, "flips": flips}


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if isinstance(b, bool) or isinstance(c, bool) or not isinstance(b, int) or not isinstance(c, int):
        raise ValueError("b và c phải là số nguyên không âm")
    if b < 0 or c < 0:
        raise ValueError("b và c phải không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(m, i) for i in range(k + 1)) / (2 ** m)
    return min(1.0, 2.0 * tail)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Mức tăng ròng {net_gain} nhỏ hơn ngưỡng {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng {stats['c']} vượt ngưỡng {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"Số bài protected bị làm hỏng {stats['c_protected']} vượt ngưỡng {prereg['max_protected_broken']}")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng {stats['critical']} vượt ngưỡng {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Mức tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng {prereg['max_token_increase_pct']}%"
        )
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Giá trị p {stats['p_value']:.4f} vượt ngưỡng alpha {prereg['alpha']}")

    if reasons:
        return ("REJECT", reasons)
    return ("ACCEPT", [])
