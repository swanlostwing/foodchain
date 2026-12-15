"""농식품 이력 관리용 미니 블록체인 (표준 라이브러리만 사용)

대상 식품: 설향 딸기(생과)
기록 항목: 수확일, 가공(예냉) 온도, 보관 온도, 유통기한
"""
import hashlib
import json
import os
import shutil
from dataclasses import dataclass, asdict, field
from datetime import datetime

GENESIS_PREV = "0" * 64
CHAIN_FILE = "chain.json"
BACKUP_FILE = "chain_backup.json"

FOOD = {
    "name": "설향 딸기(생과)",
    "note": "수확 후 호흡·수분 손실이 빨라 예냉과 저온 유통이 품질을 좌우하는 과채류",
}
CRITERIA = {
    "processing_temp": (0.0, 5.0),
    "storage_temp": (0.0, 5.0),
    "shelf_life_days": 7,
}

STAGES = [
    ("harvest", "① 수확"),
    ("processing", "② 가공(예냉)"),
    ("storage", "③ 보관"),
    ("distribution", "④ 유통"),
]
STAGE_NAME = dict(STAGES)


@dataclass
class Block:
    index: int
    timestamp: str
    data: dict
    previous_hash: str
    hash: str = field(default="")

    def compute_hash(self) -> str:
        payload = json.dumps(
            {
                "index": self.index,
                "timestamp": self.timestamp,
                "data": self.data,
                "previous_hash": self.previous_hash,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def seal(self) -> "Block":
        self.hash = self.compute_hash()
        return self

    def to_dict(self) -> dict:
        return asdict(self)


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def create_genesis() -> Block:
    data = {"type": "genesis", "food": FOOD["name"]}
    return Block(0, now(), data, GENESIS_PREV).seal()


def add_block(chain: list, data: dict) -> Block:
    block = Block(len(chain), now(), data, chain[-1].hash).seal()
    chain.append(block)
    return block


def verify_chain(chain: list):
    results = []
    for i, b in enumerate(chain):
        hash_ok = b.hash == b.compute_hash()
        expected_prev = GENESIS_PREV if i == 0 else chain[i - 1].hash
        link_ok = b.previous_hash == expected_prev and b.index == i
        results.append(
            {"index": i, "hash_ok": hash_ok, "link_ok": link_ok, "ok": hash_ok and link_ok}
        )
    return all(r["ok"] for r in results), results


def load_chain(path: str = CHAIN_FILE) -> list:
    if not os.path.exists(path):
        chain = [create_genesis()]
        save_chain(chain, path)
        return chain
    with open(path, encoding="utf-8") as f:
        return [Block(**d) for d in json.load(f)]


def save_chain(chain: list, path: str = CHAIN_FILE) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump([b.to_dict() for b in chain], f, ensure_ascii=False, indent=2)


def product_blocks(chain: list, product_id: str) -> list:
    return [b for b in chain if b.data.get("product_id") == product_id]


def product_ids(chain: list) -> list:
    seen = []
    for b in chain:
        pid = b.data.get("product_id")
        if pid and pid not in seen:
            seen.append(pid)
    return seen


def done_stages(chain: list, product_id: str) -> list:
    return [b.data["stage"] for b in product_blocks(chain, product_id)]


def next_stage(chain: list, product_id: str):
    done = done_stages(chain, product_id)
    for code, _ in STAGES:
        if code not in done:
            return code
    return None


def backup_chain(chain: list) -> None:
    if not os.path.exists(BACKUP_FILE):
        save_chain(chain, BACKUP_FILE)


def restore_chain() -> list:
    if os.path.exists(BACKUP_FILE):
        shutil.copyfile(BACKUP_FILE, CHAIN_FILE)
        os.remove(BACKUP_FILE)
    return load_chain()


def has_backup() -> bool:
    return os.path.exists(BACKUP_FILE)


def tamper_block(chain: list, index: int, key: str, value, rehash: bool = False) -> None:
    backup_chain(chain)
    block = chain[index]
    block.data["record"][key] = value
    if rehash:
        block.hash = block.compute_hash()
    save_chain(chain)
