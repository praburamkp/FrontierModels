# Flowcharts

Mermaid diagrams for the FrontierModels POC. Render in GitHub, Cursor, or any Mermaid viewer.

## High-level system flow

```mermaid
flowchart TB
    subgraph Agent["Agentic application"]
        A[Observe context]
        B[Build state + questions]
        C[Branch on AgentAction]
    end

    subgraph POC["FrontierModels POC"]
        R[Router\nutility scoring]
        P[Decision provider]
        POL[Policy\nact / review / clarify]
    end

    subgraph External["Hosted decision APIs"]
        JEV[Jev / TypeSafe SystemOne]
        MD1[Microsoft-Decision-1 / Foundry]
    end

    A --> B
    B --> R
    R --> P
    P --> JEV
    P --> MD1
    JEV --> POL
    MD1 --> POL
    POL --> C
```

## Sequence: one fast decision step

```mermaid
sequenceDiagram
    participant App as Agent app
    participant Orch as Orchestrator
    participant Rou as Router
    participant Prov as Provider
    participant API as Jev or MD-1 API

    App->>Orch: run_fast_decision(state, questions)
    Orch->>Rou: choose() fast deterministic
    Rou-->>Orch: BackendId + utility
    Orch->>Prov: decide(SystemOneRequest)
    Prov->>API: POST /systemone
    alt within timeout
        API-->>Prov: answers + usage
    else timeout + failover enabled
        Prov-->>Orch: TimeoutError
        Orch->>Prov: decide (other backend)
        Prov->>API: POST failover
        API-->>Prov: answers
    end
    Prov-->>Orch: SystemOneResponse
    Orch->>Orch: decide_action(confidence)
    Orch-->>App: AgentAction + timings
```

## Router decision (fast mode)

```mermaid
flowchart TD
    Start([run_fast_decision]) --> FM{fast_decision_mode?}
    FM -->|yes| FW[Load fast_decision.weights\n45% latency]
    FM -->|no| BW[Load balanced weights]
    FW --> U[Compute utility per backend]
    BW --> U
    U --> Prof[LATENCY_PROFILE scores\ninternet vs azure_colocated]
    Prof --> Rank[Sort by utility]
    Rank --> Det[Pick rank #1\ndeterministic P=1.0]
    Det --> Call[HTTP SystemOne call]
```

## Policy after model response

```mermaid
flowchart TD
    R[Parse focus question\nmax probability] --> B{total_elapsed\n<= budget?}
    B -->|no| REV[action = review]
    B -->|yes| C{confidence}
    C -->|>= 0.85| ACT[action = act]
    C -->|>= 0.55| REV2[action = review]
    C -->|< 0.55| CL[action = clarify]
```

## CLI report generation

```mermaid
flowchart LR
    CLI[frontier-poc --report] --> S{--suite?}
    S -->|yes| P1[generic_internet scenario]
    S -->|yes| P2[azure_colocated scenario]
    S -->|no| P0[single profile]
    P1 --> JSON[frontier-report-*.json]
    P2 --> JSON
    P0 --> JSON
    P1 --> MD[frontier-report-*.md]
    P2 --> MD
    P0 --> MD
    MD --> OUT[docs/reports/]
    JSON --> OUT
```

## Data flow: SystemOne payload

```mermaid
flowchart LR
    subgraph Request
        ST[state: string]
        Q[questions map]
    end

    subgraph Response
        ANS[answers: probabilities]
        USE[usage: input_tokens]
        LAT[latency_ms]
    end

    ST --> Q
    Q --> ANS
    ANS --> POL[Policy thresholds]
    USE --> COST[Cost tracking]
    LAT --> SLO[SLO / budget check]
```