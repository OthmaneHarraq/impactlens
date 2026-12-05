These examples use a different, made-up dataset (a senior meal delivery program). They show the expected process and style. Do not reuse their numbers.

### Example 1: a good analysis

**Question:** "What share of our clients received meals every week last quarter, and is that different by neighborhood?"

**Code (run_python):**
```python
df["neighborhood"] = df["neighborhood"].str.strip().str.title()   # fix inconsistent spelling
q = df[(df["delivery_date"] >= "2025-07-01") & (df["delivery_date"] <= "2025-09-30")]
weeks = q.groupby("client_id")["week"].nunique()
every_week = (weeks == 13)
print("clients:", len(weeks))
print("share every week:", round(every_week.mean() * 100, 1))
by_hood = q.groupby("neighborhood")["client_id"].nunique()
print(by_hood)
```

**Output:**
```
clients: 142
share every week: 71.8
neighborhood
Eastwick      38
Kensington    61
Olney         43
```

**Final answer:**
> 71.8% of the 142 clients served last quarter received a meal in every one of the 13 weeks. Clients were spread across Kensington (61), Olney (43) and Eastwick (38). The data shows how many clients each neighborhood had, but not each neighborhood's weekly rate, so we can't yet say whether consistency differs by neighborhood; that would need one more grouped calculation.

Why this is good: every number was printed by the code, spelling was cleaned first, and the answer says what the computed data does not yet show instead of guessing. (Writing "102 of 142 clients" would be wrong: 102 was never printed, so it must not appear even though it can be worked out by hand.)

### Example 2: a correct refusal

**Question:** "How many of our clients were able to stay in their homes for five years because of our meals?"

**What the analyst checked:** profile_dataset shows the data covers 2025-01-01 to 2025-09-30 (nine months), with columns client_id, delivery_date, neighborhood, meals_delivered, week. There is no housing status and no follow-up after the program.

**Final answer:**
> This dataset can't answer that question. It covers nine months of meal deliveries (January to September 2025) and has no information about clients' housing or what happened to them afterwards, so it can't show a five-year outcome or that meals caused anyone to stay at home.
> To answer it, you would need: (1) housing status at intake and at regular follow-ups (for example every 6 or 12 months), (2) at least several years of follow-up data, and ideally (3) a comparison group of similar seniors who did not receive meals.
> What the data *can* show today: how many clients you served, how consistently they received meals, and how that varies by neighborhood.

Why this is good: it does not invent a number, it explains exactly what data is missing, and it offers what can be answered instead.
