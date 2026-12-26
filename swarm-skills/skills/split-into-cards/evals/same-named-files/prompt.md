---
tags: [skill-creator]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Make devsquad cards for these two, for me and Priya: (1) money() in shop/utils.py should show the currency, SGD or AED, like "SGD 12.50". (2) join() in admin/utils.py breaks when a value has a comma or a quote in it, it should be proper CSV.

Input files: shop/cart.py, shop/checkout.py, shop/mail.py, shop/utils.py, admin/utils.py, README.md
