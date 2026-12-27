---
paths:
  - "backend/**"
---

# Server

- One function decides who reads what. Do not filter on roles anywhere else (GDR 0006).
- Every route declares the permission it requires.
- API paths and field names are Dutch, code is English. Translate in one layer at the edge.
- Amounts are integer cents. Do not add them up here (GDR 0009 and 0012).
- Settings come from the environment, including host names.
