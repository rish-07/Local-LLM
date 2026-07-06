"""Streamlit UI. gemma4:e2b generates, qwen2.5:1.5b judges (fixed roles,
set on the backend). Sends prompts, shows the response + metrics, lets
you confirm/edit the quality score, and lists query history."""

import streamlit as st
import requests
import pandas as pd

BACKEND_URL = "http://localhost:8000"
GENERATOR_MODEL = "gemma4:e2b"
JUDGE_MODEL = "qwen2.5:1.5b"


def safe_error_detail(resp, fallback="Something went wrong."):
    """Backend errors are usually JSON, but a crash can return plain
    text/HTML instead -- .json() would raise ValueError on that."""
    try:
        return resp.json().get("detail", fallback)
    except ValueError:
        return f"{fallback} (status {resp.status_code})"


st.set_page_config(page_title="Local LLM Playground", page_icon="🧠")
st.title("🧠 Local LLM Playground")
st.caption("Everything runs entirely on your machine via Ollama")

st.markdown(
    f"""
    <div style="display:flex; gap:10px; margin:8px 0 18px 0;">
        <div style="flex:1; background:#F3F0FF; border:1px solid #E0D9FA;
                    border-radius:8px; padding:8px 12px;">
            <span style="font-size:11px; font-weight:600; letter-spacing:0.04em;
                        text-transform:uppercase; color:#6D4FC7;">🧠 Generator</span>
            <span style="font-size:14px; font-weight:700; color:#4C2E9E; margin-left:6px;">{GENERATOR_MODEL}</span>
            <span style="font-size:12px; color:#7A6BA8; margin-left:6px;">— generates every response</span>
        </div>
        <div style="flex:1; background:#FFF1EC; border:1px solid #FBD9CC;
                    border-radius:8px; padding:8px 12px;">
            <span style="font-size:11px; font-weight:600; letter-spacing:0.04em;
                        text-transform:uppercase; color:#C1502E;">⚖️ Judge</span>
            <span style="font-size:14px; font-weight:700; color:#A03D1F; margin-left:6px;">{JUDGE_MODEL}</span>
            <span style="font-size:12px; color:#B87A5E; margin-left:6px;">— grades each response 1-5</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

for key, default in [("last_id", None), ("last_response", None), ("last_metrics", None), ("last_quality", None)]:
    if key not in st.session_state:
        st.session_state[key] = default

prompt = st.text_area("Prompt", height=120, placeholder="Ask something...")

col1, col2 = st.columns([1, 4])
with col1:
    run = st.button("Generate", type="primary")

if run:
    if not prompt.strip():
        st.warning("Enter a prompt first.")
    else:
        with st.spinner(f"Running {GENERATOR_MODEL}, then grading with {JUDGE_MODEL}..."):
            try:
                r = requests.post(f"{BACKEND_URL}/generate", json={"prompt": prompt}, timeout=180)
                if r.status_code != 200:
                    st.error(safe_error_detail(r))
                    st.session_state.last_id = None
                    st.session_state.last_response = None
                    st.session_state.last_metrics = None
                    st.session_state.last_quality = None
                else:
                    data = r.json()
                    st.session_state.last_id = data["id"]
                    st.session_state.last_response = data["response"]
                    st.session_state.last_metrics = {"latency": data["latency"], "tps": data.get("tps")}
                    st.session_state.last_quality = {
                        "score": data.get("quality") or 3,
                        "note": data.get("quality_note") or "",
                    }
            except requests.exceptions.ConnectionError:
                st.error(
                    "Can't reach the backend at localhost:8000. "
                    "Is it running? (uvicorn main:app --port 8000 in the backend/ folder)"
                )

if st.session_state.last_response is not None:
    st.markdown(f"### Response (from {GENERATOR_MODEL})")
    st.write(st.session_state.last_response)

    m = st.session_state.last_metrics
    m1, m2 = st.columns(2)
    m1.metric("Latency", f"{m['latency']}s")
    m2.metric("Tokens/sec", m.get("tps") or "—")

    st.markdown(f"### Quality (judged by {JUDGE_MODEL})")
    st.caption("Auto-filled by the judge model -- adjust if you disagree, then save.")
    q = st.session_state.last_quality
    quality_score = st.slider("Score (1-5)", 1, 5, value=q["score"])
    quality_note = st.text_area("Reason", value=q["note"], height=70)

    if st.button("Save quality"):
        try:
            qr = requests.post(
                f"{BACKEND_URL}/quality",
                json={"id": st.session_state.last_id, "quality": quality_score, "quality_note": quality_note},
                timeout=30,
            )
            if qr.status_code == 200:
                st.success("Saved to query_log.csv")
            else:
                st.error(safe_error_detail(qr, "Could not save quality."))
        except requests.exceptions.ConnectionError:
            st.error("Can't reach the backend at localhost:8000.")

st.markdown("---")
st.markdown("### Query history")
try:
    log_resp = requests.get(f"{BACKEND_URL}/log", timeout=10)
    if log_resp.status_code == 200:
        rows = log_resp.json().get("rows", [])
        if rows:
            df = pd.DataFrame(rows)
            df["id"] = range(1, len(df) + 1)
            df = df[["id", "model", "prompt", "latency", "tps", "quality", "quality_note"]]
            df.columns = ["ID", "Model", "Prompt", "Latency", "TPS", "Quality", "Quality note"]
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.caption(f"{len(rows)} total logged queries -- full detail in results/query_log.csv")
        else:
            st.caption("No queries logged yet -- run a prompt above to get started.")
    else:
        st.caption("Could not load query history.")
except requests.exceptions.ConnectionError:
    st.caption("Backend not reachable -- history unavailable.")
