"""AI Kubernetes agent: turns investigation evidence into a diagnosis.

- prompt_builder.py  evidence -> a structured "Senior Kubernetes SRE" prompt
- llm_client.py      calls OpenRouter (key provisioned by InsForge) with retries
- root_cause.py      parses and validates the model's answer
- fixes.py           makes sure every issue has concrete kubectl commands
- confidence.py      checks the model's confidence against the actual evidence
- agent.py           runs the steps above
"""
