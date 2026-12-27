import html, re
import pandas as pd
import requests
import streamlit as st
from docx import Document
from pypdf import PdfReader

# Add or remove company board names here. Wrong names are skipped and listed.
GREENHOUSE = ["postman", "phonepe", "groww", "druva", "databricks", "mongodb", "rubrik", "elastic"]
LEVER = ["meesho", "cred", "paytm"]
SKILLS = ["python", "sql", "aws", "azure", "gcp", "spark", "pyspark", "kafka", "airflow", "snowflake",
          "databricks", "etl", "power bi", "tableau", "excel", "pandas", "machine learning",
          "deep learning", "tensorflow", "docker", "kubernetes", "git", "linux", "java",
          "javascript", "react", "abap", "sap", "hadoop", "data warehouse", "redshift", "lambda"]
TITLES = r"data|analyst|analytics|cloud|machine learning|\bml\b|\bai\b"
SENIOR = r"senior|\bsr\b|lead|principal|staff|manager|director|head|architect|\bii+\b"
PLACES = r"india|bangalore|bengaluru|hyderabad|chennai|pune|gurgaon|gurugram|noida|mumbai"

def skills_in(text):
    t = text.lower()
    return {s for s in SKILLS if re.search(rf"\b{re.escape(s)}\b", t)}

def clean(raw):
    return re.sub(r"<[^>]+>", " ", html.unescape(raw or ""))

def read_resume(f):
    name = f.name.lower()
    if name.endswith(".pdf"):
        return " ".join(p.extract_text() or "" for p in PdfReader(f).pages)
    if name.endswith(".docx"):
        d = Document(f)
        cells = [c.text for t in d.tables for r in t.rows for c in r.cells]
        return " ".join([p.text for p in d.paragraphs] + cells)
    return f.read().decode("utf-8", "ignore")

@st.cache_data(ttl=3600)
def fetch_jobs():
    jobs, failed = [], []
    for c in GREENHOUSE:
        try:
            r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{c}/jobs?content=true", timeout=20)
            r.raise_for_status()
            for j in r.json()["jobs"]:
                jobs.append(dict(company=c, title=j["title"], location=(j.get("location") or {}).get("name", ""),
                                 text=clean(j.get("content")), link=j["absolute_url"]))
        except Exception:
            failed.append(c)
    for c in LEVER:
        try:
            r = requests.get(f"https://api.lever.co/v0/postings/{c}?mode=json", timeout=20)
            r.raise_for_status()
            for j in r.json():
                extra = " ".join(x.get("content", "") for x in j.get("lists", []))
                jobs.append(dict(company=c, title=j["text"], location=j.get("categories", {}).get("location", ""),
                                 text=(j.get("descriptionPlain") or "") + " " + clean(extra), link=j["hostedUrl"]))
        except Exception:
            failed.append(c)
    return jobs, failed

def match(jobs, mine):
    rows = []
    for j in jobs:
        title, loc = j["title"].lower(), j["location"].lower()
        if not re.search(TITLES, title) or re.search(SENIOR, title) or not re.search(PLACES, loc):
            continue
        years = re.search(r"(\d+)\s*(?:\+|-|–|to)?\s*\d*\s*\+?\s*years", j["text"].lower())
        if years and int(years.group(1)) > 2:
            continue
        need = skills_in(j["text"])
        have = need & mine
        rows.append({"score": round(100 * len(have) / max(len(need), 4)), "company": j["company"],
                     "title": j["title"], "location": j["location"], "you have": ", ".join(sorted(have)),
                     "missing": ", ".join(sorted(need - mine)), "link": j["link"]})
    return rows

st.set_page_config(page_title="Job finder", layout="wide")
st.title("Jobs that fit your resume")
resume = st.file_uploader("Upload your resume", type=["pdf", "docx", "txt"])
old = st.file_uploader("Load your saved tracker (optional)", type="csv")

if resume and st.button("Find jobs"):
    mine = skills_in(read_resume(resume))
    if not mine:
        st.error("No skills found. Upload a resume with selectable text, not a scanned image.")
        st.stop()
    with st.spinner("Checking company career pages"):
        jobs, failed = fetch_jobs()
    df = pd.DataFrame(match(jobs, mine))
    if failed:
        st.warning("Could not read: " + ", ".join(failed))
    if df.empty:
        st.info("No matching fresher openings today. Try tomorrow or add more companies.")
        st.session_state.pop("jobs", None)
    else:
        df.insert(0, "status", "New")
        if old:
            saved = pd.read_csv(old).set_index("link")["status"]
            df["status"] = df["link"].map(saved).fillna("New")
        st.session_state.jobs = df.sort_values("score", ascending=False)

if "jobs" in st.session_state:
    edited = st.data_editor(st.session_state.jobs, hide_index=True, column_config={
        "status": st.column_config.SelectboxColumn(options=["New", "Applied", "Interview", "Rejected", "Skip"]),
        "link": st.column_config.LinkColumn(display_text="Open")},
        disabled=["score", "company", "title", "location", "you have", "missing", "link"])
    out = edited
    if old:
        old.seek(0)
        prev = pd.read_csv(old)
        out = pd.concat([edited, prev[~prev["link"].isin(edited["link"])]])
    st.download_button("Save tracker", out.to_csv(index=False), "tracker.csv", "text/csv")
