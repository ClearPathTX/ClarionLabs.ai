# ML Feedback Loop - Diagrams for Presentation

Copy and paste these into any Mermaid viewer:
- https://mermaid.live
- Notion
- GitHub README
- Confluence

---

## Diagram 1: Current System (What We Built)

```mermaid
flowchart TB
    subgraph USER["USER"]
        A[Asks AI Analyst:<br/>'What search terms should I add?']
    end

    subgraph AI["AI ANALYST"]
        B[SearchTermKeywordOptimizer]
        C[Base Scoring:<br/>Conversions, CPA, Volume]
        D[Learning Adjustments<br/>Boost proven patterns<br/>Downweight poor performers]
        E[Generate Recommendations]
    end

    subgraph LEARNING["LEARNING DATABASE"]
        F[(search_term_learnings<br/>140 patterns<br/>from historical data)]
    end

    subgraph FEEDBACK["FEEDBACK LOOP"]
        G[User Implements<br/>Recommendation]
        H[System Measures<br/>Actual Impact<br/>after 7 days]
        I[Daily 6:30 AM:<br/>Extract Learnings]
    end

    A --> B
    B --> C
    C --> D
    F --> D
    D --> E
    E --> G
    G --> H
    H --> I
    I --> F

    style D fill:#90EE90,stroke:#228B22,stroke-width:3px
    style F fill:#87CEEB,stroke:#4682B4,stroke-width:3px
    style I fill:#FFD700,stroke:#FFA500,stroke-width:2px
```

---

## Diagram 2: How Learning Improves Recommendations

```mermaid
flowchart LR
    subgraph BEFORE["BEFORE - No Learning"]
        B1[Search Term:<br/>'rehab centers near me']
        B2[Estimated Impact:<br/>$200/month]
        B3[Confidence: 70%]
        B1 --> B2 --> B3
    end

    subgraph AFTER["AFTER - With Learning"]
        A1[Search Term:<br/>'na meetings near me']
        A2[Estimated Impact:<br/>$450/month<br/>Boosted by 1.5x]
        A3[Confidence: 92%<br/>+10 points]
        A1 --> A2 --> A3
    end

    subgraph LEARNED["What System Learned"]
        L1['na meetings near me'<br/>+1112% conv growth<br/>+94% CPA improvement<br/>100% success rate]
        L2['rehab centers near me'<br/>-60% conv decline<br/>-158% CPA worse<br/>0% success rate]
    end

    L1 -.->|Boosts| AFTER
    L2 -.->|Excludes| BEFORE

    style AFTER fill:#90EE90,stroke:#228B22,stroke-width:2px
    style BEFORE fill:#FFB6C1,stroke:#DC143C,stroke-width:2px
    style L1 fill:#90EE90,stroke:#228B22
    style L2 fill:#FFB6C1,stroke:#DC143C
```

---

## Diagram 3: Daily Automated Schedule

```mermaid
gantt
    title Daily ML Feedback Loop Schedule (UTC)
    dateFormat HH:mm
    axisFormat %H:%M

    section Existing
    Measure Recommendations    :done, 06:00, 30m

    section New (Option B)
    Extract Learnings          :active, 06:30, 30m
    Analyze Success Rates      :active, 07:00, 30m

    section Result
    Learnings Ready for AI     :milestone, 07:30, 0m
```

---

## Diagram 4: Future Multi-Tenant Vision

```mermaid
flowchart TB
    subgraph USERS["MULTIPLE USERS"]
        U1[User 1:<br/>Addiction Treatment]
        U2[User 2:<br/>Legal Services]
        U3[User 3:<br/>Healthcare]
    end

    subgraph OAUTH["GOOGLE ADS OAUTH"]
        O1[Connect Account]
        O2[Pull Historical Data]
    end

    subgraph TIERS["3-TIER LEARNING SYSTEM"]
        T1[(GLOBAL<br/>All accounts combined<br/>Weight: 30%)]
        T2[(INDUSTRY<br/>Same business type<br/>Weight: 30%)]
        T3[(ACCOUNT<br/>User's own data<br/>Weight: 40%)]
    end

    subgraph AI["AI RECOMMENDATIONS"]
        R1[Personalized recommendations<br/>using all 3 tiers]
    end

    U1 --> O1
    U2 --> O1
    U3 --> O1
    O1 --> O2
    O2 --> T1
    O2 --> T2
    O2 --> T3
    T1 --> R1
    T2 --> R1
    T3 --> R1
    R1 --> U1
    R1 --> U2
    R1 --> U3

    style T1 fill:#E6E6FA,stroke:#9370DB,stroke-width:2px
    style T2 fill:#FFEFD5,stroke:#DEB887,stroke-width:2px
    style T3 fill:#90EE90,stroke:#228B22,stroke-width:2px
```

---

## Diagram 5: ROI / Business Value

```mermaid
flowchart LR
    subgraph INVESTMENT["INVESTMENT"]
        I1[Option B Implementation<br/>~15 hours dev time]
    end

    subgraph VALUE["VALUE DELIVERED"]
        V1[Better Recommendations<br/>Based on real outcomes]
        V2[Higher Confidence<br/>Proven patterns boosted]
        V3[Lower Risk<br/>Poor performers excluded]
        V4[Continuous Learning<br/>Gets smarter over time]
    end

    subgraph METRICS["MEASURABLE OUTCOMES"]
        M1[140 patterns learned]
        M2[107 strong performers identified]
        M3[27 poor performers to avoid]
        M4[1,141 conversions analyzed]
    end

    INVESTMENT --> VALUE
    VALUE --> METRICS

    style VALUE fill:#90EE90,stroke:#228B22,stroke-width:2px
    style METRICS fill:#87CEEB,stroke:#4682B4,stroke-width:2px
```

---

## Diagram 6: Complete System Architecture

```mermaid
flowchart TB
    subgraph FRONTEND["FRONTEND"]
        FE1[React UI]
        FE2[AI Chat Interface]
    end

    subgraph BACKEND["BACKEND"]
        BE1[FastAPI]
        BE2[AI Analyst]
        BE3[SearchTermKeywordOptimizer]
    end

    subgraph ML["ML FEEDBACK LOOP"]
        ML1[Base Scoring]
        ML2[Learning Adjustments]
        ML3[Pattern Matching]
    end

    subgraph CELERY["CELERY TASKS"]
        C1[6:00 AM: Measure]
        C2[6:30 AM: Extract Learnings]
        C3[7:00 AM: Analyze Success]
    end

    subgraph DATA["DATABASES"]
        D1[(PostgreSQL:<br/>search_term_performance<br/>416K rows)]
        D2[(PostgreSQL:<br/>search_term_learnings<br/>140 patterns)]
        D3[(PostgreSQL:<br/>recommendations)]
    end

    subgraph EXTERNAL["EXTERNAL"]
        E1[Google Ads API]
    end

    FE1 <--> BE1
    FE2 <--> BE2
    BE2 --> BE3
    BE3 --> ML1
    ML1 --> ML2
    D2 --> ML2
    ML2 --> ML3
    ML3 --> BE2

    C1 --> D3
    C2 --> D2
    C3 --> D2

    E1 --> D1
    D1 --> ML1
    D1 --> C2

    style ML2 fill:#90EE90,stroke:#228B22,stroke-width:3px
    style D2 fill:#87CEEB,stroke:#4682B4,stroke-width:3px
    style C2 fill:#FFD700,stroke:#FFA500,stroke-width:2px
```

---

## Diagram 7: Before vs After Comparison

```mermaid
flowchart TB
    subgraph BEFORE["BEFORE: No Feedback Loop"]
        direction TB
        B1[AI gives recommendation] --> B2[User implements]
        B2 --> B3[Results measured]
        B3 --> B4[Data sits unused]
        B4 -.->|No connection| B1
    end

    subgraph AFTER["AFTER: With Feedback Loop"]
        direction TB
        A1[AI gives recommendation<br/>Using learned patterns] --> A2[User implements]
        A2 --> A3[Results measured]
        A3 --> A4[Learnings extracted]
        A4 --> A5[Patterns updated]
        A5 -->|Improves future| A1
    end

    style BEFORE fill:#FFB6C1,stroke:#DC143C,stroke-width:2px
    style AFTER fill:#90EE90,stroke:#228B22,stroke-width:2px
```

---

## How to Use These Diagrams

### Option 1: Mermaid Live Editor
1. Go to https://mermaid.live
2. Paste the code between the ```mermaid and ``` tags
3. Export as PNG or SVG

### Option 2: Notion
1. Type `/code` and select "Code block"
2. Change language to "Mermaid"
3. Paste the code

### Option 3: GitHub
1. Create a `.md` file
2. Paste the entire code block including ```mermaid
3. GitHub will render it automatically

### Option 4: VS Code
1. Install "Markdown Preview Mermaid Support" extension
2. Open this file and preview

---

## Executive Summary (Copy-Paste for Email)

```
SEARCH TERM OPTIMIZER - ML FEEDBACK LOOP

WHAT WE BUILT:
- AI now learns from recommendation outcomes
- 140 patterns identified from 6 months of data
- 107 proven winners, 27 patterns to avoid

HOW IT WORKS:
1. User asks AI for search term recommendations
2. AI uses historical learnings to improve accuracy
3. User implements recommendation
4. System measures actual results after 7 days
5. Learnings feed back to improve future recommendations

KEY METRICS:
- 1,141 conversions analyzed
- Top performer: "na meetings near me" (+1112% growth, +94% CPA improvement)
- Automated daily at 6:30 AM UTC

BUSINESS VALUE:
- More accurate impact estimates
- Higher confidence in recommendations
- Continuous improvement over time
- Foundation for multi-tenant SaaS platform

STATUS: Ready for AWS deployment
```
