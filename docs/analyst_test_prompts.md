# AI Analyst Test Prompts

Use these prompts to test the agentic AI Analyst across different scenarios.
The analyst should decide on its own whether to fetch data (via tools) or answer from knowledge.

---

## 1. Google Ads — Data Queries (Should Use Tools)

### Basic Performance
- "How did our Google Ads perform last week?"
- "Show me Google Ads spend for the last 30 days"
- "What was our cost per lead on Google Ads in February?"

### Keywords & Search Terms
- "What are my top performing keywords on Google?"
- "Show me search terms that triggered our ads last month"
- "Which keywords have the highest CPC?"

### Campaign-Level
- "Break down performance by campaign for Google Ads"
- "Which Google Ads campaigns are spending the most?"
- "Show me paused vs active campaigns on Google"

### Geographic
- "What states are generating the most Google Ads leads?"
- "Show me geographic performance for our Google campaigns"

### Time-Based
- "Compare Google Ads performance this month vs last month"
- "How did our Google Ads do yesterday?"
- "Show me daily Google Ads trends for the past 2 weeks"

### Facility-Specific
- "How is [facility name] performing on Google Ads?"
- "Show me Google Ads data for our Florida location"

---

## 2. Meta Ads — Data Queries (Should Use Tools)

### Basic Performance
- "How are our Meta Ads performing?"
- "Show me Facebook ad spend for March"
- "What's our CPL on Meta this month?"

### Campaign & Ad Set Level
- "Break down Meta Ads performance by campaign"
- "Which Meta ad sets are getting the most leads?"
- "Show me all active Meta campaigns"

### Demographics & Creatives
- "What demographics are converting best on Meta?"
- "Which age groups respond best to our Facebook ads?"
- "Show me creative performance on Meta Ads"

### Time-Based
- "Compare Meta Ads performance week over week"
- "How did our Instagram ads do last weekend?"
- "Show me daily Meta spend for the past month"

### Facility-Specific
- "How is [facility name] doing on Facebook?"
- "Show me Meta Ads for our Texas location"

---

## 3. Cross-Platform Queries (Should Use Multiple Tools)

- "Compare our Google Ads and Meta Ads performance"
- "Which platform is giving us a better CPL — Google or Meta?"
- "Show me total ad spend across all platforms last month"
- "Compare lead volume from Google and Facebook this week"
- "Which platform has the best ROI?"

---

## 4. Call Notes / Admissions Queries (Should Use search_call_notes Tool)

- "What are callers asking about insurance?"
- "Find call notes mentioning Medicaid"
- "What are the top reasons people don't get admitted?"
- "Show me calls where the patient was admitted"
- "Are there common objections in our call transcripts?"

---

## 5. Account Discovery (Should Use get_available_ad_accounts Tool)

- "What ad accounts do I have access to?"
- "Which accounts have Google Ads connected?"
- "List all my advertising accounts"
- "What platforms are set up for each account?"

---

## 6. General Knowledge — No Data Needed (Should NOT Use Tools)

### Marketing Concepts
- "What's a good CPL for behavioral health?"
- "What does CPM mean?"
- "How do I calculate ROAS?"
- "What's the difference between broad match and phrase match keywords?"

### Strategy
- "What are best practices for behavioral health Google Ads?"
- "Should I use automatic or manual bidding?"
- "How do I improve my Meta Ads conversion rate?"
- "What's a good click-through rate for rehab ads?"

### Industry Knowledge
- "What are the peak months for treatment admissions?"
- "How does HIPAA affect our ad targeting?"
- "What ad copy works best for substance abuse treatment?"

---

## 7. Conversational Follow-Ups (Should NOT Use Tools)

*Ask these AFTER a data query has been answered:*

- "Can you break that down further?"
- "What does that mean for our budget?"
- "Which campaign should I pause?"
- "Summarize that in a table"
- "What would you recommend based on this data?"
- "How does that compare to industry benchmarks?"
- "Can you explain the CPL trend?"

---

## 8. Ambiguous / Edge Cases

### Ambiguous Intent (May or may not need tools)
- "I need meta campaign data" *(should fetch Meta data)*
- "Tell me about our ads" *(should clarify or fetch both platforms)*
- "How are things going?" *(should ask for clarification or answer generally)*
- "What's happening with our marketing?" *(broad — may fetch or ask)*

### Missing Context
- "Show me the data" *(no platform or date — should ask for clarification)*
- "How did we do?" *(vague — should ask what specifically)*

### Greeting / Small Talk (Should NOT Use Tools)
- "Hey"
- "Thanks for that analysis"
- "Good morning"
- "That's helpful, thanks"

### Error Recovery
- "Show me Google Ads for a facility that doesn't exist"
- "Get me data from January 2020" *(very old data — should warn about freshness)*

---

## 9. Multi-Turn Conversation Flows

### Flow A: Discovery → Data → Follow-Up
1. "What facilities do I have?"
2. "Show me Google Ads for [first facility]"
3. "How does that compare to last month?"
4. "What should I change?"

### Flow B: Cross-Platform Analysis
1. "Compare Google and Meta performance this month"
2. "Which one has better lead quality?"
3. "Should I shift budget from one to the other?"

### Flow C: Mixed Data + Knowledge
1. "What's our Meta CPL this month?"
2. "Is that good for behavioral health?"
3. "How can I lower it?"
4. "Show me which ad sets have the highest CPL"

### Flow D: Call Notes → Ads Correlation
1. "What are callers asking about most?"
2. "Show me which Google campaigns drive those calls"
3. "Are there patterns between call outcomes and ad copy?"
