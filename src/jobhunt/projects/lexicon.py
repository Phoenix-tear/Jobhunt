"""Ordinary English words that may be capitalised or hyphenated in a bullet without being a product or tool name.

Used by the "unrecognised term" check of the project-fact validator (Brief v18b phase 0): a capitalised word in the
middle of a sentence is only treated as a possible tool name when its lower-case form is NOT in this list. The list is
deliberately a little generous (a miss only produces a visible warning, never a rejection) and contains no tool names.
"""

from __future__ import annotations

ORDINARY_WORDS: frozenset[str] = frozenset(
    """
    a about above across after again against all almost along also although always among an and another any are around
    as at away back be because been before being below between both but by can could did do does done down during each
    either else enough even every few for from further get gets given  goes had has have having he her here hers him
    his how however i if in into is it its itself just last later least less like likely made make makes many may me
    might more most much must my near never new  no nor not now of off often on once one only onto or other our
    out over own per rather same several shall she should since so some still such than that the their them then there
    these they this those through thus to together too toward under until up upon us use used uses using very via was we
    well were what when where whether which while who whom whose why will with within without would yet you your
    achieved added adopted aggregated aligned allowed analysed analyzed applied architected assembled assisted audited
    authored automated balanced benchmarked bounded built cached captured chose collected combined compared compiled
    completed composed compressed computed configured connected consolidated constructed contained converted
    coordinated created curated cut decoded decoupled defined delivered demonstrated deployed derived described
    designed detected developed diagnosed distributed documented drove eliminated enabled encoded engineered enforced
    ensured established estimated evaluated exceeded executed exposed extended extracted fine finished fixed formalised
    formalized generated handled hardened identified implemented improved increased indexed inspected instrumented
    integrated introduced investigated isolated launched layered led loaded logged maintained managed mapped measured
    merged migrated mirrored modelled modeled monitored moved normalised normalized observed operated optimised
    optimized orchestrated organised organized overhauled packaged parallelised parallelized parsed partitioned
    persisted piloted planned prepared processed produced profiled programmed prototyped provisioned published queued
    ran rebuilt recorded reduced refactored released reliably removed replaced replicated reported reproduced resolved
    restored retrieved reviewed rewrote routed scaled scheduled scraped secured separated served shipped simplified
    simulated solved sorted split stabilised stabilized standardised standardized started stored streamlined structured
    supported synchronised synchronized synthesised synthesized tested tracked trained transformed translated tuned
    unified updated upgraded validated verified visualised visualized wrote
    algorithm algorithms analysis analytics api apis app application applications architecture area array artifact
    automation availability backend backlog balancer bandwidth batch benchmark benchmarks binary block branch browser
    buffer bug bugs build builds bundle cache caching capacity chain channel check checks client clients cluster
    clusters code codebase command commands component components compression concurrency configuration connection
    connections consensus console container containers content context contract control controller core cost coverage
    cpu crash cycle dashboard data database databases dataset datasets deadline debugging default delivery dependency
    deployment design detection developer developers device devices diagram directory discovery disk dispatcher
    document documentation domain driver dynamic edge efficiency endpoint endpoints engine engineering engineers
    environment error errors event events example exception experiment experiments export extension failure failures
    feature features feed field file files filter flow format framework frameworks frontend function functions
    gateway graph grid group handler hardware harness header health hosting hour hours image images impact
    implementation index industry infrastructure input inputs instance instances integration interface interfaces
    issue issues job jobs key keys kernel language languages latency layer layers leader library libraries limit
    limits line link list load locking log logging logic loop machine machines management manager map memory message
    messages metric metrics microservice microservices migration minute minutes mode model models module modules
    monitoring network networks  nodes notification object objects operation operations optimization output
    outputs package packages page pages parser partition partitions path pattern patterns performance pipeline
    pipelines plan platform platforms plugin policy pool port process processes processing product production
    profile program project projects protocol protocols provider proxy pull query queries queue rate reader record
    records recovery registry release releases replica replicas replication report repository request requests
    requirement requirements resource resources response result results retry review rollout route router routing
    rule rules runtime sample scale scaling scenario schedule scheduler schema scope script search second seconds
    security segment sensor server servers service services session sessions setup shard shards simulation size
    snapshot software solution source specification speed stack stage state storage store stream streaming string
    structure suite support survey system systems table tables target task tasks team template tenant test testing
    tests thread threads throughput time timeout token tokens tool tooling tools trace traffic transaction
    transactions tree trigger tuning tutorial type types unit update upload user users validation value values
    variable vector version versions view volume wait web website week weeks widget window  work worker
    workers workflow workload write writes year years
    first second third high low real time full end open source side multi single dual zero low latency
    january february march april june july august september october november december monday tuesday wednesday
    thursday friday saturday sunday
    """.split()
)

# Latency percentiles and similar short tokens that contain digits but are plain measurement words.
MEASUREMENT_TOKENS: frozenset[str] = frozenset(
    {"p50", "p75", "p90", "p95", "p99", "p999", "p9999", "x86", "x64", "24x7", "3d", "2d"}
)
