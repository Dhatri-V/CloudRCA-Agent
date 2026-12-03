"""Local Streamlit entry point for the CloudRCA incident dashboard."""

from __future__ import annotations

import html
import json
import re
import time
from datetime import datetime
from pathlib import Path

import streamlit as st
from cloudrca_backend.api import Artifact, Dataset, Job, Page
from cloudrca_backend.dashboard import (
    BackendClient,
    BackendClientError,
    DashboardSettings,
    agent_walkthrough,
    display_label,
    incident_evidence,
    incident_summary,
    job_run_summary,
    layer_state,
)

SAMPLE_DATASET = Path(__file__).parent / "config" / "samples" / "redis_vm_cpu_incident.jsonl"
LAYERS = (("Application", "application"), ("Database", "database"), ("VM", "vm_guest_os"), ("Hypervisor", "host_hypervisor"))
PIPELINE_STEPS = (
    ("Upload", "JSON or JSONL logs and metrics"),
    ("Group", "Events are cleaned and grouped into incidents"),
    ("Specialists", "Database, VM and hypervisor agents read the evidence"),
    ("Correlate", "Signals from each layer are linked in time"),
    ("Report", "The main RCA agent names a root cause and cites evidence IDs"),
)
STYLE = """
<style>
@import url("https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap");
:root {
  --bg: #060a14; --card: rgba(15, 23, 42, .72); --card-solid: #0d1424; --line: rgba(148, 163, 184, .14); --line-strong: rgba(148, 163, 184, .28);
  --ink: #f1f5f9; --text: #cbd5e1; --muted: #8b9ab3;
  --cyan: #22d3ee; --violet: #a78bfa; --brand: #22d3ee; --brand-soft: rgba(34, 211, 238, .12);
  --ok: #34d399; --ok-soft: rgba(52, 211, 153, .12); --bad: #fb7185; --bad-soft: rgba(251, 113, 133, .12);
  --warn: #fbbf24; --warn-soft: rgba(251, 191, 36, .12);
  --mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
}
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea {font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;}
.stApp {background: var(--bg);
  background-image: radial-gradient(1200px 600px at 85% -10%, rgba(34, 211, 238, .10), transparent 60%),
    radial-gradient(900px 500px at 10% 0%, rgba(167, 139, 250, .10), transparent 60%),
    linear-gradient(rgba(148, 163, 184, .035) 1px, transparent 1px), linear-gradient(90deg, rgba(148, 163, 184, .035) 1px, transparent 1px);
  background-size: auto, auto, 40px 40px, 40px 40px; background-attachment: fixed;}
#MainMenu, footer, [data-testid="stDecoration"] {display: none;}
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding-top: 2rem; max-width: 1220px;}
h1, h2, h3 {color: var(--ink); letter-spacing: -.015em;}
p, li {color: var(--text);}
[data-testid="stCaptionContainer"] p {color: var(--muted);}
[data-testid="stAlert"] {border-radius: 12px; background: var(--card); border: 1px solid var(--line);}

/* Widgets */
.stButton button, .stDownloadButton button {border-radius: 10px; font-weight: 600; border: 1px solid var(--line-strong); background: rgba(15, 23, 42, .8);
  color: var(--ink); transition: border-color .15s, box-shadow .15s, color .15s;}
.stButton button:hover, .stDownloadButton button:hover {border-color: var(--cyan); color: var(--cyan); box-shadow: 0 0 0 3px rgba(34, 211, 238, .12);}
button[data-testid="stBaseButton-primary"] {background: linear-gradient(135deg, #06b6d4, #8b5cf6); border: none; color: #fff;
  box-shadow: 0 8px 24px -8px rgba(34, 211, 238, .6);}
button[data-testid="stBaseButton-primary"]:hover {color: #fff; box-shadow: 0 10px 30px -6px rgba(139, 92, 246, .7);}
button[data-testid="stBaseButton-primary"] p {color: #fff;}
[data-testid="stFileUploaderDropzone"] {background: rgba(34, 211, 238, .04); border: 1.5px dashed rgba(34, 211, 238, .45); border-radius: 12px;}
[data-baseweb="select"] > div {border-radius: 10px; background: var(--card-solid); border-color: var(--line-strong);}
[data-testid="stExpander"] details {border: 1px solid var(--line); border-radius: 12px; background: var(--card);}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius: 16px;}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.option-title) {background: var(--card); border-color: var(--line); backdrop-filter: blur(8px);}
.option-title {font-weight: 700; color: var(--ink); font-size: 1.05rem; margin-bottom: .1rem;}
.option-text {color: var(--muted); font-size: .9rem; margin-bottom: .6rem;}
@media (prefers-reduced-motion: no-preference) {.pulse {animation: pulse 1.6s ease-in-out infinite;}}
@keyframes pulse {0%, 100% {opacity: 1;} 50% {opacity: .35;}}

/* Sidebar */
section[data-testid="stSidebar"] {background: rgba(5, 9, 18, .92); border-right: 1px solid var(--line);}
section[data-testid="stSidebar"] * {color: #a3b0c5;}
section[data-testid="stSidebar"] [role="radiogroup"] {gap: .2rem;}
section[data-testid="stSidebar"] [role="radiogroup"] label {width: 100%; padding: .6rem .8rem; border-radius: 10px; margin: 0; border: 1px solid transparent;}
section[data-testid="stSidebar"] [role="radiogroup"] label:hover {background: rgba(148, 163, 184, .08);}
section[data-testid="stSidebar"] [role="radiogroup"] label[data-selected="true"] {background: linear-gradient(90deg, rgba(34, 211, 238, .16), rgba(139, 92, 246, .10));
  border-color: rgba(34, 211, 238, .35);}
section[data-testid="stSidebar"] [role="radiogroup"] label[data-selected="true"] * {color: #fff; font-weight: 600;}
section[data-testid="stSidebar"] [role="radiogroup"] label[data-selected="true"] p::before {background: var(--cyan);}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child:not([data-testid]) {display: none;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] p {font-size: .95rem; display: flex; align-items: center;}
section[data-testid="stSidebar"] [data-testid="stRadioOption"] p::before {content: ""; width: 1.05rem; height: 1.05rem; margin-right: .7rem;
  background: currentColor; -webkit-mask: var(--icon) no-repeat center / contain; mask: var(--icon) no-repeat center / contain; flex: none;}
section[data-testid="stSidebar"] [role="radiogroup"] > div:nth-child(1) {--icon: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><rect x='3' y='3' width='7' height='7' rx='1.5'/><rect x='14' y='3' width='7' height='7' rx='1.5'/><rect x='3' y='14' width='7' height='7' rx='1.5'/><rect x='14' y='14' width='7' height='7' rx='1.5'/></svg>");}
section[data-testid="stSidebar"] [role="radiogroup"] > div:nth-child(2) {--icon: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M12 15V4M7.5 8.5 12 4l4.5 4.5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3'/></svg>");}
section[data-testid="stSidebar"] [role="radiogroup"] > div:nth-child(3) {--icon: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01'/></svg>");}
section[data-testid="stSidebar"] [role="radiogroup"] > div:nth-child(4) {--icon: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><circle cx='11' cy='11' r='7'/><path d='m20 20-3.5-3.5M8 11h6M11 8v6'/></svg>");}
section[data-testid="stSidebar"] .stButton button {background: rgba(148, 163, 184, .06);}
.side-status {display: flex; align-items: center; gap: .5rem; font-size: .82rem; margin: 1rem 0 .5rem 0; padding: .55rem .7rem;
  border: 1px solid var(--line); border-radius: 10px; background: rgba(52, 211, 153, .05);}
.side-status i {width: .5rem; height: .5rem; border-radius: 50%; background: var(--ok); box-shadow: 0 0 0 4px rgba(52, 211, 153, .18); display: inline-block;}
.brand {display: flex; align-items: center; gap: .65rem; margin: .2rem 0 .3rem 0;}
.brand svg {flex: none; filter: drop-shadow(0 0 10px rgba(34, 211, 238, .45));}
.brand b {color: #fff; font-size: 1.25rem; font-weight: 800; letter-spacing: -.02em;}
.brand-sub {color: #64748b !important; font-size: .8rem; margin: 0 0 1.4rem 0;}

/* Page header */
.rca-head {padding-bottom: 1rem; margin-bottom: 1.4rem; border-bottom: 1px solid var(--line);}
.rca-head .eyebrow, .eyebrow {font-family: var(--mono); font-size: .72rem; font-weight: 600; letter-spacing: .14em; text-transform: uppercase; color: var(--cyan);}
.rca-head h1 {font-size: 2.1rem; color: #fff; margin: .2rem 0 .25rem 0; padding: 0; letter-spacing: -.025em; font-weight: 800;}
.rca-head p {color: var(--muted); margin: 0; font-size: 1rem;}

/* Hero */
.hero {position: relative; overflow: hidden; display: flex; align-items: center; justify-content: space-between; gap: 2rem;
  background: linear-gradient(140deg, rgba(8, 47, 73, .65), rgba(30, 27, 75, .65)); border: 1px solid rgba(34, 211, 238, .22);
  border-radius: 22px; padding: 2.4rem 2.6rem; margin-bottom: 1.8rem; box-shadow: 0 30px 80px -40px rgba(34, 211, 238, .45);}
.hero::after {content: ""; position: absolute; inset: 0; pointer-events: none;
  background: radial-gradient(500px 220px at 80% 50%, rgba(34, 211, 238, .18), transparent 70%);}
.hero-text {max-width: 600px; position: relative; z-index: 1;}
.hero-eyebrow {font-family: var(--mono); font-size: .72rem; font-weight: 600; letter-spacing: .14em; text-transform: uppercase; color: var(--cyan);}
.hero h1 {color: #fff; font-size: 2.6rem; line-height: 1.08; letter-spacing: -.035em; margin: .6rem 0 .8rem 0; padding: 0; font-weight: 800;}
.hero h1 span {background: linear-gradient(90deg, #22d3ee, #a78bfa); -webkit-background-clip: text; background-clip: text; color: transparent;}
.hero p {color: #cbd5e1; font-size: 1.02rem; line-height: 1.6; margin: 0 0 1.1rem 0;}
.hero-tags {display: flex; flex-wrap: wrap; gap: .45rem;}
.hero-tags span {border: 1px solid rgba(148, 163, 184, .3); color: #e2e8f0; border-radius: 999px; padding: .22rem .75rem; font-size: .78rem;
  background: rgba(2, 6, 23, .35); font-family: var(--mono);}
.hero-art {width: 330px; flex: none; position: relative; z-index: 1;}
@media (max-width: 1000px) {.hero-art {display: none;} .hero {padding: 1.6rem;}}
.flowline {stroke-dasharray: 4 7;}
@media (prefers-reduced-motion: no-preference) {
  .flowline {animation: dash 1.4s linear infinite;}
  .floaty {animation: floaty 6s ease-in-out infinite;}
  .ring {animation: ring 2s ease-out infinite; transform-box: fill-box; transform-origin: center;}
  .blink {animation: pulse 1.6s ease-in-out infinite;}
}
@keyframes dash {to {stroke-dashoffset: -22;}}
@keyframes floaty {0%, 100% {transform: translateY(0);} 50% {transform: translateY(-6px);}}
@keyframes ring {0% {transform: scale(1); opacity: .8;} 100% {transform: scale(1.6); opacity: 0;}}

/* Incident map */
.map {background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 1rem 1.2rem .6rem; margin: .4rem 0 1.2rem 0;
  backdrop-filter: blur(8px);}
.map-head {display: flex; justify-content: space-between; align-items: baseline; gap: 1rem; flex-wrap: wrap;}
.map-legend {display: flex; gap: 1rem; font-size: .78rem; color: var(--muted);}
.map-legend i {display: inline-block; width: .55rem; height: .55rem; border-radius: 50%; margin-right: .35rem;}
.map svg {width: 100%; height: auto; display: block;}

/* Spotlight */
.spot-head {display: flex; align-items: baseline; justify-content: space-between; gap: 1rem;}
.spot-meta {color: var(--muted); font-size: .85rem; font-family: var(--mono);}

/* Pipeline flow */
.rca-flow {display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: .8rem; margin: .3rem 0 1.8rem 0;}
.rca-flow .step {padding: 1.1rem 1.1rem; position: relative; background: var(--card); border: 1px solid var(--line); border-radius: 16px;}
.rca-flow .step:not(:last-child)::after {content: "→"; position: absolute; right: -.75rem; top: 1.25rem; color: var(--cyan); font-size: .9rem; z-index: 1;}
.rca-flow .num {width: 1.9rem; height: 1.9rem; border-radius: 10px; background: var(--brand-soft); color: var(--cyan); border: 1px solid rgba(34, 211, 238, .3);
  font-family: var(--mono); font-weight: 600; font-size: .85rem; display: flex; align-items: center; justify-content: center; margin-bottom: .6rem;}
.rca-flow b {display: block; color: var(--ink); font-size: .95rem; margin-bottom: .2rem;}
.rca-flow span {color: var(--muted); font-size: .84rem; line-height: 1.45;}

/* Stat cards */
.rca-stats {display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: .9rem; margin: .3rem 0 1rem 0;}
.rca-stat {background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 1.1rem 1.2rem; position: relative; overflow: hidden;}
.rca-stat::before {content: ""; position: absolute; left: 0; top: 0; right: 0; height: 2px; background: linear-gradient(90deg, var(--cyan), var(--violet));}
.rca-stat small {color: var(--muted); font-size: .72rem; font-weight: 600; text-transform: uppercase; letter-spacing: .1em; font-family: var(--mono);}
.rca-stat div {font-size: 2.2rem; font-weight: 800; color: #fff; line-height: 1.15; margin-top: .25rem; text-shadow: 0 0 24px rgba(34, 211, 238, .35);}

/* Incident list */
.rca-list {background: var(--card); border: 1px solid var(--line); border-radius: 16px; overflow: hidden;}
.rca-row {display: flex; align-items: center; gap: 1rem; padding: .9rem 1.1rem; border-bottom: 1px solid var(--line);}
.rca-row:last-child {border-bottom: none;}
.rca-row .text {flex: 1; color: var(--ink); font-size: .93rem; line-height: 1.45;}
.rca-row .meta {display: flex; gap: .4rem; align-items: center; white-space: nowrap;}
.rca-row time {color: var(--muted); font-size: .78rem; min-width: 8.5rem; text-align: right; font-family: var(--mono);}
.pill {display: inline-block; font-size: .72rem; font-weight: 600; padding: .18rem .6rem; border-radius: 999px; border: 1px solid transparent;}
.pill.ok {background: var(--ok-soft); color: var(--ok); border-color: rgba(52, 211, 153, .3);}
.pill.bad {background: var(--bad-soft); color: var(--bad); border-color: rgba(251, 113, 133, .3);}
.pill.warn {background: var(--warn-soft); color: var(--warn); border-color: rgba(251, 191, 36, .3);}
.pill.layer, .pill.sev {background: rgba(148, 163, 184, .1); color: #cbd5e1; border-color: var(--line);}
.rca-empty {background: var(--card); border: 1px dashed var(--line-strong); border-radius: 16px; padding: 1.4rem; color: var(--muted); text-align: center;}

/* Root cause and fixes */
.rca-root {background: linear-gradient(160deg, rgba(251, 113, 133, .10), rgba(15, 23, 42, .75) 45%); border: 1px solid rgba(251, 113, 133, .35);
  border-radius: 18px; padding: 1.2rem 1.4rem; margin: .5rem 0 1.2rem 0; box-shadow: 0 20px 60px -40px rgba(251, 113, 133, .6);}
.rca-root small {color: var(--bad); font-weight: 700; text-transform: uppercase; letter-spacing: .12em; font-size: .7rem; font-family: var(--mono);}
.rca-root p {font-size: 1.15rem; margin: .4rem 0 0 0; color: #fff; line-height: 1.5; font-weight: 500;}
.rca-fixes {margin-top: 1.1rem; border-top: 1px solid var(--line); padding-top: .9rem;}
.rca-fixes small {color: var(--ok);}
.rca-fixes ol {margin: .5rem 0 0 0; padding-left: 1.2rem;} .rca-fixes li {margin-bottom: .65rem; color: var(--ink);}
.fix-kind {display: inline-block; font-size: .66rem; font-weight: 700; text-transform: uppercase; background: var(--brand-soft); font-family: var(--mono);
  color: var(--cyan); border: 1px solid rgba(34, 211, 238, .3); border-radius: 6px; padding: .05rem .45rem; margin-right: .4rem; letter-spacing: .05em;}
.fix-why {color: var(--muted); font-size: .86rem;}

/* Agent walkthrough */
.rca-walk {margin: .4rem 0 1.2rem 0;}
.rca-step {display: flex; gap: .9rem; position: relative; padding-bottom: .75rem;}
.rca-step:not(:last-child)::before {content: ""; position: absolute; left: .95rem; top: 2rem; bottom: 0; width: 2px;
  background: linear-gradient(var(--cyan), rgba(139, 92, 246, .3));}
.rca-dot {flex: 0 0 1.9rem; height: 1.9rem; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-family: var(--mono);
  font-weight: 600; font-size: .8rem; color: #04121a; background: var(--cyan); z-index: 1; box-shadow: 0 0 16px rgba(34, 211, 238, .55);}
.rca-dot.skipped {background: #334155; color: #94a3b8; box-shadow: none;} .rca-dot.failed {background: var(--bad); box-shadow: 0 0 16px rgba(251, 113, 133, .5);}
.rca-body {flex: 1; background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: .75rem 1rem;}
.rca-body b {color: var(--ink);} .rca-body .tag {font-size: .66rem; font-weight: 600; color: var(--muted); margin-left: .5rem;
  text-transform: uppercase; letter-spacing: .08em; font-family: var(--mono);}
.rca-body ul {margin: .35rem 0 0 0; padding-left: 1.1rem;} .rca-body li {color: var(--text); font-size: .9rem; margin-bottom: .15rem;}
[data-testid="stMetric"] {background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: .8rem 1rem;}
[data-testid="stMetricValue"] {color: #fff;}

/* Detail page */
.chips {display: flex; flex-wrap: wrap; gap: .5rem; margin: .2rem 0 1rem 0;}
.chip {background: var(--card); border: 1px solid var(--line); border-radius: 999px; padding: .25rem .8rem; font-size: .85rem; color: var(--muted);}
.chip b {color: var(--ink);}
.incident-head {background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 1.1rem 1.3rem; margin-bottom: .3rem;}
.incident-head .meta {display: flex; flex-wrap: wrap; gap: .5rem; align-items: center;}
.incident-head .when {color: var(--muted); font-size: .8rem; margin-left: .3rem; font-family: var(--mono);}
.incident-head h2 {font-size: 1.2rem; line-height: 1.45; margin: .6rem 0 .8rem 0; padding: 0; font-weight: 700; color: #fff;}
.layers {display: flex; flex-wrap: wrap; gap: .5rem;}
.layer-chip {display: inline-flex; align-items: center; gap: .4rem; border: 1px solid var(--line); border-radius: 8px; padding: .3rem .65rem;
  font-size: .82rem; font-weight: 600; color: var(--ink); background: rgba(2, 6, 23, .4);}
.layer-chip em {font-style: normal; font-weight: 400; color: var(--muted);}
.layer-chip i {width: .5rem; height: .5rem; border-radius: 50%; background: #475569;}
.layer-chip.available i {background: var(--ok); box-shadow: 0 0 8px var(--ok);}
.rca-grid {display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: 1rem; margin: .2rem 0 1rem 0;}
@media (max-width: 900px) {.rca-grid {grid-template-columns: 1fr;}}
.rca-grid .stack {display: flex; flex-direction: column; gap: 1rem;}
.rca-panel {background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: .95rem 1.1rem;}
.rca-panel small {color: var(--muted); font-weight: 700; text-transform: uppercase; letter-spacing: .1em; font-size: .68rem; font-family: var(--mono);}
.rca-panel ul {margin: .4rem 0 0 0; padding-left: 1.1rem;} .rca-panel li {font-size: .9rem; color: var(--text); margin-bottom: .3rem;}
.rca-panel p {font-size: .88rem; color: var(--text); margin: .4rem 0 0 0; line-height: 1.55;}
.rca-panel.unsure {background: rgba(251, 191, 36, .06); border-color: rgba(251, 191, 36, .3);} .rca-panel.unsure small {color: var(--warn);}
.rca-panel.chain ol {list-style: none; padding: 0; margin: .6rem 0 0 0;}
.rca-panel.chain li {display: flex; gap: .7rem; position: relative; padding-bottom: .85rem; font-size: .9rem; color: var(--ink);}
.rca-panel.chain li span {flex: 0 0 1.5rem; height: 1.5rem; border-radius: 50%; background: var(--brand-soft); color: var(--cyan); border: 1px solid rgba(34, 211, 238, .35);
  font-size: .72rem; font-weight: 700; display: flex; align-items: center; justify-content: center; z-index: 1; font-family: var(--mono);}
.rca-panel.chain li:not(:last-child)::before {content: ""; position: absolute; left: .72rem; top: 1.5rem; bottom: 0; width: 2px; background: rgba(34, 211, 238, .25);}
.rca-timeline {list-style: none; padding: 0; margin: .2rem 0 1rem 0; background: var(--card); border: 1px solid var(--line); border-radius: 16px; overflow: hidden;}
.rca-timeline li {display: flex; gap: 1rem; padding: .65rem 1.1rem; border-bottom: 1px solid var(--line); font-size: .9rem;}
.rca-timeline li:last-child {border-bottom: none;}
.rca-timeline time {font-family: var(--mono); color: var(--cyan); font-size: .8rem; flex: 0 0 4.5rem; padding-top: .1rem;}
.rca-timeline span {color: var(--ink);}
</style>
"""
BRAND = """
<div class="brand"><svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true">
<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#06b6d4"/><stop offset="1" stop-color="#8b5cf6"/></linearGradient></defs>
<rect width="32" height="32" rx="9" fill="url(#bg)"/>
<path d="M10.5 21.5h11a4 4 0 0 0 .6-7.95A5.5 5.5 0 0 0 11.6 12.4 4.6 4.6 0 0 0 10.5 21.5z" fill="none" stroke="#fff" stroke-width="1.8" stroke-linejoin="round"/>
<circle cx="16" cy="17" r="1.6" fill="#fff"/></svg><b>CloudRCA</b></div>
<p class="brand-sub">Cross-layer root cause analysis</p>
"""
HERO = """
<div class="hero"><div class="hero-text">
<span class="hero-eyebrow">● Cloud incident intelligence</span>
<h1>Find out <span>why your cloud app broke.</span></h1>
<p>CloudRCA pulls logs and metrics from your app, database and servers, lets AI agents inspect each layer, links the clues in time,
and names the root cause and the fix. Every claim points to a real log line.</p>
<div class="hero-tags"><span>ECS Fargate</span><span>SQS</span><span>RDS</span><span>CloudWatch</span><span>LLM agents</span></div>
</div>
<svg class="hero-art" viewBox="0 0 330 230" aria-hidden="true">
<defs>
<linearGradient id="cl" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#22d3ee"/><stop offset="1" stop-color="#a78bfa"/></linearGradient>
<radialGradient id="glow"><stop offset="0" stop-color="#22d3ee" stop-opacity=".35"/><stop offset="1" stop-color="#22d3ee" stop-opacity="0"/></radialGradient>
</defs>
<circle cx="165" cy="92" r="95" fill="url(#glow)"/>
<g class="floaty">
<path d="M108 128h118a30 30 0 0 0 4-59.7A42 42 0 0 0 150 55a34 34 0 0 0-42 73z" fill="rgba(8,20,40,.85)" stroke="url(#cl)" stroke-width="2.5"/>
<text x="166" y="104" text-anchor="middle" font-family="JetBrains Mono, monospace" font-size="13" fill="#e2e8f0">RCA</text>
</g>
<g stroke="url(#cl)" stroke-width="1.6" fill="none">
<path class="flowline" d="M60 200 C80 170 110 150 130 128"/><path class="flowline" d="M165 205 L165 130"/><path class="flowline" d="M270 200 C250 170 220 150 205 128"/>
</g>
<g font-family="JetBrains Mono, monospace" font-size="10" text-anchor="middle">
<rect x="22" y="196" width="76" height="26" rx="7" fill="#0b1324" stroke="#334155"/><text x="60" y="213" fill="#cbd5e1">app logs</text>
<rect x="127" y="196" width="76" height="26" rx="7" fill="#0b1324" stroke="#334155"/><text x="165" y="213" fill="#cbd5e1">database</text>
<rect x="232" y="196" width="76" height="26" rx="7" fill="#0b1324" stroke="#334155"/><text x="270" y="213" fill="#cbd5e1">VM metrics</text>
</g>
<circle r="3.5" fill="#22d3ee"><animateMotion dur="2.2s" repeatCount="indefinite" path="M60 200 C80 170 110 150 130 128"/></circle>
<circle r="3.5" fill="#a78bfa"><animateMotion dur="1.8s" repeatCount="indefinite" path="M165 205 L165 130"/></circle>
<circle r="3.5" fill="#22d3ee"><animateMotion dur="2.6s" repeatCount="indefinite" path="M270 200 C250 170 220 150 205 128"/></circle>
<circle cx="245" cy="40" r="5" fill="#fb7185"/><circle class="ring" cx="245" cy="40" r="5" fill="none" stroke="#fb7185" stroke-width="2"/>
<text x="256" y="44" font-family="JetBrains Mono, monospace" font-size="10" fill="#fda4af">root cause</text>
</svg></div>
"""
SUBTITLES = {
    "Overview": "Find why a cloud app failed: logs and metrics in, an evidence-backed root cause and fixes out.",
    "Analyze": "Upload logs and metrics, then let the agents find the root cause.",
    "Incidents": "Every incident CloudRCA has grouped, with filters.",
    "Evidence": "The RCA report, findings and the exact events behind them.",
}


def render() -> None:
    st.set_page_config(page_title="CloudRCA", page_icon="🔎", layout="wide")
    st.markdown(STYLE, unsafe_allow_html=True)
    settings = DashboardSettings.from_environment()

    with st.sidebar:
        st.markdown(BRAND, unsafe_allow_html=True)
        page = st.radio("Navigate", ("Overview", "Analyze", "Incidents", "Evidence"), label_visibility="collapsed", key="nav")
        where = "AWS backend (Sydney)" if "amazonaws.com" in settings.backend_url else "Local backend"
        st.markdown(f'<div class="side-status"><i></i>{where}</div>', unsafe_allow_html=True)
        if st.button("Check backend connection", use_container_width=True):
            try:
                status = BackendClient(settings).health().get("status", "unknown")
            except BackendClientError as error:
                st.error(str(error))
            else:
                st.success(f"Backend status: {display_label(str(status))}")
        st.caption("All times are UTC.")

    if page == "Overview":
        st.markdown(HERO, unsafe_allow_html=True)
    else:
        st.markdown(
            f'<div class="rca-head"><div class="eyebrow">CloudRCA</div><h1>{page}</h1><p>{SUBTITLES[page]}</p></div>',
            unsafe_allow_html=True,
        )
    if page == "Overview":
        render_overview(settings)
    elif page == "Analyze":
        render_analysis(settings)
    elif page == "Incidents":
        render_incidents(settings)
    else:
        render_detail(settings)


def client(settings: DashboardSettings) -> BackendClient:
    return BackendClient(settings)


OUTCOME_PILL = {"rca_reported": "ok", "no_anomaly_detected": "ok", "insufficient_evidence": "warn"}
FRIENDLY = {
    "rca_reported": "Root cause found", "rca_failed": "Analysis failed", "insufficient_evidence": "Not enough evidence",
    "no_anomaly_detected": "No problem found", "not_analyzed": "Not analyzed", "vm_guest_os": "VM", "host_hypervisor": "Hypervisor",
    "database": "Database", "application": "Application", "cross_layer": "Cross-layer",
}


def friendly(value: str) -> str:
    return FRIENDLY.get(value, display_label(value))


def short_time(value: object) -> str:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%d %b %Y, %H:%M")
    except ValueError:
        return ""


def incident_rows(items: list[Artifact]) -> str:
    rows = []
    for item in items:
        outcome = str(item.payload.get("analysis_outcome", "unknown"))
        layer = str(item.payload.get("layer") or "unknown")
        rows.append(
            f'<div class="rca-row"><div class="text">{html.escape(incident_summary(item.payload))}</div>'
            f'<div class="meta"><span class="pill {OUTCOME_PILL.get(outcome, "bad")}">{html.escape(friendly(outcome))}</span>'
            f'<span class="pill layer">{html.escape(friendly(layer))}</span></div>'
            f'<time>{short_time(item.payload.get("timestamp"))}</time></div>'
        )
    return f'<div class="rca-list">{"".join(rows)}</div>'


def render_overview(settings: DashboardSettings) -> None:
    flow = "".join(
        f'<div class="step"><div class="num">{number}</div><b>{name}</b><span>{text}</span></div>'
        for number, (name, text) in enumerate(PIPELINE_STEPS, 1)
    )
    try:
        page: Page | None = client(settings).list_incidents({})
    except BackendClientError:
        page = None
    job = st.session_state.get("job")
    if isinstance(job, Job):
        st.info(f"Latest analysis: {display_label(job.status.value)}. Open Analyze to see its results.")
    elif page is None or not page.items:
        st.info("No analysis is selected. Upload data to begin a local RCA run.")
    if page is not None:
        render_spotlight(settings)
    st.subheader("How it works")
    st.markdown(f'<div class="rca-flow">{flow}</div>', unsafe_allow_html=True)
    st.subheader("Recent incidents")
    if page is None:
        st.caption("The backend is not reachable, so recent incidents cannot be shown.")
        return
    reported = sum(item.payload.get("analysis_outcome") == "rca_reported" for item in page.items)
    layers = {str(item.payload.get("layer")) for item in page.items if item.payload.get("layer")}
    stats = (("Incidents", page.total), ("Root cause found", reported), ("Layers involved", len(layers)))
    st.markdown(
        '<div class="rca-stats">' + "".join(f'<div class="rca-stat"><small>{label}</small><div>{value}</div></div>' for label, value in stats) + "</div>",
        unsafe_allow_html=True,
    )
    if page.items:
        st.markdown(incident_rows(list(page.items[:10])), unsafe_allow_html=True)
    else:
        st.markdown('<div class="rca-empty">No incidents yet. Open <b>Analyze</b> and try the sample incident.</div>', unsafe_allow_html=True)


MAP_LAYERS = (
    ("application", "Application", "app & API", "M-9 -6h18v12h-18z M-9 -2h18"),
    ("database", "Database", "queries & pool", "M-8 -6a8 3 0 1 0 16 0a8 3 0 1 0 -16 0 M-8 -6v12a8 3 0 0 0 16 0v-12 M-8 0a8 3 0 0 0 16 0"),
    ("vm_guest_os", "VM", "CPU, memory, disk", "M-9 -7h18v11h-18z M-4 8h8 M0 4v4"),
    ("host_hypervisor", "Host", "hypervisor", "M-9 -7h18v5h-18z M-9 2h18v5h-18z M-5 -4.5h.01 M-5 4.5h.01"),
)


def incident_map(incident: dict[str, object], report: dict[str, object] | None) -> str:
    """The incident's stack as a diagram: root-cause layer in red, other affected layers in amber."""
    affected = incident.get("affected_layers", incident.get("layer"))
    affected_set = set(affected) if isinstance(affected, list) else {affected} if isinstance(affected, str) else set()
    root = str(report.get("root_cause_layer")) if report else ""
    nodes, links = [], []
    for index, (layer, name, detail, icon) in enumerate(MAP_LAYERS):
        x = 95 + index * 190
        state = "root" if layer == root else "hit" if layer in affected_set else "idle"
        color = {"root": "#fb7185", "hit": "#fbbf24", "idle": "#475569"}[state]
        label = {"root": "ROOT CAUSE", "hit": "AFFECTED", "idle": "NO DATA"}[state]
        ring = f'<circle class="ring" cx="{x}" cy="70" r="34" fill="none" stroke="{color}" stroke-width="2"/>' if state == "root" else ""
        glow = f' style="filter: drop-shadow(0 0 12px {color})"' if state != "idle" else ""
        nodes.append(
            f'{ring}<circle cx="{x}" cy="70" r="34" fill="#0b1324" stroke="{color}" stroke-width="2.5"{glow}/>'
            f'<g transform="translate({x} 70) scale(1.5)" fill="none" stroke="{color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="{icon}"/></g>'
            f'<text x="{x}" y="132" text-anchor="middle" fill="#f1f5f9" font-size="14" font-weight="700">{name}</text>'
            f'<text x="{x}" y="150" text-anchor="middle" fill="#8b9ab3" font-size="11">{detail}</text>'
            f'<text x="{x}" y="22" text-anchor="middle" fill="{color}" font-size="10" font-family="JetBrains Mono, monospace" letter-spacing="1.5">{label}</text>'
        )
        if index:
            active = state != "idle" and MAP_LAYERS[index - 1][0] in affected_set | {root}
            links.append(
                f'<line x1="{x - 156}" y1="70" x2="{x - 34}" y2="70" stroke="{"#22d3ee" if active else "#334155"}" stroke-width="2"'
                f'{" class=\"flowline\"" if active else ""}/>'
            )
    legend = ('<div class="map-legend"><span><i style="background:#fb7185"></i>root cause</span>'
              '<span><i style="background:#fbbf24"></i>affected</span><span><i style="background:#475569"></i>no data</span></div>')
    return (
        f'<div class="map"><div class="map-head"><span class="eyebrow">Incident map</span>{legend}</div>'
        f'<svg viewBox="0 0 760 165" role="img" aria-label="Stack diagram: root cause layer {html.escape(root or "unknown")}">'
        f'{"".join(links)}{"".join(nodes)}</svg></div>'
    )


def all_incidents(settings: DashboardSettings, page_size: int = 50) -> list[Artifact]:
    """Every incident across all pages, so the newest one is never hidden behind pagination."""
    items: list[Artifact] = []
    while True:
        page = client(settings).list_incidents({}, offset=len(items), limit=page_size)
        items.extend(page.items)
        if not page.items or len(items) >= page.total:
            return items


def render_spotlight(settings: DashboardSettings) -> None:
    try:
        items = all_incidents(settings)
    except BackendClientError:
        return
    reported = sorted(
        (item for item in items if item.payload.get("analysis_outcome") == "rca_reported"),
        key=lambda item: str(item.payload.get("timestamp", "")), reverse=True,
    )
    if not reported:
        return
    latest = reported[0]
    try:
        report = incident_evidence(latest, client(settings).job_artifacts(latest.job_id)).report
    except BackendClientError:
        return
    if report is None:
        return
    st.markdown(
        f'<div class="spot-head"><h3>Latest root cause</h3><span class="spot-meta">{short_time(latest.payload.get("timestamp"))} UTC</span></div>',
        unsafe_allow_html=True,
    )
    st.markdown(incident_map(latest.payload, report.payload), unsafe_allow_html=True)
    render_root_cause(report.payload)
    st.button("Open the full analysis →", key="spotlight-open", on_click=open_incident, args=(latest.artifact_id,), type="primary")


def upload(settings: DashboardSettings, filename: str, content: bytes, content_type: str) -> None:
    with st.spinner("Validating dataset…"):
        try:
            st.session_state["dataset"] = client(settings).upload_dataset(filename, content, content_type)
            st.session_state.pop("job", None)
        except BackendClientError as error:
            st.error(str(error))


def render_analysis(settings: DashboardSettings) -> None:
    own, sample = st.columns([3, 2], gap="medium")
    with own.container(border=True):
        st.markdown('<div class="option-title">Analyze your own logs</div><div class="option-text">A JSON or JSONL file of logs and '
                    'metrics, for example the incident.jsonl the Splitwise collector writes.</div>', unsafe_allow_html=True)
        uploaded = st.file_uploader("Dataset", type=("json", "jsonl"), help="Upload a JSON or JSONL local log dataset.", label_visibility="collapsed")
        if uploaded is not None and st.button("Upload and validate", type="primary"):
            upload(settings, uploaded.name, uploaded.getvalue(), uploaded.type or "application/octet-stream")
    if SAMPLE_DATASET.exists():
        with sample.container(border=True):
            st.markdown('<div class="option-title">Try the sample incident</div><div class="option-text">A small made-up incident: a Redis '
                        'database slowed down because its VM ran out of CPU. Good for a quick demo.</div>', unsafe_allow_html=True)
            if st.button("Load the sample", use_container_width=True):
                upload(settings, SAMPLE_DATASET.name, SAMPLE_DATASET.read_bytes(), "application/json")

    dataset = st.session_state.get("dataset")
    if isinstance(dataset, Dataset):
        st.success(f"Validated {dataset.filename}")
        facts = {"Records": dataset.validation.get("record_count"), "Format": dataset.validation.get("format"),
                 "Size": f"{int(str(dataset.validation.get('size_bytes') or 0)) / 1024:.1f} KB"}
        st.markdown(
            '<div class="chips">' + "".join(f'<span class="chip"><b>{html.escape(str(value))}</b> {label}</span>'
                                              for label, value in facts.items() if value is not None) + "</div>",
            unsafe_allow_html=True,
        )
        if st.button("Start analysis", type="primary"):
            try:
                st.session_state["job"] = client(settings).start_analysis(dataset.dataset_id)
            except BackendClientError as error:
                st.error(str(error))
    else:
        st.info("Upload a dataset to view validation feedback and begin analysis.")

    job = st.session_state.get("job")
    if isinstance(job, Job):
        render_job(settings, job)


def render_job(settings: DashboardSettings, job: Job) -> None:
    status = job.status.value
    st.subheader("Analysis progress")
    state = "running" if status in {"queued", "running"} else "error" if status == "failed" else "complete"
    st.status(f"Status: {display_label(status)}", state=state)
    st.caption(f"Job: {job.job_id}")
    refresh, cancel, retry = st.columns(3)
    if refresh.button("Refresh", use_container_width=True):
        try:
            st.session_state["job"] = client(settings).get_job(job.job_id)
            st.rerun()
        except BackendClientError as error:
            st.error(str(error))
    if status in {"queued", "running"} and cancel.button("Cancel", use_container_width=True):
        try:
            st.session_state["job"] = client(settings).cancel_job(job.job_id)
            st.rerun()
        except BackendClientError as error:
            st.error(str(error))
    if status in {"failed", "cancelled"} and retry.button("Retry", use_container_width=True):
        try:
            st.session_state["job"] = client(settings).retry_job(job.job_id)
            st.rerun()
        except BackendClientError as error:
            st.error(str(error))
    if status == "partial":
        st.warning("Analysis completed partially. Available incidents remain safe to inspect.")
        if job.error:
            st.caption(job.error)
    elif status == "failed":
        st.error(job.error or "Analysis failed.")
    if status in {"completed", "partial", "failed"}:
        render_job_results(settings, job)
    elif st.toggle("Refresh automatically", value=True):
        st.markdown('<p class="pulse" style="color:#22d3ee;font-weight:600;margin:.2rem 0">The agents are working. This page '
                    'checks again every 5 seconds; a run usually takes 3 to 10 minutes.</p>', unsafe_allow_html=True)
        time.sleep(5)
        try:
            st.session_state["job"] = client(settings).get_job(job.job_id)
        except BackendClientError as error:
            st.error(str(error))
            return
        st.rerun()


def render_job_results(settings: DashboardSettings, job: Job) -> None:
    try:
        artifacts = client(settings).job_artifacts(job.job_id)
    except BackendClientError as error:
        st.error(str(error))
        return
    summary = job_run_summary(artifacts)
    normalization = summary.get("normalization")
    if isinstance(normalization, dict):
        accepted, rejected, duplicates = st.columns(3)
        accepted.metric("Events analyzed", normalization.get("accepted", 0))
        rejected.metric("Records rejected", normalization.get("rejected", 0))
        duplicates.metric("Duplicates skipped", normalization.get("duplicates", 0))
    for report in (item for item in artifacts if item.kind.value == "report"):
        render_root_cause(report.payload)
    incidents = [item for item in artifacts if item.kind.value == "incident"]
    st.subheader("Incidents from this analysis")
    if not incidents:
        st.info("This analysis produced no incidents.")
        return
    st.dataframe(
        [
            {
                "summary": incident_summary(item.payload),
                "outcome": display_label(str(item.payload.get("analysis_outcome", "unknown"))),
                "severity": item.payload.get("severity"),
                "layer": item.payload.get("layer"),
                "start (UTC)": item.payload.get("timestamp"),
            }
            for item in incidents
        ],
        use_container_width=True,
        hide_index=True,
    )
    st.subheader("How the agents worked it out")
    ordered = sorted(incidents, key=lambda item: item.payload.get("analysis_outcome") != "rca_reported")
    chosen = ordered[0]
    if len(ordered) > 1:
        labels = [incident_summary(item.payload)[:90] for item in ordered]
        chosen = ordered[labels.index(st.selectbox("Incident to walk through", labels))]
    render_walkthrough(chosen, artifacts)
    for item in incidents:
        st.button(f"Open: {incident_summary(item.payload)[:80]}", key=f"job-{item.artifact_id}", on_click=open_incident, args=(item.artifact_id,))


def open_incident(artifact_id: str) -> None:
    st.session_state["selected_incident_id"] = artifact_id
    st.session_state["nav"] = "Evidence"


SEVERITIES = ("", "critical", "error", "warning", "high", "medium", "low", "info", "debug", "unknown")
EVENT_ID = re.compile(r"\(?\bevent-[0-9a-f]{12,}\b\)?")


def tidy(text: str) -> str:
    """Drop long event hashes from model prose; the evidence list below keeps every ID."""
    return re.sub(r"\s{2,}", " ", EVENT_ID.sub("", text)).replace(" ,", ",").replace(" .", ".").strip()


def render_incidents(settings: DashboardSettings) -> None:
    severity, status, layer, sort = st.columns(4)
    filters = {
        "severity": severity.selectbox("Severity", SEVERITIES, format_func=lambda v: display_label(v) if v else "Any"),
        "status": status.selectbox("Status", ("", "open", "investigating", "resolved"), format_func=lambda v: display_label(v) if v else "Any"),
        "layer": layer.selectbox(
            "Layer", ("", "application", "database", "vm_guest_os", "host_hypervisor"), format_func=lambda v: friendly(v) if v else "Any"
        ),
    }
    sort_key = sort.selectbox("Sort by", ("timestamp", "severity", "summary"), format_func=lambda v: "Newest first" if v == "timestamp" else display_label(v))
    offset = int(st.session_state.get("incident_offset", 0))
    try:
        with st.spinner("Loading incidents…"):
            page = client(settings).list_incidents(filters, offset=offset)
    except BackendClientError as error:
        st.error(str(error))
        return
    if not isinstance(page, Page) or not page.items:
        st.info("No incidents match the selected filters.")
        return
    incidents = sorted(page.items, key=lambda item: str(item.payload.get(sort_key, "")), reverse=sort_key == "timestamp")
    st.caption(f"{page.total} incident{'s' if page.total != 1 else ''}")
    for item in incidents:
        text, action = st.columns([12, 2], vertical_alignment="center")
        text.markdown(incident_rows([item]), unsafe_allow_html=True)
        action.button("Open →", key=item.artifact_id, on_click=open_incident, args=(item.artifact_id,), use_container_width=True)
    if page.total > 20:
        previous, next_page = st.columns(2)
        if previous.button("Previous", disabled=offset == 0, use_container_width=True):
            st.session_state["incident_offset"] = max(0, offset - 20)
            st.rerun()
        if next_page.button("Next", disabled=offset + 20 >= page.total, use_container_width=True):
            st.session_state["incident_offset"] = offset + 20
            st.rerun()


def pick_incident(settings: DashboardSettings) -> str | None:
    """Default to the chosen incident, else the newest one with a root cause, and let the viewer switch."""
    try:
        found = all_incidents(settings)
    except BackendClientError:
        st.info("The backend is not reachable, so no incident can be shown. Check the connection in the sidebar.")
        return None
    items = sorted(found, key=lambda item: str(item.payload.get("timestamp", "")), reverse=True)
    if not items:
        st.markdown('<div class="rca-empty">No incidents yet. Open <b>Analyze</b> and try the sample incident.</div>', unsafe_allow_html=True)
        return None
    ids = [item.artifact_id for item in items]
    chosen = st.session_state.get("selected_incident_id")
    if chosen not in ids:
        reported = [item.artifact_id for item in items if item.payload.get("analysis_outcome") == "rca_reported"]
        chosen = reported[0] if reported else ids[0]
    labels = {
        item.artifact_id: f"{short_time(item.payload.get('timestamp'))} · {friendly(str(item.payload.get('analysis_outcome', 'unknown')))} · {incident_summary(item.payload)[:90]}"
        for item in items
    }
    if isinstance(st.session_state.get("selected_incident_id"), str) and st.session_state["selected_incident_id"] not in ids:
        ids.insert(0, st.session_state["selected_incident_id"])
        labels[ids[0]] = "Selected incident"
        chosen = ids[0]
    picked = st.selectbox("Incident", ids, index=ids.index(chosen), format_func=lambda value: labels.get(value, value))
    st.session_state["selected_incident_id"] = picked
    return str(picked)


def render_detail(settings: DashboardSettings) -> None:
    incident_id = pick_incident(settings)
    if incident_id is None:
        return
    try:
        incident = client(settings).incident(incident_id)
        job_artifacts = client(settings).job_artifacts(incident.job_id)
        scoped = incident_evidence(incident, job_artifacts)
    except BackendClientError as error:
        st.error(str(error))
        return
    payload = incident.payload
    outcome = str(payload.get("analysis_outcome", "unknown"))
    window = payload.get("time_window") if isinstance(payload.get("time_window"), dict) else {}
    components = [str(item.get("component_id")) for item in payload.get("affected_components", []) if isinstance(item, dict)] if isinstance(payload.get("affected_components"), list) else []
    title = f"Incident on {', '.join(dict.fromkeys(components[:3]))}" if components and scoped.report else incident_summary(payload)
    layers = "".join(
        f'<span class="layer-chip {layer_state(payload, identifier)}"><i></i>{name}<em>{html.escape(display_label(layer_state(payload, identifier)))}</em></span>'
        for name, identifier in LAYERS
    )
    st.markdown(
        f'<div class="incident-head"><div class="meta"><span class="pill {OUTCOME_PILL.get(outcome, "bad")}">{html.escape(friendly(outcome))}</span>'
        f'<span class="pill sev">{html.escape(display_label(str(payload.get("severity", "unknown"))))}</span>'
        f'<span class="when">{short_time(window.get("start"))} → {short_time(window.get("end"))} UTC</span></div>'
        f'<h2>{html.escape(title)}</h2><div class="layers">{layers}</div></div>',
        unsafe_allow_html=True,
    )
    st.caption(f"Incident ID: {incident.artifact_id} · Analysis job: {incident.job_id}")
    st.markdown(incident_map(payload, scoped.report.payload if scoped.report else None), unsafe_allow_html=True)
    reported = render_report(settings, payload, scoped.report)
    uncertainty = payload.get("uncertainty")
    if not reported and isinstance(uncertainty, str) and uncertainty:
        st.warning(uncertainty)
    st.subheader("How the agents worked it out")
    render_walkthrough(incident, job_artifacts)
    render_timeline(payload)
    st.subheader("Findings")
    st.caption("What each specialist agent reported, in full.")
    if not scoped.findings:
        st.info("No specialist findings were persisted for this incident.")
    for finding in scoped.findings:
        with st.expander(incident_summary(finding.payload)):
            st.json(finding.payload, expanded=False)
    st.subheader("Evidence and provenance")
    st.caption("The exact log lines and metrics the analysis cites, with where each one came from.")
    if not scoped.events:
        st.info("No persisted evidence is available for this incident.")
    for event in sorted(scoped.events, key=lambda item: str(item.payload.get("timestamp", ""))):
        event_payload = event.payload
        label = f"{short_time(event_payload.get('timestamp'))} · {friendly(str(event_payload.get('layer', '')))} · {str(event_payload.get('message', event_payload.get('event_id', '')))[:110]}"
        with st.expander(label):
            st.caption(str(event_payload.get("event_id", event.artifact_id)))
            st.json(event_payload, expanded=False)


def card_list(title: str, items: list[str]) -> str:
    rows = "".join(f"<li>{html.escape(item)}</li>" for item in items)
    return f'<div class="rca-panel"><small>{title}</small><ul>{rows}</ul></div>'


def render_report(settings: DashboardSettings, incident: dict[str, object], persisted: Artifact | None = None) -> bool:
    report_id = persisted.artifact_id if persisted else incident.get("report_id")
    if not isinstance(report_id, str):
        st.info("No RCA report was generated for this incident; see the analysis outcome above.")
        return False
    try:
        report = persisted.payload if persisted else client(settings).report(report_id).payload
    except BackendClientError as error:
        st.error(str(error))
        return False
    st.subheader("RCA report")
    render_root_cause(report)
    confidence = report.get("confidence")
    if isinstance(confidence, dict):
        st.caption(f"Model confidence: {confidence.get('level', 'unknown')} ({confidence.get('score', 'n/a')})")
    elif confidence is not None:
        st.caption(f"Model confidence: {confidence}")
    chain = [item for item in report.get("causal_chain", []) if isinstance(item, dict)] if isinstance(report.get("causal_chain"), list) else []
    alternatives = [item for item in report.get("alternative_hypotheses", []) if isinstance(item, dict)] if isinstance(report.get("alternative_hypotheses"), list) else []
    panels = []
    if chain:
        steps = "".join(f'<li><span>{index}</span>{html.escape(tidy(str(item.get("summary", ""))))}</li>' for index, item in enumerate(chain, 1))
        panels.append(f'<div class="rca-panel chain"><small>How it happened</small><ol>{steps}</ol></div>')
    side = []
    if alternatives:
        side.append(card_list("Ruled less likely", [f"{tidy(str(item.get('summary', '')))} ({_level(item.get('confidence'))})" for item in alternatives]))
    if isinstance(report.get("uncertainty"), str):
        side.append(f'<div class="rca-panel unsure"><small>What it could not check</small><p>{html.escape(tidy(str(report["uncertainty"])))}</p></div>')
    if side:
        panels.append(f'<div class="stack">{"".join(side)}</div>')
    if panels:
        st.markdown(f'<div class="rca-grid">{"".join(panels)}</div>', unsafe_allow_html=True)
    exported = json.dumps(report, indent=2, sort_keys=True, default=str)
    rendered = report.get("markdown")
    root = report.get("probable_root_cause")
    markdown = rendered if isinstance(rendered, str) else f"# RCA report\n\n## Probable root cause (hypothesis)\n\n{root or 'Not available'}\n\n## Evidence\n\n{exported}\n"
    json_button, md_button, _ = st.columns([2, 2, 5])
    json_button.download_button("Download JSON", exported, file_name=f"{report_id}.json", mime="application/json", use_container_width=True)
    md_button.download_button("Download Markdown", markdown, file_name=f"{report_id}.md", mime="text/markdown", use_container_width=True)
    return True


def _level(value: object) -> str:
    return str(value.get("level", "n/a")) if isinstance(value, dict) else "n/a"


def render_walkthrough(incident: Artifact, job_artifacts: list[Artifact]) -> None:
    st.caption("Built only from what this run saved: each step shows what that part of the pipeline actually did.")
    tags = {"done": "done", "skipped": "skipped", "failed": "failed"}
    html_steps = []
    for number, step in enumerate(agent_walkthrough(incident, job_artifacts), 1):
        items = "".join(f"<li>{html.escape(line)}</li>" for line in step.lines)
        html_steps.append(
            f'<div class="rca-step"><div class="rca-dot {step.status}">{number}</div><div class="rca-body">'
            f'<b>{html.escape(step.title)}</b><span class="tag">{tags.get(step.status, step.status)}</span><ul>{items}</ul></div></div>'
        )
    st.markdown(f'<div class="rca-walk">{"".join(html_steps)}</div>', unsafe_allow_html=True)


def render_root_cause(report: dict[str, object]) -> None:
    root = report.get("probable_root_cause")
    if not isinstance(root, str):
        return
    confidence = report.get("confidence")
    level = confidence.get("level") if isinstance(confidence, dict) else confidence
    note = f" (hypothesis) · confidence {html.escape(str(level))}" if level is not None else " (hypothesis)"
    fixes = [item for item in report.get("remediations", []) if isinstance(item, dict)] if isinstance(report.get("remediations"), list) else []
    rows = "".join(
        f'<li><span class="fix-kind">{html.escape(str(item.get("kind", "")))}</span> {html.escape(tidy(str(item.get("action", ""))))}'
        f'<br><span class="fix-why">{html.escape(tidy(str(item.get("rationale", ""))))}</span></li>'
        for item in fixes
    )
    fixes_html = f'<div class="rca-fixes"><small>Suggested fixes</small><ol>{rows}</ol></div>' if rows else ""
    st.markdown(
        f'<div class="rca-root"><small>Probable root cause{note}</small><p>{html.escape(root)}</p>{fixes_html}</div>',
        unsafe_allow_html=True,
    )


def render_timeline(payload: dict[str, object]) -> None:
    timeline = [item for item in payload.get("timeline", []) if isinstance(item, dict)] if isinstance(payload.get("timeline"), list) else []
    st.subheader("Timeline")
    if not timeline:
        st.info("No canonical timeline is persisted for this incident.")
        return
    ordered = sorted(timeline, key=lambda item: str(item.get("timestamp", "")))
    rows = "".join(
        f'<li><time>{html.escape(str(item.get("timestamp", ""))[11:19])}</time><span>{html.escape(tidy(str(item.get("summary", ""))))}</span></li>'
        for item in ordered
    )
    st.markdown(f'<ol class="rca-timeline">{rows}</ol>', unsafe_allow_html=True)


render()
