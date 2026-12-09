"""Owner-scoped reads for the HTTP layer.

`trips` reads a traveller's trips, plans and bookings; `analytics` aggregates
them. Both only ever read, and both take the signed-in user's id, so there is no
code path that could return another traveller's data.
"""
