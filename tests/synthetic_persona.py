"""A synthetic persona for dynamic tailoring tests and the evaluation gate (Brief v18b). Nothing here is real data.

`BASE_TEX` is a small custom-macros resume; `PROJECTS` are ten projects with approved facts (full text, optional short
variants, keywords, metric, tags); `JOBS` are thirty postings across ten role families and three levels.
`install(connection, config, tmp_path)` writes the base resume, creates the projects and approves their facts through the
real v18a service functions, and returns the config to use.
"""

from __future__ import annotations

import dataclasses
import sqlite3
from pathlib import Path
from typing import Any

BASE_TEX = r"""\documentclass[10pt]{article}
\usepackage[margin=0.75in]{geometry}
\usepackage{xcolor}
\usepackage{hyperref}
\usepackage{enumitem}
\definecolor{mediumgray}{RGB}{100,100,100}
\newcommand{\experienceitem}[4]{\textbf{#1} #2 #3 #4}
\newcommand{\projectitem}[4]{\textbf{#1} #2 #3 #4}
\pagestyle{empty}
\begin{document}
\begin{center}
{\Large \textbf{SAM RIVERA}}\\
{\normalsize \textcolor{mediumgray}{COMPUTER SCIENCE GRADUATE}}\\
\href{mailto:sam@example.test}{sam@example.test} \,|\, +1 555 0111
\end{center}
\section{Summary}
Computer science graduate who builds backend, data and machine learning systems.
\section{Education}
\noindent\textbf{Northern State University} \hfill \textit{May 2025}\\
\textit{B.S. Computer Science} \hfill \textit{GPA: 3.80}
\section{Professional Experience}
\experienceitem{Software Engineering Intern, CloudScale Corp}{Jun 2024 - Aug 2024}{}{
\begin{itemize}[leftmargin=12pt]
  \item Implemented distributed caching using Redis clusters decreasing latency by 32\%.
  \item Refactored message queue consumers in Go to handle 10,000 events per second.
  \item Authored automated integration tests with 95\% code coverage in CI pipelines.
\end{itemize}}
\section{Projects}
\projectitem{StreamPulse}{Go, Kafka, PostgreSQL}{Jan 2024 - May 2024}{
\begin{itemize}[leftmargin=12pt]
  \item Built a real-time event processing engine indexing financial telemetry streams.
  \item Optimized database write throughput by 40\% using batch insertion techniques.
\end{itemize}}
\projectitem{SecureTunnel}{Rust, WebSockets}{Sep 2023 - Dec 2023}{
\begin{itemize}[leftmargin=12pt]
  \item Developed an encrypted peer-to-peer proxy with TLS 1.3 protocol handshake.
  \item Packaged service into non-root Alpine Docker containers with automated health checks.
\end{itemize}}
\section{Skills}
\noindent\textbf{Languages:} Go, Rust, Python, SQL, TypeScript\\
\textbf{Infrastructure:} Docker, Kubernetes, Redis, PostgreSQL, Kafka, Linux
\section{Additional Information}
\noindent\textbf{Certifications:} Certified Kubernetes Application Developer (CKAD)
\end{document}
"""

# (text, keywords, metric, tags, short variants)
Fact = tuple[str, list[str], str, list[str], list[str]]

PROJECTS: list[dict[str, Any]] = [
    {"slug": "dist-cache", "title": "Distributed LRU Cache", "role": "Lead Developer", "start": "2025-01", "end": "2025-04",
     "stack": ["Go", "Raft", "gRPC", "Docker"], "flagship": True, "priority": 3, "facts": [
        ("Implemented Raft leader election and log replication in Go across a five node cache cluster.", ["Go", "Raft", "distributed systems"], "5 nodes", ["systems", "backend"],
         ["Implemented Raft consensus in Go for a five node cache cluster."]),
        ("Built gRPC streaming endpoints with Protobuf, sustaining 50,000 operations per second at under 2 ms p99 latency.", ["gRPC", "Protobuf", "latency"], "50,000 ops/sec", ["performance", "backend"],
         ["Built gRPC endpoints sustaining 50,000 operations per second."]),
        ("Reduced lock contention by 35 percent with striped mutexes during heavy cache invalidation.", ["concurrency", "mutex"], "35%", ["performance", "systems"], []),
        ("Simulated network partitions in a Docker Compose harness to verify automated failover without data loss.", ["Docker", "failover", "testing"], "", ["devops", "systems"], []),
        ("Wrote a benchmark suite that tracks throughput regressions in continuous integration.", ["benchmarking", "CI/CD"], "", ["performance"], []),
     ]},
    {"slug": "finvoice-agent", "title": "FinVoice AI Assistant", "role": "Backend and AI Engineer", "start": "2024-06", "end": "2024-10",
     "stack": ["Python", "FastAPI", "LangChain", "pgvector", "PostgreSQL"], "flagship": True, "priority": 3, "facts": [
        ("Built a retrieval augmented generation pipeline with LangChain and pgvector over 12,000 bank documents.", ["RAG", "LangChain", "pgvector"], "12,000 documents", ["ai", "data"],
         ["Built a RAG pipeline with LangChain and pgvector over 12,000 documents."]),
        ("Raised answer accuracy from 68 percent to 87 percent by adding hybrid search and reranking.", ["evaluation", "reranking", "hybrid search"], "68% to 87%", ["ai"], []),
        ("Served the assistant through a FastAPI service with streaming responses and request level rate limiting.", ["FastAPI", "API", "streaming"], "", ["backend"], []),
        ("Added prompt injection guardrails that blocked 9 of 10 adversarial test prompts.", ["guardrails", "prompt engineering", "security"], "9 of 10", ["ai", "security"], []),
        ("Stored conversation state in PostgreSQL with row level security per customer.", ["PostgreSQL", "security"], "", ["backend", "data"], []),
     ]},
    {"slug": "ebpf-filter", "title": "eBPF Packet Filter", "role": "Developer", "start": "2023-09", "end": "2023-12",
     "stack": ["C", "eBPF", "Linux"], "flagship": False, "priority": 2, "facts": [
        ("Wrote an eBPF program in C that drops malformed packets in the Linux kernel before the network stack.", ["C", "eBPF", "Linux"], "", ["systems", "security"], []),
        ("Cut packet processing overhead by 60 percent compared with a user space filter.", ["performance", "networking"], "60%", ["performance", "systems"], []),
        ("Exposed per flow counters to user space through BPF maps and a small Go reader.", ["Go", "observability"], "", ["systems"], []),
        ("Validated the filter with a traffic replay harness covering 40 recorded attack patterns.", ["testing", "security"], "40 patterns", ["security"], []),
     ]},
    {"slug": "task-orchestrator", "title": "Task Orchestrator", "role": "Developer", "start": "2023-02", "end": "2023-06",
     "stack": ["Rust", "Tokio", "PostgreSQL"], "flagship": False, "priority": 2, "facts": [
        ("Built an asynchronous job scheduler in Rust with Tokio that runs 2,000 concurrent tasks.", ["Rust", "Tokio", "concurrency"], "2,000 tasks", ["backend", "systems"],
         ["Built an async job scheduler in Rust that runs 2,000 concurrent tasks."]),
        ("Persisted job state in PostgreSQL with advisory locks to give exactly once execution.", ["PostgreSQL", "transactions"], "", ["backend", "data"], []),
        ("Added exponential backoff and dead letter queues, lowering failed job rate from 4 percent to 0.3 percent.", ["reliability", "retries"], "4% to 0.3%", ["backend"], []),
        ("Exposed a REST API with OpenAPI documentation for submitting and inspecting jobs.", ["REST", "API", "OpenAPI"], "", ["backend"], []),
     ]},
    {"slug": "metrics-engine", "title": "TS Metrics Engine", "role": "Developer", "start": "2023-07", "end": "2023-11",
     "stack": ["TypeScript", "Node.js", "ClickHouse"], "flagship": False, "priority": 1, "facts": [
        ("Built a metrics ingestion service in TypeScript and Node.js writing 20,000 points per second to ClickHouse.", ["TypeScript", "Node.js", "ClickHouse"], "20,000 points/sec", ["backend", "data"], []),
        ("Designed a rollup pipeline that cut dashboard query time from 8 seconds to 400 ms.", ["SQL", "data pipelines", "performance"], "8 s to 400 ms", ["data", "performance"], []),
        ("Added a query API with GraphQL and per tenant authorization.", ["GraphQL", "API", "authorization"], "", ["backend"], []),
     ]},
    {"slug": "collab-canvas", "title": "Collab Canvas", "role": "Developer", "start": "2022-10", "end": "2023-01",
     "stack": ["React", "TypeScript", "WebSockets"], "flagship": False, "priority": 1, "facts": [
        ("Built a real time collaborative drawing board in React and TypeScript for up to 50 simultaneous users.", ["React", "TypeScript", "WebSockets"], "50 users", ["frontend"], []),
        ("Resolved edit conflicts with a CRDT so offline changes merge without losing strokes.", ["CRDT", "distributed systems"], "", ["frontend", "systems"], []),
        ("Kept the canvas at 60 frames per second with off screen rendering and request animation frame batching.", ["performance", "HTML/CSS"], "60 fps", ["frontend", "performance"], []),
        ("Wrote Playwright end to end tests that run on every pull request.", ["testing", "CI/CD"], "", ["frontend"], []),
     ]},
    {"slug": "feature-store", "title": "ML Feature Store", "role": "Data Engineer", "start": "2024-02", "end": "2024-05",
     "stack": ["Python", "Spark", "Airflow", "Kafka"], "flagship": False, "priority": 2, "facts": [
        ("Built batch feature pipelines in Spark orchestrated by Airflow, processing 300 million rows nightly.", ["Spark", "Airflow", "data pipelines"], "300M rows", ["data"], []),
        ("Streamed real time features from Kafka into a low latency online store with 15 ms reads.", ["Kafka", "streaming", "latency"], "15 ms", ["data", "backend"], []),
        ("Added data quality checks that caught schema drift before training, avoiding 3 failed model runs.", ["data quality", "machine learning"], "3 failed runs", ["data", "ai"], []),
        ("Documented feature definitions in a versioned registry used by four modelling projects.", ["MLOps"], "4 projects", ["data", "ai"], []),
     ]},
    {"slug": "k8s-operator", "title": "Kubernetes Operator", "role": "Platform Engineer", "start": "2024-08", "end": "2024-12",
     "stack": ["Go", "Kubernetes", "Terraform", "Prometheus"], "flagship": False, "priority": 2, "facts": [
        ("Wrote a Kubernetes operator in Go that provisions and heals stateful database clusters.", ["Kubernetes", "Go", "operator"], "", ["devops", "systems"], []),
        ("Provisioned the cloud network and clusters with Terraform modules reused across three environments.", ["Terraform", "infrastructure as code", "AWS"], "3 environments", ["devops"], []),
        ("Exported Prometheus metrics and Grafana dashboards that cut mean time to detect incidents from 20 to 4 minutes.", ["Prometheus", "Grafana", "monitoring"], "20 to 4 min", ["devops"], []),
        ("Automated rolling upgrades in GitHub Actions with automatic rollback on failed health checks.", ["CI/CD", "GitHub Actions"], "", ["devops"], []),
     ]},
    {"slug": "vision-defects", "title": "Defect Detection Vision", "role": "ML Engineer", "start": "2024-03", "end": "2024-07",
     "stack": ["Python", "PyTorch", "OpenCV", "ONNX"], "flagship": False, "priority": 2, "facts": [
        ("Trained a PyTorch convolutional network that detects surface defects with 94 percent recall on 8,000 labelled images.", ["PyTorch", "computer vision", "deep learning"], "94% recall", ["ai"], []),
        ("Exported the model to ONNX and cut inference time from 120 ms to 35 ms on CPU.", ["ONNX", "inference", "optimization"], "120 to 35 ms", ["ai", "performance"], []),
        ("Built an OpenCV preprocessing and augmentation pipeline that lifted validation accuracy by 6 points.", ["OpenCV", "data augmentation"], "6 points", ["ai", "data"], []),
        ("Tracked experiments and model versions with MLflow for reproducible comparisons.", ["MLflow", "MLOps"], "", ["ai"], []),
     ]},
    {"slug": "auth-gateway", "title": "Auth Gateway", "role": "Backend Developer", "start": "2024-09", "end": "present",
     "stack": ["Java", "Spring Boot", "Redis", "OAuth"], "flagship": False, "priority": 2, "facts": [
        ("Built an API gateway in Java and Spring Boot that issues and validates OAuth 2.0 tokens for 12 services.", ["Java", "Spring Boot", "OAuth"], "12 services", ["backend", "security"], []),
        ("Cached token introspection in Redis, lowering authentication latency from 45 ms to 6 ms.", ["Redis", "caching", "latency"], "45 to 6 ms", ["backend", "performance"], []),
        ("Added role based access control and audit logging with Hibernate and PostgreSQL.", ["Hibernate", "PostgreSQL", "RBAC"], "", ["backend", "security"], []),
        ("Covered the gateway with 150 JUnit and integration tests running in CI.", ["JUnit", "testing", "CI/CD"], "150 tests", ["backend"], []),
     ]},
]

FAMILIES: dict[str, dict[str, Any]] = {
    "systems": {"title": "Distributed Systems Engineer", "required": ["Go", "distributed systems", "Raft", "gRPC", "Linux", "concurrency"], "optional": ["Rust", "Kubernetes"]},
    "ai_rag": {"title": "AI Engineer, LLM Applications", "required": ["Python", "LLM", "RAG", "LangChain", "vector database", "FastAPI"], "optional": ["guardrails", "evaluation"]},
    "frontend": {"title": "Frontend Engineer", "required": ["React", "TypeScript", "JavaScript", "HTML/CSS", "testing", "WebSockets"], "optional": ["GraphQL", "Next.js"]},
    "backend_java": {"title": "Backend Engineer, Java", "required": ["Java", "Spring Boot", "Hibernate", "PostgreSQL", "REST", "JUnit"], "optional": ["Redis", "OAuth"]},
    "data_eng": {"title": "Data Engineer", "required": ["Python", "Spark", "Airflow", "Kafka", "SQL", "data pipelines"], "optional": ["ClickHouse", "MLOps"]},
    "devops": {"title": "Platform and DevOps Engineer", "required": ["Kubernetes", "Terraform", "AWS", "CI/CD", "Prometheus", "Docker"], "optional": ["Go", "monitoring"]},
    "ml_cv": {"title": "Machine Learning Engineer, Vision", "required": ["PyTorch", "computer vision", "OpenCV", "deep learning", "Python", "ONNX"], "optional": ["MLflow", "MLOps"]},
    "security": {"title": "Security Engineer", "required": ["Linux", "eBPF", "networking", "OAuth", "security", "C"], "optional": ["Go", "Rust"]},
    "fullstack": {"title": "Full Stack Engineer", "required": ["React", "TypeScript", "Node.js", "PostgreSQL", "REST", "Docker"], "optional": ["GraphQL", "Redis"]},
    "backend_rust": {"title": "Backend Engineer, Rust and Go", "required": ["Rust", "Tokio", "PostgreSQL", "Go", "REST", "Docker"], "optional": ["Kafka", "Redis"]},
}
LEVELS = (("intern", "Software Engineering Intern", "0-1 years"), ("junior", "Junior", "0-2 years"), ("mid", "Software Engineer II", "3-5 years"))


def build_jobs() -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    number = 5000
    for family, info in FAMILIES.items():
        for index, (level, prefix, years) in enumerate(LEVELS):
            number += 1
            required = info["required"][index:] + info["required"][:index]       # a different emphasis per level
            lines = ["Requirements:", *[f"- {term}" for term in required[:5]], f"- {years} of experience",
                     "Nice to have:", *[f"- {term}" for term in info["optional"]],
                     "Responsibilities:", f"- Ship and operate services for the {family.replace('_', ' ')} area"]
            jobs.append({"id": number, "title": f"{prefix} {info['title']}" if level != "mid" else info["title"],
                         "company_name": f"Synthco {number}", "family": family, "level": level,
                         "description_text": "\n".join(lines)})
    return jobs


JOBS: list[dict[str, Any]] = build_jobs()


def candidate(fact: Fact) -> dict[str, Any]:
    text, keywords, metric, tags, variants = fact
    return {"text": text, "evidence_quote": text, "skills": keywords, "style_tags": tags, "metric": metric, "variants": variants}


def install(connection: sqlite3.Connection, config: Any, tmp_path: Path, *, projects: int = 10) -> Any:
    """Write the base resume, create `projects` projects and approve their facts through the real v18a services."""
    from jobhunt.projects import service

    profile_dir = tmp_path / "profile"
    resume_dir = tmp_path / "resumes"
    profile_dir.mkdir(parents=True, exist_ok=True)
    resume_dir.mkdir(parents=True, exist_ok=True)
    (resume_dir / "resume_ai.tex").write_text(BASE_TEX, encoding="utf-8")
    new_config = dataclasses.replace(
        config, project_root=tmp_path,
        profiles=dataclasses.replace(config.profiles, profile_dir=str(profile_dir), resume_dir=str(resume_dir),
                                     files={"ai": "resume_ai.tex"}, authoritative="ai"),
        tailoring=dataclasses.replace(config.tailoring, llm_enabled=False))
    for item in PROJECTS[:projects]:
        project = service.create_project(connection, profile_dir, {
            "title": item["title"], "slug": item["slug"], "role": item["role"], "start": item["start"], "end": item["end"],
            "stack": item["stack"], "priority": item["priority"], "flagship": item["flagship"],
            "detail_text": " ".join(f[0] for f in item["facts"])})
        service.approve_project_facts(connection, profile_dir, project.id, [candidate(f) for f in item["facts"]])
    connection.commit()
    return new_config


def add_jobs(connection: sqlite3.Connection, jobs: list[dict[str, Any]] | None = None) -> list[int]:
    ids: list[int] = []
    for job in jobs or JOBS:
        cursor = connection.execute(
            "INSERT INTO jobs (fingerprint, title, company_name, location_raw, country, first_seen_at, last_seen_at, status, "
            "description_text, description_hash) VALUES (?, ?, ?, 'Remote', 'US', '2026-10-10T00:00:00Z', "
            "'2026-10-12T00:00:00Z', 'open', ?, ?)",
            (f"syn{job['id']}", job["title"], job["company_name"], job["description_text"], f"h{job['id']}"))
        ids.append(int(cursor.lastrowid))
    connection.commit()
    return ids
