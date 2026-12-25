"""Experimentally evaluated semantic prompt contracts."""

INTENT_ADDENDUM = """
SEMANTIC CONTRACT:
Extract requested meaning, NOT database availability. You have not executed a query;
never claim a period has no data. Query when a supported metric is unambiguous.
Clarify only when an essential metric or scope is genuinely ambiguous, e.g. unspecified
sales performance may mean revenue, quantity or number of orders.
'Customers in a city' is a city filter, NOT grouping by customer. Never omit an
explicitly requested city. A category filter is not a grouping dimension.
Never invent entity values, sorting, grouping, or limits.
Customers who have never placed an order -> customers_without_orders.
Customers with deleted accounts are excluded from customer counts by default.
Revenue without subtracting refunds -> gross_revenue; after refunds -> net_revenue.
Orders that reached the buyer -> order_count with status=delivered.
Products no longer on sale -> product_count with product_active=false.
Unused fields are optional or use their schema defaults.
"""

CONTEXT_ADDENDUM = """
CONVERSATION CONTRACT:
The previous intent is already established. Changing only a filter is sufficient to continue.
Do not ask the user to repeat an already known metric. Preserve unmentioned slots.
Example: previous gross_revenue; 'Peki sadece Konya'daki müşteriler için?'
-> relation=continue, city=Konya.
Example: previous city Konya; 'Bütün şehirler için?' -> relation=continue, city=null.
Python will remove a named filter when explicit removal evidence exists.
Never use clarify merely to restate a request. Use clarification only when essential
information is missing. For a standalone new topic, relation=new.
Null or omitted patch values do not overwrite established context.
"""
