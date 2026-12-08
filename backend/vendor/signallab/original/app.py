"""
Script 2 (optional): Streamlit simulator for the trained Q-learning agent.
Run:  streamlit run app.py
Needs: streamlit, pandas, numpy, and traffic_rl.py in the same folder.
"""
import os
import time
import pandas as pd
import streamlit as st
from traffic_rl import (QAgent, Q_FILE, STEPS, P_NS, P_EW, FIXED_CYCLE,
                        fixed_policy, greedy_policy, run_episode, train)

st.set_page_config(page_title="Traffic Light RL", layout="wide")
st.title("Teaching a Traffic Light to Think")
st.caption("Q-learning agent vs fixed-timer signal, same traffic, side by side.")

# ---------- load / train the agent ----------
if not os.path.exists(Q_FILE):
    st.warning("No trained Q-table found. Run `python traffic_rl.py` or train here.")
    if st.button("Train now (takes a few seconds)"):
        with st.spinner("Training..."):
            train()[0].save()
        st.rerun()
    st.stop()
agent = QAgent.load()

# ---------- sidebar ----------
st.sidebar.header("Traffic settings")
p_ns = st.sidebar.slider("North-South arrival rate", 0.05, 0.9, P_NS, 0.05)
p_ew = st.sidebar.slider("East-West arrival rate", 0.05, 0.9, P_EW, 0.05)
seed = st.sidebar.number_input("Random seed", 0, 10_000, 42)
speed = st.sidebar.slider("Playback delay (sec/step)", 0.0, 0.3, 0.05, 0.01)
st.sidebar.caption(f"Agent was trained at NS={P_NS}, EW={P_EW}. Change the rates to test how it copes.")

if st.sidebar.button("Run simulation", type="primary"):
    st.session_state.hist = {
        "Fixed timer": run_episode(fixed_policy, seed, p_ns, p_ew),
        "Q-learning": run_episode(greedy_policy(agent), seed, p_ns, p_ew),
    }
if "hist" not in st.session_state:
    st.info("Set the traffic in the sidebar and press **Run simulation**.")
    st.stop()
hist = st.session_state.hist


# ---------- drawing ----------
def draw(t):
    cols = st.columns(2)
    for col, name in zip(cols, hist):
        phase, qns, qew = hist[name][t]
        with col:
            st.subheader(name)
            c1, c2 = st.columns(2)
            c1.markdown(f"**North-South** {'🟢' if phase == 0 else '🔴'}")
            c1.markdown(f"{'🚗' * min(qns, 15)}  ({qns})")
            c2.markdown(f"**East-West** {'🟢' if phase == 1 else '🔴'}")
            c2.markdown(f"{'🚙' * min(qew, 15)}  ({qew})")
            avg = sum(a + b for _, a, b in hist[name][:t + 1]) / (t + 1)
            st.metric("Average queue so far", f"{avg:.2f}")
    df = pd.DataFrame({n: [a + b for _, a, b in hist[n][:t + 1]] for n in hist})
    st.line_chart(df, height=250)


t = st.slider("Time step", 0, STEPS - 1, STEPS - 1)
if st.button("Play from start"):
    ph = st.empty()
    for step in range(STEPS):
        with ph.container():
            draw(step)
        time.sleep(speed)
else:
    draw(t)

final = {n: sum(a + b for _, a, b in hist[n]) / STEPS for n in hist}
gain = (final["Fixed timer"] - final["Q-learning"]) / final["Fixed timer"] * 100
st.success(f"Full episode average queue: fixed {final['Fixed timer']:.2f} vs "
           f"Q-learning {final['Q-learning']:.2f} ({gain:.1f}% better)")
