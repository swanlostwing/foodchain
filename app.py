"""블록체인 기반 농식품 이력 관리 시스템 (Streamlit)"""
from datetime import date, timedelta
from io import BytesIO

import pandas as pd
import qrcode
import streamlit as st

import blockchain as bc

st.set_page_config(page_title="농식품 이력 관리", page_icon="🍓", layout="centered")

PAGES = ["① 단계별 입력", "② 제품 조회", "③ 검증·변조 시연", "④ QR 코드"]

K_HARVEST = "수확일"
K_PROC = "가공 온도(℃)"
K_STORE = "보관 온도(℃)"
K_EXPIRY = "유통기한"
K_OK = "기준 적합"


def get_chain():
    return bc.load_chain()


def fmt_ok(flag: bool) -> str:
    return "✅ 적합" if flag else "⚠️ 기준 이탈"


def make_qr(url: str) -> bytes:
    img = qrcode.make(url)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def harvest_date_of(chain, pid):
    for b in bc.product_blocks(chain, pid):
        if b.data["stage"] == "harvest":
            return date.fromisoformat(b.data["record"][K_HARVEST])
    return None


def short(h: str) -> str:
    return f"{h[:8]}…{h[-6:]}"


st.sidebar.title("🍓 농식품 이력 관리")
st.sidebar.caption(f"대상 식품: **{bc.FOOD['name']}**")

query_pid = st.query_params.get("product")
default_page = 1 if query_pid else 0
page = st.sidebar.radio("메뉴", PAGES, index=default_page)

st.sidebar.divider()
lo, hi = bc.CRITERIA["processing_temp"]
st.sidebar.markdown(
    f"**식품공학 기준**\n\n"
    f"- 가공(예냉) 온도: {lo}~{hi} ℃\n"
    f"- 보관 온도: {bc.CRITERIA['storage_temp'][0]}~{bc.CRITERIA['storage_temp'][1]} ℃\n"
    f"- 유통기한: 수확 후 {bc.CRITERIA['shelf_life_days']}일 이내"
)

chain = get_chain()

# ═════════════ ① 단계별 입력 ═════════════
if page == PAGES[0]:
    st.header("단계별 이력 입력")
    st.caption(bc.FOOD["note"])

    existing = bc.product_ids(chain)
    mode = st.radio("제품 선택", ["새 제품 등록", "기존 제품 이어서 입력"], horizontal=True)

    if mode == "새 제품 등록":
        suggested = f"SB-{date.today():%Y%m%d}-{len(existing) + 1:03d}"
        pid = st.text_input("제품 번호", value=suggested).strip()
    else:
        pid = st.selectbox("제품 번호", existing) if existing else None
        if not existing:
            st.info("등록된 제품이 없습니다. 먼저 새 제품을 등록하세요.")

    if pid:
        done = bc.done_stages(chain, pid)
        st.progress(len(done) / len(bc.STAGES), text=f"진행 {len(done)} / {len(bc.STAGES)} 단계")
        cols = st.columns(len(bc.STAGES))
        for col, (code, name) in zip(cols, bc.STAGES):
            col.markdown(("✅ " if code in done else "⬜ ") + name)

        stage = bc.next_stage(chain, pid)
        if stage is None:
            st.success("모든 단계가 기록되었습니다. '② 제품 조회'에서 확인하세요.")
        else:
            st.subheader(bc.STAGE_NAME[stage])
            with st.form(f"form_{pid}_{stage}", clear_on_submit=False):
                operator = st.text_input("담당자/기관", placeholder="예: 논산 ○○농장")
                record, ok = {}, True

                if stage == "harvest":
                    d = st.date_input("수확일", value=date.today(), max_value=date.today())
                    record[K_HARVEST] = d.isoformat()
                elif stage == "processing":
                    t = st.number_input("가공(선별·세척·예냉) 온도 ℃", -10.0, 40.0, 3.0, 0.5)
                    lo, hi = bc.CRITERIA["processing_temp"]
                    ok = lo <= t <= hi
                    record[K_PROC] = t
                elif stage == "storage":
                    t = st.number_input("보관 온도 ℃", -30.0, 40.0, 2.0, 0.5)
                    lo, hi = bc.CRITERIA["storage_temp"]
                    ok = lo <= t <= hi
                    record[K_STORE] = t
                else:
                    hd = harvest_date_of(chain, pid) or date.today()
                    limit = hd + timedelta(days=bc.CRITERIA["shelf_life_days"])
                    d = st.date_input("유통기한", value=limit, min_value=hd)
                    ok = d <= limit
                    record[K_EXPIRY] = d.isoformat()
                    st.caption(f"수확일 {hd} 기준 권장 최대 유통기한: {limit}")

                submitted = st.form_submit_button("블록에 기록", type="primary")

            if submitted:
                if not pid:
                    st.error("제품 번호를 입력하세요.")
                else:
                    record[K_OK] = ok
                    block = bc.add_block(
                        chain,
                        {
                            "product_id": pid,
                            "stage": stage,
                            "operator": operator or "미입력",
                            "record": record,
                        },
                    )
                    bc.save_chain(chain)
                    if not ok:
                        st.warning("식품공학 기준을 벗어난 값입니다. 기록은 되었고 조회 화면에 표시됩니다.")
                    st.success(f"블록 #{block.index} 기록 완료 · 해시 {short(block.hash)}")
                    if ok:
                        st.rerun()

# ═════════════ ② 제품 조회 ═════════════
elif page == PAGES[1]:
    st.header("제품 이력 조회")
    existing = bc.product_ids(chain)
    if not existing:
        st.info("등록된 제품이 없습니다.")
        st.stop()

    idx = existing.index(query_pid) if query_pid in existing else 0
    pid = st.selectbox("제품 번호", existing, index=idx)

    all_ok, results = bc.verify_chain(chain)
    if all_ok:
        st.success("🔒 블록체인 검증 통과: 기록이 위·변조되지 않았습니다.")
    else:
        bad = [r["index"] for r in results if not r["ok"]]
        st.error(f"🚨 검증 실패: 블록 {bad} 에서 불일치가 발견되었습니다. 이 이력을 신뢰할 수 없습니다.")

    blocks = bc.product_blocks(chain, pid)
    status = {r["index"]: r for r in results}

    for b in blocks:
        r = status[b.index]
        rec = b.data["record"]
        with st.container(border=True):
            head = bc.STAGE_NAME[b.data["stage"]]
            st.markdown(f"**{head}** · 블록 #{b.index} {'✅' if r['ok'] else '❌ 변조 의심'}")
            for k, v in rec.items():
                if k == K_OK:
                    st.write(f"- 식품공학 기준: {fmt_ok(v)}")
                else:
                    st.write(f"- {k}: **{v}**")
            st.caption(f"기록자 {b.data['operator']} · {b.timestamp}")
            with st.expander("해시 정보"):
                st.code(
                    f"이전 해시: {b.previous_hash}\n현재 해시: {b.hash}",
                    language="text",
                )

    missing = [n for c, n in bc.STAGES if c not in bc.done_stages(chain, pid)]
    if missing:
        st.info("아직 기록되지 않은 단계: " + ", ".join(missing))

# ═════════════ ③ 검증·변조 시연 ═════════════
elif page == PAGES[2]:
    st.header("검증 및 변조 시연")
    st.caption("중간 블록의 값을 몰래 바꾸면 해시 검증이 어떻게 실패하는지 보여 줍니다.")

    all_ok, results = bc.verify_chain(chain)
    if all_ok:
        st.success("현재 체인 상태: 정상")
    else:
        st.error("현재 체인 상태: 변조 감지됨")

    df = pd.DataFrame(
        [
            {
                "블록": b.index,
                "제품": b.data.get("product_id", "(제네시스)"),
                "단계": bc.STAGE_NAME.get(b.data.get("stage"), "-"),
                "내용↔해시": "✅" if r["hash_ok"] else "❌",
                "이전 해시 연결": "✅" if r["link_ok"] else "❌",
                "현재 해시": short(b.hash),
            }
            for b, r in zip(chain, results)
        ]
    )
    st.dataframe(df, hide_index=True, use_container_width=True)

    st.subheader("🧪 값 변조하기")
    targets = [b for b in chain if b.index > 0]
    if not targets:
        st.info("변조할 블록이 없습니다. 먼저 이력을 입력하세요.")
    else:
        pick = st.selectbox(
            "변조할 블록",
            targets,
            format_func=lambda b: f"#{b.index} · {b.data['product_id']} · {bc.STAGE_NAME[b.data['stage']]}",
        )
        keys = [k for k in pick.data["record"] if k != K_OK]
        key = st.selectbox("바꿀 항목", keys)
        current = pick.data["record"][key]
        new_val = st.text_input("바꿀 값", value="9.0" if isinstance(current, (int, float)) else "2099-12-31")
        rehash = st.checkbox("공격자가 해당 블록 해시까지 다시 계산한 경우로 시연")

        c1, c2 = st.columns(2)
        if c1.button("값 변조 실행", type="primary"):
            value = float(new_val) if isinstance(current, (int, float)) else new_val
            bc.tamper_block(chain, pick.index, key, value, rehash=rehash)
            st.rerun()
        if c2.button("원상 복구", disabled=not bc.has_backup()):
            bc.restore_chain()
            st.rerun()

        st.caption(
            "기본 변조는 내용과 해시가 어긋나 해당 블록이 바로 실패합니다. "
            "해시까지 다시 계산하면 그 블록은 통과하지만, 다음 블록의 '이전 해시'와 달라져 "
            "연쇄적으로 실패합니다. (맨 마지막 블록이면 이 방식만으로는 잡히지 않아, "
            "실제 시스템에서는 최신 해시를 외부에 공개·분산 저장합니다.)"
        )

# ═════════════ ④ QR 코드 ═════════════
else:
    st.header("제품 QR 코드")
    existing = bc.product_ids(chain)
    if not existing:
        st.info("등록된 제품이 없습니다.")
        st.stop()

    pid = st.selectbox("제품 번호", existing)
    base = st.text_input(
        "앱 접속 주소",
        value="http://localhost:8501",
        help="배포한 앱 주소(https://○○○.streamlit.app)로 바꾸세요.",
    ).rstrip("/")

    url = f"{base}/?product={pid}"
    png = make_qr(url)
    st.image(png, width=260, caption=url)
    st.download_button("QR 이미지 저장 (PNG)", png, file_name=f"{pid}.png", mime="image/png")
    st.caption("QR을 스캔하면 '② 제품 조회' 화면이 해당 제품으로 바로 열립니다.")
