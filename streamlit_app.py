"""Local Streamlit entry point for the CloudRCA incident dashboard."""

from __future__ import annotations

import html
import json
import time
from pathlib import Path

import plotly.graph_objects as go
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
    outcome_tone,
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
.block-container {padding-top: 2rem; max-width: 1200px;}
.rca-hero {padding: 1.1rem 1.4rem; border-radius: 12px; background: linear-gradient(120deg, #1e3a8a, #2563eb);
  color: #fff; margin-bottom: 1.2rem;}
.rca-hero h1 {color: #fff; font-size: 1.6rem; margin: 0; padding: 0;}
.rca-hero p {color: #dbeafe; margin: .25rem 0 0 0;}
.rca-steps {display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: .75rem; margin-bottom: 1rem;}
.rca-card {background: #fff; border: 1px solid #e5e7eb; border-radius: 10px; padding: .9rem 1rem; height: 100%;}
.rca-card b {display: block; color: #1e3a8a; margin-bottom: .25rem;}
.rca-card span {color: #4b5563; font-size: .88rem;}
.rca-root {background: #fff; border-left: 5px solid #2563eb; border-radius: 8px; padding: 1rem 1.2rem; margin: .5rem 0 1rem 0;}
.rca-root small {color: #6b7280; text-transform: uppercase; letter-spacing: .04em;}
.rca-fixes {margin-top: .8rem; border-top: 1px solid #e5e7eb; padding-top: .6rem;}
.rca-fixes ol {margin: .3rem 0 0 0; padding-left: 1.2rem;} .rca-fixes li {margin-bottom: .45rem; color: #111827;}
.fix-kind {display: inline-block; font-size: .7rem; text-transform: uppercase; background: #dbeafe; color: #1e3a8a;
  border-radius: 4px; padding: 0 .35rem; margin-right: .3rem;}
.fix-why {color: #6b7280; font-size: .85rem;}
.rca-root p {font-size: 1.05rem; margin: .3rem 0 0 0; color: #111827;}
.rca-walk {position: relative; margin: .4rem 0 1rem 0;}
.rca-step {display: flex; gap: .8rem; margin-bottom: .6rem;}
.rca-dot {flex: 0 0 2rem; height: 2rem; border-radius: 50%; display: flex; align-items: center; justify-content: center;
  font-weight: 700; color: #fff; background: #2563eb;}
.rca-dot.skipped {background: #9ca3af;} .rca-dot.failed {background: #dc2626;}
.rca-body {flex: 1; background: #fff; border: 1px solid #e5e7eb; border-radius: 10px; padding: .6rem .9rem;}
.rca-body b {color: #111827;} .rca-body .tag {font-size: .75rem; color: #6b7280; margin-left: .4rem;}
.rca-body ul {margin: .3rem 0 0 0; padding-left: 1.1rem;} .rca-body li {color: #374151; font-size: .9rem;}
[data-testid="stMetric"] {background: #fff; border: 1px solid #e5e7eb; border-radius: 10px; padding: .6rem .9rem;}
</style>
"""
SUBTITLES = {
    "Overview": "Evidence-backed root cause analysis across database, VM and hypervisor layers.",
    "Analyze": "Upload logs and metrics, then let the agents find the root cause.",
    "Incidents": "Every incident CloudRCA has grouped, with filters.",
    "Evidence": "The RCA report, findings and the exact events behind them.",
}


def render() -> None:
    st.set_page_config(page_title="CloudRCA", page_icon="🔎", layout="wide")
    st.markdown(STYLE, unsafe_allow_html=True)
    settings = DashboardSettings.from_environment()

    with st.sidebar:
        st.title("🔎 CloudRCA")
        st.caption("Cross-layer cloud root cause analysis")
        page = st.radio("Navigate", ("Overview", "Analyze", "Incidents", "Evidence"), label_visibility="visible")
        st.caption(f"Backend: {settings.backend_url}")
        if st.button("Check backend connection", use_container_width=True):
            try:
                status = BackendClient(settings).health().get("status", "unknown")
            except BackendClientError as error:
                st.error(str(error))
            else:
                st.success(f"Backend status: {display_label(str(status))}")

    st.markdown(f'<div class="rca-hero"><h1>{page}</h1><p>{SUBTITLES[page]}</p></div>', unsafe_allow_html=True)
    st.caption("All timestamps and evidence are displayed in UTC.")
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


def render_overview(settings: DashboardSettings) -> None:
    job = st.session_state.get("job")
    if isinstance(job, Job):
        st.info(f"Latest analysis: {display_label(job.status.value)}. Open Analyze to see its results.")
    else:
        st.info("No analysis is selected. Upload data to begin a local RCA run.")
    st.subheader("How CloudRCA works")
    cards = "".join(
        f'<div class="rca-card"><b>{number}. {name}</b><span>{text}</span></div>'
        for number, (name, text) in enumerate(PIPELINE_STEPS, 1)
    )
    st.markdown(f'<div class="rca-steps">{cards}</div>', unsafe_allow_html=True)
    st.subheader("Recent incidents")
    try:
        page = client(settings).list_incidents({})
    except BackendClientError:
        st.caption("The backend is not reachable, so recent incidents cannot be shown.")
        return
    reported = [item for item in page.items if item.payload.get("analysis_outcome") == "rca_reported"]
    layers = {str(item.payload.get("layer")) for item in page.items if item.payload.get("layer")}
    total, with_report, layer_count = st.columns(3)
    total.metric("Incidents", page.total)
    with_report.metric("With an RCA report (recent)", len(reported))
    layer_count.metric("Layers involved (recent)", len(layers))
    if page.items:
        st.dataframe(
            [
                {
                    "summary": incident_summary(item.payload),
                    "outcome": display_label(str(item.payload.get("analysis_outcome", "unknown"))),
                    "layer": item.payload.get("layer"),
                    "start (UTC)": item.payload.get("timestamp"),
                }
                for item in page.items[:10]
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("No incidents yet. Open Analyze and try the sample incident.")


def upload(settings: DashboardSettings, filename: str, content: bytes, content_type: str) -> None:
    with st.spinner("Validating dataset…"):
        try:
            st.session_state["dataset"] = client(settings).upload_dataset(filename, content, content_type)
            st.session_state.pop("job", None)
        except BackendClientError as error:
            st.error(str(error))


def render_analysis(settings: DashboardSettings) -> None:
    uploaded = st.file_uploader("Dataset", type=("json", "jsonl"), help="Upload a JSON or JSONL local log dataset.")
    if uploaded is not None and st.button("Upload and validate", type="primary"):
        upload(settings, uploaded.name, uploaded.getvalue(), uploaded.type or "application/octet-stream")
    if SAMPLE_DATASET.exists() and st.button(
        "No data? Try the sample incident", help="A small synthetic incident: a Redis pod slowed by CPU starvation on its VM."
    ):
        upload(settings, SAMPLE_DATASET.name, SAMPLE_DATASET.read_bytes(), "application/json")

    dataset = st.session_state.get("dataset")
    if isinstance(dataset, Dataset):
        st.success(f"Validated {dataset.filename}")
        st.json(dataset.validation, expanded=False)
        st.caption("Layer coverage is determined by the existing normalization and routing pipeline during analysis.")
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
        st.caption("Checking again every 5 seconds. The agents usually need a few minutes.")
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
        if st.button(f"Open: {incident_summary(item.payload)[:80]}", key=f"job-{item.artifact_id}"):
            st.session_state["selected_incident_id"] = item.artifact_id
            st.success("Incident selected. Open Evidence to inspect findings and cited events.")


def render_incidents(settings: DashboardSettings) -> None:
    filters = {
        "severity": st.selectbox(
            "Severity", ("", "critical", "error", "warning", "high", "medium", "low", "info", "debug", "unknown")
        ),
        "status": st.selectbox("Status", ("", "open", "investigating", "resolved")),
        "layer": st.selectbox("Layer", ("", "application", "database", "vm_guest_os", "host_hypervisor")),
    }
    sort_key = st.selectbox("Sort incidents by", ("timestamp", "severity", "summary"))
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
    incidents = sorted(page.items, key=lambda item: str(item.payload.get(sort_key, "")))
    for item in incidents:
        payload = item.payload
        with st.expander(incident_summary(payload)):
            st.write({key: payload.get(key) for key in ("severity", "timestamp", "layer", "status", "analysis_outcome")})
            if st.button("Open incident", key=item.artifact_id):
                st.session_state["selected_incident_id"] = item.artifact_id
                st.success("Incident selected. Open Evidence to inspect findings and cited events.")
    total = page.total
    previous, next_page = st.columns(2)
    if previous.button("Previous", disabled=offset == 0, use_container_width=True):
        st.session_state["incident_offset"] = max(0, offset - 20)
        st.rerun()
    if next_page.button("Next", disabled=offset + 20 >= total, use_container_width=True):
        st.session_state["incident_offset"] = offset + 20
        st.rerun()


def render_detail(settings: DashboardSettings) -> None:
    incident_id = st.session_state.get("selected_incident_id")
    if not isinstance(incident_id, str):
        st.info("No incident is selected. Choose Open incident from the incident list.")
        return
    try:
        incident = client(settings).incident(incident_id)
        job_artifacts = client(settings).job_artifacts(incident.job_id)
        scoped = incident_evidence(incident, job_artifacts)
    except BackendClientError as error:
        st.error(str(error))
        return
    payload = incident.payload
    st.subheader(incident_summary(payload))
    st.caption(f"Incident ID: {incident.artifact_id} · Analysis job: {incident.job_id}")
    severity = str(payload.get("severity", "unknown"))
    st.write(f"Severity: {display_label(severity)}")
    outcome = payload.get("analysis_outcome")
    if isinstance(outcome, str):
        getattr(st, outcome_tone(outcome))(f"Analysis outcome: {display_label(outcome)}")
    cards = st.columns(4)
    for card, (name, identifier) in zip(cards, LAYERS, strict=True):
        card.metric(name, display_label(layer_state(payload, identifier)))
    uncertainty = payload.get("uncertainty")
    if isinstance(uncertainty, str) and uncertainty:
        st.warning(uncertainty)
    render_report(settings, payload, scoped.report)
    st.subheader("How the agents worked it out")
    render_walkthrough(incident, job_artifacts)
    render_timeline_and_graph(payload)
    st.subheader("Findings")
    if not scoped.findings:
        st.info("No specialist findings were persisted for this incident.")
    for finding in scoped.findings:
        with st.expander(incident_summary(finding.payload)):
            st.json(finding.payload, expanded=False)
    st.subheader("Evidence and provenance")
    if not scoped.events:
        st.info("No persisted evidence is available for this incident.")
    for event in scoped.events:
        with st.expander(str(event.payload.get("event_id", event.artifact_id))):
            st.json(event.payload, expanded=False)


def render_report(settings: DashboardSettings, incident: dict[str, object], persisted: Artifact | None = None) -> None:
    report_id = persisted.artifact_id if persisted else incident.get("report_id")
    if not isinstance(report_id, str):
        st.info("No RCA report was generated for this incident; see the analysis outcome above.")
        return
    try:
        report = persisted.payload if persisted else client(settings).report(report_id).payload
    except BackendClientError as error:
        st.error(str(error))
        return
    st.subheader("RCA report")
    render_root_cause(report)
    root = report.get("probable_root_cause")
    if isinstance(root, str):
        st.warning(f"Probable root cause (hypothesis): {root}")
    confidence = report.get("confidence")
    if isinstance(confidence, dict):
        st.caption(f"Model confidence: {confidence.get('level', 'unknown')} ({confidence.get('score', 'n/a')})")
    elif confidence is not None:
        st.caption(f"Model confidence: {confidence}")
    if isinstance(report.get("uncertainty"), str):
        st.info(f"Uncertainty: {report['uncertainty']}")
    st.json(report, expanded=False)
    exported = json.dumps(report, indent=2, sort_keys=True, default=str)
    st.download_button("Download report JSON", exported, file_name=f"{report_id}.json", mime="application/json")
    rendered = report.get("markdown")
    markdown = rendered if isinstance(rendered, str) else f"# RCA report\n\n## Probable root cause (hypothesis)\n\n{root or 'Not available'}\n\n## Evidence\n\n{exported}\n"
    st.download_button("Download report Markdown", markdown, file_name=f"{report_id}.md", mime="text/markdown")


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
    note = f" · confidence {html.escape(str(level))}" if level is not None else ""
    fixes = [item for item in report.get("remediations", []) if isinstance(item, dict)] if isinstance(report.get("remediations"), list) else []
    rows = "".join(
        f'<li><span class="fix-kind">{html.escape(str(item.get("kind", "")))}</span> {html.escape(str(item.get("action", "")))}'
        f'<br><span class="fix-why">{html.escape(str(item.get("rationale", "")))}</span></li>'
        for item in fixes
    )
    fixes_html = f'<div class="rca-fixes"><small>Suggested fixes</small><ol>{rows}</ol></div>' if rows else ""
    st.markdown(
        f'<div class="rca-root"><small>Probable root cause{note}</small><p>{html.escape(root)}</p>{fixes_html}</div>',
        unsafe_allow_html=True,
    )


def render_timeline_and_graph(payload: dict[str, object]) -> None:
    timeline = [item for item in payload.get("timeline", []) if isinstance(item, dict)] if isinstance(payload.get("timeline"), list) else []
    st.subheader("UTC timeline")
    if not timeline:
        st.info("No canonical timeline is persisted for this incident.")
    else:
        ordered = sorted(timeline, key=lambda item: str(item.get("timestamp", "")))
        figure = go.Figure(go.Scatter(x=[item.get("timestamp") for item in ordered], y=[item.get("layer", "event") for item in ordered], mode="markers", text=[item.get("summary", "") for item in ordered], hovertemplate="%{x}<br>%{y}<br>%{text}<extra></extra>"))
        figure.update_layout(xaxis_title="UTC", yaxis_title="Layer", height=300)
        st.plotly_chart(figure, use_container_width=True)
        st.dataframe(ordered, use_container_width=True, hide_index=True)
    chain = [item for item in payload.get("causal_chain", []) if isinstance(item, dict)] if isinstance(payload.get("causal_chain"), list) else []
    st.subheader("Causal graph")
    if not chain:
        st.info("No persisted causal graph is available for this incident.")
        return
    nodes = [str(item.get("cause_id", "cause")) for item in chain] + [str(chain[-1].get("effect_id", "effect"))]
    graph = go.Figure(go.Scatter(x=list(range(len(nodes))), y=[0] * len(nodes), mode="lines+markers+text", text=nodes, textposition="top center", hovertemplate="%{text}<extra></extra>"))
    graph.update_layout(xaxis=dict(visible=False), yaxis=dict(visible=False), height=220)
    st.plotly_chart(graph, use_container_width=True)
    st.dataframe(chain, use_container_width=True, hide_index=True)


render()
