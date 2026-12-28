# Sample data: everything here is simulated

No profile, name, email or number belongs to a real person. Handles end in `_sim`, emails use `example.com`, and phone
numbers come from `+1 202-555-01xx`, a range reserved for fiction.

| File | Use |
|---|---|
| `mock_influencers.json` | 60 fictional profiles served by the mock provider. Some have missing fields, suspicious metrics, a temporary rate limit, an unavailable profile and a prompt-injection attempt, so each code path shows up in a demo. |
| `sample_influencers.csv` | 30 handles for Demo A |
| `influencer_template.csv` | Empty file with the right column names, to fill with real influencers |
| `sample_influencers_messy.csv`, `.xlsx` | Duplicates, invalid rows and extra columns, to show validation |
| `sample_responses.csv` | Replies to import after outreach. Only about half the profiles reply. |
| `sample_briefs.json` | Campaign briefs for Demo B, including one that is too vague |

Rebuild with `backend/.venv/Scripts/python scripts/generate_sample_data.py`.
